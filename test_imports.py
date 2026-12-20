import base64
import json
from pathlib import Path
import unittest

from imports import parse_item


TARGET = """{"i":"Metadata/Items/Armours/BodyArmours/FourBodyStrInt1","m":[{"k":"AttackerTakesDamage1","v":[2,3],"f":[],"p":null},{"k":"LocalBaseArmourAndEnergyShield1","v":[11,6],"f":[],"p":null},{"k":"Strength1","v":[6],"f":[],"p":null},{"k":"ArmourAppliesToElementalDamage1","v":[14],"f":[],"p":null},{"k":"AbyssModBodyShieldKurgalSuffixManaRecoup","v":[10],"f":[],"p":null},{"k":"IncreasedLife1","v":[17],"f":[],"p":null}],"ns":null,"s":[],"q":0,"qt":null,"l":2,"r":"rare","if":[],"ip":[],"e":[],"p":{"armour":25,"energyshield":16},"di":[],"ig":0,"ms":0,"f":["a"],"pt":null,"id":null}"""
BASE = json.loads(TARGET)["i"]
HEADER = """Item Class: Body Armours
Rarity: Rare
Rune Coat
Pilgrim Vestments
--------
Quality: +20% (augmented)
Requires: Level 1
--------
Item Level: 2
--------
"""


class ItemImportTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            "bases": {BASE: {"name": "Pilgrim Vestments", "category": "Body Armours", "tags": ["body_armour"]}},
            "mods": {
                "Strength1": {"text": "+# to Strength", "name": "of the Brute", "side": "suffix", "ranges": [[5, 8]]},
                "Strength2": {"text": "+# to Strength", "name": "of the Giant", "side": "suffix", "ranges": [[9, 12]]},
                "Hybrid": {"text": "+# to Armour\n+# to maximum Energy Shield", "name": "Protected", "side": "prefix", "ranges": [[10, 15], [5, 7]]},
                "AbyssModBodyShieldKurgalSuffixManaRecoup": {"text": "#% of Damage taken Recouped as Mana", "name": "of Kurgal", "side": "suffix", "source": "abyss"}
            }
        }

    def test_raw_and_url(self):
        encoded = base64.urlsafe_b64encode(TARGET.encode()).decode().rstrip("=")
        url = "https://beta.craftofexile.com/?game=poe2&details=" + encoded
        target = parse_item(TARGET, self.catalog)
        self.assertEqual(target, parse_item(url, self.catalog))
        self.assertEqual(target["base"], BASE)
        self.assertEqual(target["rarity"], "rare")
        self.assertEqual(target["level"], 2)
        self.assertEqual([m["key"] for m in target["mods"]], [m["k"] for m in json.loads(TARGET)["m"]])
        self.assertEqual(target["mods"][1]["values"], [11, 6])
        self.assertTrue(target["mods"][4]["desecrated"])
        self.assertEqual(len(target["warnings"]), 4)

    def test_advanced(self):
        item = parse_item(HEADER + """30% increased Armour (rune)
--------
{ Implicit Modifier }
+7(5-8) to Strength
--------
{ Prefix Modifier "Protected" (Tier: 3) — Defences }
+11(10-15) to Armour
+6(5-7) to maximum Energy Shield
{ Fractured Suffix Modifier "of the Brute" (Tier: 1) — Attribute }
+6(5-8) to Strength
{ Desecrated Suffix Modifier "of Kurgal" (Tier: 1) }
10(10-15)% of Damage taken Recouped as Mana
--------
Fractured Item
Corrupted
""", self.catalog)
        self.assertEqual(item["base"], BASE)
        self.assertTrue(item["corrupted"])
        self.assertFalse(item["warnings"])
        self.assertEqual(len(item["mods"]), 3)
        hybrid, strength, abyss = item["mods"]
        self.assertEqual((hybrid["key"], hybrid["values"], hybrid["tier"]), ("Hybrid", [11, 6], 3))
        self.assertEqual(strength["key"], "Strength1")
        self.assertTrue(strength["fractured"])
        self.assertTrue(abyss["desecrated"])

    def test_plain_and_ambiguity(self):
        text = HEADER + "+11 to Strength\n+50 to Dexterity (implicit)\n+9.3 Life Regeneration per second"
        item = parse_item(text, self.catalog)
        self.assertEqual([m["key"] for m in item["mods"]], ["Strength2", ""])
        self.assertEqual(item["mods"][1]["values"], [9.3])
        self.assertTrue(item["warnings"])
        self.catalog["mods"]["Another"] = self.catalog["mods"]["Strength2"]
        item = parse_item(text, self.catalog)
        self.assertFalse(item["mods"][0]["key"])
        self.assertEqual(set(item["mods"][0]["candidates"]), {"Strength2", "Another"})

    def test_ineligible_modifier(self):
        self.catalog["mods"]["Strength1"]["weights"] = [["body_armour", 0], ["default", 100]]
        item = parse_item(HEADER + "+6 to Strength", self.catalog)
        self.assertFalse(item["mods"][0]["key"])

    def test_bracket_tiers(self):
        for block in ['{ Suffix Modifier "of the Brute" [T1] }\n+6 to Strength',
                      '[T1]\n+6 to Strength', '[T1] +6 to Strength', '+6 to Strength [T1]']:
            with self.subTest(block=block):
                mod, = parse_item(HEADER + block, self.catalog)["mods"]
                self.assertEqual((mod["key"], mod["tier"], mod["values"]), ("Strength1", 1, [6]))

    def test_conflicting_stat_and_name(self):
        item = parse_item(HEADER + '{ Suffix Modifier "of the Brute" }\n+6 to Dexterity', self.catalog)
        self.assertFalse(item["mods"][0]["key"])
        self.assertTrue(item["warnings"])

    def test_magic_and_normal(self):
        text = HEADER.replace("Rare\nRune Coat\nPilgrim Vestments", "Magic\nProtected Pilgrim Vestments of the Brute")
        self.assertEqual(parse_item(text + "+6 to Strength", self.catalog)["base"], BASE)
        text = HEADER.replace("Rare\nRune Coat\n", "Normal\n")
        self.assertFalse(parse_item(text, self.catalog)["mods"])

    def test_invalid(self):
        for text in ["", "{}", "unrelated", HEADER + "Unidentified", HEADER + HEADER,
                     TARGET.replace('"l":2', '"l":101'), TARGET.replace('[2,3]', '[NaN,3]'),
                     "https://beta.craftofexile.com/?game=poe2&details=!!"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_item(text, self.catalog)


class BundledItemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent / "data" / "catalog.json"
        cls.catalog = json.loads(path.read_bytes())

    def test_pilgrim_target_and_matching_clipboard(self):
        target = parse_item(TARGET, self.catalog)
        tooltip = parse_item(HEADER + """{ Prefix Modifier "Thorny" }
2 to 3 Physical Thorns damage
{ Prefix Modifier "Blessed" }
+11 to Armour
+6 to maximum Energy Shield
{ Suffix Modifier "of the Brute" }
+6 to Strength
{ Suffix Modifier "of Covering" }
+14% of Armour also applies to Elemental Damage
{ Desecrated Suffix Modifier "of Kurgal" }
10% of Damage taken Recouped as Mana
{ Prefix Modifier "Hale" }
+17 to maximum Life
""", self.catalog)
        expected = [(m["k"], m["v"]) for m in json.loads(TARGET)["m"]]
        for item in [target, tooltip]:
            self.assertEqual(item["base"], BASE)
            self.assertFalse(item["warnings"])
            self.assertEqual([(m["key"], m["values"]) for m in item["mods"]], expected)
            self.assertEqual([m["side"] for m in item["mods"]], ["prefix", "prefix", "suffix", "suffix", "suffix", "prefix"])
            self.assertTrue(item["mods"][4]["desecrated"])

    def test_english_gold_amulet(self):
        # In-game clipboard regression based on github.com/Kvan7/Exiled-Exchange-2/issues/854
        cases = [
            ("IncreasedSpirit1", 5, "30(30-33)", ""),
            ("IncreasedMana8", 6, "90(90-104)", ""),
            ("SpellDamage6", 1, "29(27-30)", ""),
            ("ColdResist7", 2, "37(36-40)", "Fractured "),
            ("GlobalSpellGemsLevel3", 1, "3", ""),
            ("AbyssModArmourJewelleryAmanamuSuffixFireChaosResistance", 1, "17(13-17)", "Desecrated "),
        ]
        text = """Item Class: Amulets
Rarity: Rare
Trial Locket
Gold Amulet
--------
Item Level: 81
--------
Allocates Cooked (enchant)
--------
{ Implicit Modifier }
18(12-20)% increased Rarity of Items found
--------
"""
        for key, tier, roll, flag in cases:
            data = self.catalog["mods"][key]
            tags = ", ".join(data["tags"]).title()
            text += f'{{ {flag}{data["side"].title()} Modifier "{data["name"]}" (Tier: {tier}) — {tags} }}\n'
            text += data["text"].replace("#", roll) + "\n"
        item = parse_item(text + "--------\nFractured Item", self.catalog)
        self.assertEqual(item["base"], "Metadata/Items/Amulets/FourAmulet10")
        self.assertFalse(item["warnings"])
        self.assertEqual([mod["key"] for mod in item["mods"]], [case[0] for case in cases])
        self.assertEqual([mod["tier"] for mod in item["mods"]], [5, 6, 1, 2, 1, 1])
        self.assertEqual([mod["values"] for mod in item["mods"]], [[30], [90], [29], [37], [3], [17]])
        self.assertTrue(item["mods"][3]["fractured"])
        self.assertTrue(item["mods"][5]["desecrated"])


if __name__ == "__main__":
    unittest.main()
