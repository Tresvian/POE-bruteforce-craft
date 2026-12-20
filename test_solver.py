"""Deterministic probability checks and regressions for the bundled PoE2 catalogue."""

import json
from pathlib import Path
import unittest

from app import SAMPLE_JSON
from imports import parse_item
from solver import mod_options, solve


def affix(key, **flags):
    return {"key": key, **flags}


class SolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent / "data" / "catalog.json"
        cls.catalog = json.loads(path.read_bytes())
        cls.example = parse_item(SAMPLE_JSON, cls.catalog)
        cls.base = cls.example["base"]

    def item(self, *mods, rarity="rare", level=75, **flags):
        return {"base": self.base, "rarity": rarity, "level": level, "mods": [
            affix(m) if isinstance(m, str) else m for m in mods], **flags}

    def plan(self, start, target, *, catalog=None, prices=None, **settings):
        return solve({"current": start, "target": target, "prices": prices or {},
                      "settings": {"trials": 1000, **settings}}, catalog or self.catalog)

    def test_six_affix_target(self):
        result = self.plan(self.item(rarity="normal"), self.example)
        self.assertEqual([r["priority"] for r in result["routes"]], ["chance", "cost", "safe"])
        for route in result["routes"]:
            self.assertTrue(0 < route["chance"] <= 1)
            self.assertEqual(route["risk"], 0)
            self.assertTrue(0 <= route["wins"] <= route["trials"])
            self.assertEqual(len(route["steps"]), 6)
            self.assertTrue(any("Preserved Rib" in s["currency"] for s in route["steps"]))
            for step in route["steps"]:
                total = sum(choice["prob"] for choice in step["choices"])
                self.assertTrue(0 < total <= 1 + 1e-12)
                self.assertAlmostEqual(total, step["progress"])
        self.assertTrue(self.plan(self.example, self.example)["complete"])

    def test_start_level_and_advanced_gate_desecration(self):
        for start, advanced in [(self.item(level=2), True), (self.item(), False)]:
            with self.subTest(level=start["level"], advanced=advanced):
                result = self.plan(start, self.example, advanced=advanced)
                self.assertFalse(result["routes"])
                self.assertTrue(result["reason"])
        partial = self.plan(self.item("IncreasedLife1", level=2), self.example, needed=1)
        self.assertTrue(partial["complete"])

    def test_tier_or_better_and_exact(self):
        start = self.item(affix("Strength2", fractured=True))
        self.assertTrue(self.plan(start, self.item("Strength1"))["complete"])
        exact = self.plan(start, self.item(affix("Strength1", exact=True)))
        self.assertFalse(exact["routes"])
        self.assertFalse(exact.get("complete"))

    def test_ineligible_strength_cannot_match_same_family_on_body_armour(self):
        options = mod_options(self.base, ["Strength9"], self.catalog)["mods"]
        self.assertFalse(options["Strength9"]["eligible"])
        self.assertTrue(options["Strength8"]["eligible"])
        for start in [self.item("Strength8", level=90), self.item(rarity="normal", level=90)]:
            with self.subTest(start=start):
                try:
                    result = self.plan(start, self.item("Strength9", level=90))
                except ValueError as error:
                    self.assertRegex(str(error), "base|eligible|pool")
                else:
                    self.assertFalse(result.get("complete"))
                    self.assertFalse(result["routes"])
                    self.assertFalse(result["hits"])

    def test_protected_and_fractured_conflicts_cannot_be_removed(self):
        target = self.item("Strength2")
        self.assertTrue(self.plan(self.item("Strength1"), target)["routes"])
        for flag in ["protect", "fractured"]:
            with self.subTest(flag=flag):
                start = self.item(affix("Strength1", **{flag: True}))
                self.assertFalse(self.plan(start, target)["routes"])

    def test_invalid_combinations(self):
        normal = self.item(rarity="normal")
        target = self.item("Strength1")
        for start, goal in [
            (self.item(corrupted=True), target),
            (self.item(mirrored=True), target),
            (normal, dict(target, base="different")),
            (normal, self.item("Strength1", "Strength2")),
            (self.item("Strength1", "Strength2"), target),
            (normal, self.item("Strength1", "Strength1")),
            (self.item("Strength1", "ColdResist1", rarity="magic"), target),
            (self.item("Strength1", rarity="normal"), target),
            (self.item(affix("Strength1", fractured=True), affix("ColdResist1", fractured=True)), target),
            (self.item(affix("Strength1", crafted=True), affix("IncreasedLife1", crafted=True)), target),
            (normal, self.item(affix("Strength1", enabled=False))),
        ]:
            with self.subTest(start=start, goal=goal), self.assertRaises(ValueError):
                self.plan(start, goal)

    def test_reimport_and_experimental_low_level(self):
        low = self.item(rarity="normal", level=2)
        self.assertTrue(self.plan(low, self.example, lowAbyss=True)["routes"])
        start = self.item(affix("Strength1", crafted=True, protect=True))
        self.assertTrue(self.plan(start, self.item("Strength1"))["complete"])
        for route in self.plan(start, self.item("IncreasedLife1"))["routes"]:
            self.assertNotIn("Essence",route["steps"][0]["currency"][0])

    def test_alchemy_and_avoid_protected_mod(self):
        target = self.item("Strength1","IncreasedLife1","ColdResist1","AttackerTakesDamage1")
        prices = {"Orb of Alchemy":1}
        route = self.plan(self.item(rarity="normal"),target,prices=prices)["routes"][1]
        self.assertEqual(route["steps"][0]["currency"],("Orb of Alchemy",))
        self.assertEqual(route["attempt"],1)
        self.assertAlmostEqual(route["steps"][0]["progress"],route["chance"])
        held = self.item(affix("Intelligence1",protect=True),rarity="magic")
        routes = self.plan(held,target,prices=prices)["routes"]
        self.assertTrue(routes)
        for route in routes:
            self.assertNotIn("Orb of Alchemy",route["steps"][0]["currency"])

    def test_force_desecration_last_and_compare_bone_prices(self):
        start = dict(self.example,level=75,mods=[m for m in self.example["mods"] if not m["desecrated"]])
        prices = {"Preserved Rib":2, "Omen of Abyssal Echoes":30}
        odds, cost, safe = self.plan(start,self.example,prices=prices)["routes"]
        self.assertGreater(odds["chance"],cost["chance"])
        self.assertLess(cost["expected"],odds["expected"])
        self.assertEqual(cost["steps"][0]["currency"],("Preserved Rib",))
        self.assertAlmostEqual(odds["chance"],1-(1-cost["chance"])**2)
        with_base = self.plan(start,self.example,prices=prices,replacement=100)["routes"][1]
        self.assertEqual(with_base["steps"][0]["currency"],odds["steps"][0]["currency"])
        self.assertAlmostEqual(with_base["expected"],(32+100)/odds["chance"]-100)

    def test_requested_fracture_probability_and_cost(self):
        keys = ["IncreasedLife1", "AttackerTakesDamage1", "Strength1", "ColdResist1"]
        start = self.item(*(affix(k, protect=True) for k in keys))
        target = self.item("ArmourAppliesToElementalDamage1")
        prices = {"Fracturing Orb": 40, "Exalted Orb": 2}
        options = dict(prices=prices, enhanced=False, advanced=False)
        regular = self.plan(start, target, **options)["routes"][0]
        fractured = self.plan(start, target, fracture=keys[0], **options)["routes"][0]
        self.assertEqual(fractured["steps"][0]["progress"], 1 / 4)
        self.assertAlmostEqual(fractured["chance"], regular["chance"] / 4)
        self.assertAlmostEqual(fractured["attempt"], 40 + 2 / 4)
        with self.assertRaises(ValueError):
            self.plan(self.item(*keys[:3]), target, fracture=keys[0])

    def test_weighted_paths_and_spend(self):
        # Limit the normal pool to four tiers. The two winning orders have
        # probabilities 2/16 * 4/8 and 4/16 * 2/8. Only 6/16 reach step two.
        weights = {"IncreasedLife1": 2, "AttackerTakesDamage1": 6, "Strength1": 4, "ColdResist1": 4}
        mods = {k: dict(self.catalog["mods"][k], weights=[["default", w]]) for k, w in weights.items()}
        catalog = {"bases": {self.base: self.catalog["bases"][self.base]}, "mods": mods}
        start = self.item(rarity="normal")
        target = self.item("IncreasedLife1", "Strength1")
        prices = {"Orb of Transmutation": 2, "Orb of Augmentation": 6, "Regal Orb": 20}
        options = dict(catalog=catalog, advanced=False, enhanced=False)
        result = self.plan(start, target, prices=prices, **options)
        for route in result["routes"]:
            self.assertAlmostEqual(route["chance"], 1 / 8)
            self.assertAlmostEqual(route["attempt"], 2 + 6 * 6 / 16)
            self.assertAlmostEqual(route["expected"], 34)
            self.assertAlmostEqual(route["steps"][0]["progress"], 6 / 16)
            self.assertFalse(route["unknown"])
        del prices["Orb of Transmutation"]
        for route in self.plan(start, target, prices=prices, **options)["routes"]:
            self.assertIsNone(route["attempt"])
            self.assertIsNone(route["expected"])
            self.assertIn("Orb of Transmutation", route["unknown"])


if __name__ == "__main__":
    unittest.main()
