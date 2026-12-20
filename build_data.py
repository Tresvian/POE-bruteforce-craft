"""Build the offline English equipment catalogue from PoE2 data with Python 3.

Run python -B build_data.py to refresh. Inputs are JSON only, never executed.
Use --cache-dir DIR for an existing local copy of the source files. Missing
files are fetched there. An empty DIR will collect raw data for build_essences.py.
"""

import argparse
import hashlib
import json
import os
import re
import tempfile
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path


REPOE = "https://repoe-fork.github.io/poe2/"
WEIGHTS = "https://raw.githubusercontent.com/solven-eu/craft_simulator/master/data/poe2/mods.json"
DEST = Path(__file__).resolve().parent / "data" / "catalog.json"
SOURCES = {
    "game": "Path of Exile 2 game data © Grinding Gear Games. Unofficial fan tool.",
    "records": REPOE,
    "recordsProject": "https://github.com/repoe-fork/RePoE",
    "weights": WEIGHTS,
    "weightsAttribution": "Krakenbul WEIGHTS + ILVLS 0.4 via craft_simulator © 2026 Benoit Chatain. "
                          "Adapted to current game tags. Positive weights are estimates.",
    "weightsProject": "https://github.com/solven-eu/craft_simulator",
    "weightsSheet": "https://docs.google.com/spreadsheets/d/1QSAu0A-ZKcHFlQ5QCcUJSMb0ebXq1nxpGRUVgHXVjW8/edit",
    "weightsLicense": "CC BY-NC-SA 4.0 https://creativecommons.org/licenses/by-nc-sa/4.0/",
    "weightsNotes": "Read the first matching tag including default. Zero means excluded. "
                    "community uses legacy estimates for the same modifier ID. "
                    "uniform uses 1000 where estimates are unavailable. none is forced only. "
                    "Tier ranks are global within each family. Re-rank by descending level "
                    "on the chosen base before filtering by item level.",
}


def read_inputs(cache):
    hashes = {}

    def read(name, url):
        if cache and (cache / name).is_file():
            raw = (cache / name).read_bytes()
        else:
            request = urllib.request.Request(url, headers={"User-Agent": "PoE2Workshop/1.0 data-refresh"})
            with urllib.request.urlopen(request, timeout=45) as response:
                raw = response.read(48 * 1024 * 1024 + 1)
            if len(raw) > 48 * 1024 * 1024:
                raise ValueError(f"Oversized response for {name}")
            if cache:
                cache.mkdir(exist_ok=True, parents=True)
                with (cache / name).open("xb") as destination:
                    destination.write(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
        return raw

    index = read("index.html", REPOE).decode("utf-8")
    version = re.search(r"PoE2 version ([\w.-]+)", index)
    if not version:
        raise ValueError("Cannot identify the version of the RePoE files.")
    inputs = [json.loads(read(file, REPOE + file))
              for file in ("base_items.min.json", "item_classes.min.json", "mods.min.json",
                           "mods_by_base.min.json")]
    estimates = json.loads(read("kraken.json", WEIGHTS))
    return version[1], hashes, *inputs, estimates


def weight_class(base):
    """Map the local game classes and armour attributes to Krakenbul's columns."""
    label = base["item_class"].upper()
    label = {"TOWERSHIELD": "SHIELD", "CRESTSHIELD": "SHIELD", "TARGE": "SHIELD"}.get(label, label)
    if label in ("BODY ARMOUR", "BOOTS", "GLOVES", "HELMET", "SHIELD"):
        for tag in base["tags"]:
            if tag.endswith("_armour") and tag.startswith(("str_", "int_", "dex_")):
                return label + " (" + tag[:-7].upper().replace("_", "/") + ")"
    if label in ("WAND", "STAFF"):
        for tag in base["tags"]:
            if tag.endswith("_implicit_skill"):
                return tag.split("_")[0].upper().replace("COLD", "ICE") + " " + label
    return label


def equipment(records, classes):
    bases = {}
    for key, raw in records.items():
        kind = raw["item_class"]
        if (raw["domain"] != "item" or raw["release_state"] != "released"
                or kind in {"FishingRod", "HiddenItem"} or not raw["name"]
                or "not_for_sale" in raw["tags"] or "Gamble" in key or raw["name"].startswith("Random ")):
            continue
        # Keep the exact metadata ID, including variant bases with the same display name.
        tags = list(dict.fromkeys(raw["tags"] + ["default", "@" + weight_class(raw)]))
        bases[key] = {"name": raw["name"], "category": classes[kind]["name"],
                      "tags": tags, "level": raw["drop_level"]}
    return bases


VALUE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)|(\d+(?:\.\d+)?)")


def description(key, raw):
    """Use displayed units and stat order, e.g. regeneration per second, not per minute."""
    if not raw.get("text"):
        # Some legacy, forced-only affixes have no English description.
        family = re.sub(r"\d+_*$", "", key)
        return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", family), []
    text = raw["text"]
    text = re.sub(r"\[([^\]]+)\]", lambda match: match[1].split("|")[-1], text)
    ranges = []

    def convert(match):
        lo, hi, constant = match.groups()
        values = (lo, hi) if constant is None else (constant, constant)
        sign = -1 if match.start() and text[match.start()-1] == "-" else 1
        ranges.append(sorted(sign * (float(n) if "." in n else int(n)) for n in values))
        return "#"

    return VALUE.sub(convert, text).replace("-#", "#"), ranges


def first_weight(tags, rules):
    return next((weight for tag, weight in rules if tag in tags), 0)


def weights_for(key, raw, tag_sets, estimates):
    """Preserve RePoE exclusions. Use group-specific estimates only on eligible bases."""
    rules = [(r["tag"], r["weight"]) for r in raw["spawn_weights"]]
    if not any(value > 0 for _, value in rules):
        return [["default", 0]], "none"
    known = estimates.get(key, {})
    typical = Counter(known.values()).most_common(1)[0][0] if known else 1000
    result = [[tag, typical if value > 0 else 0] for tag, value in rules]
    if len(set(known.values())) > 1:
        overrides = []
        for group, value in sorted(known.items()):
            tag = "@" + group
            if value != typical and tag in tag_sets and all(first_weight(s, rules) for s in tag_sets[tag]):
                overrides.append([tag, value])
        result = overrides + result
    return result, ("community" if known else "uniform")


def modifiers(raw_mods, bases, weight_table):
    estimates = defaultdict(dict)
    for entry in weight_table:
        for row in entry["tiers"]:
            if isinstance(row["weight"], (int, float)) and row["weight"] > 0:
                estimates[row["id"]][entry["base"]] = row["weight"]
    tag_sets = defaultdict(set)
    for base in bases.values():
        tag_sets[base["tags"][-1]].add(frozenset(base["tags"]))
    all_tags = set().union(*(entry["tags"] for entry in bases.values()))
    levels = defaultdict(set)
    mods = {}
    for key, raw in raw_mods.items():
        side = raw["generation_type"]
        if side not in {"prefix", "suffix"} or raw["domain"] not in {"item", "desecrated", "conquerors"}:
            continue
        source = {"item": "normal", "desecrated": "abyss", "conquerors": "conquerors"}[raw["domain"]]
        if source == "normal" and ("Essence" in key or "Essence" in raw["name"]) and not any(
                rule["weight"] > 0 for rule in raw["spawn_weights"]):
            source = "essence"
        elif not any(rule["weight"] > 0 and rule["tag"] in all_tags for rule in raw["spawn_weights"]):
            continue
        weights, weight_source = weights_for(key, raw, tag_sets, estimates)
        text, ranges = description(key, raw)
        family = re.sub(r"\d+_*$", "", key)
        level = raw["required_level"]
        levels[family].add(level)
        mods[key] = dict(name=raw["name"] or family, text=text, side=side, groups=raw["groups"],
                         level=level, tags=raw["implicit_tags"], weights=weights, ranges=ranges,
                         source=source, family=family, weightSource=weight_source)
    for mod in mods.values():
        mod["tier"] = 1 + sum(level > mod["level"] for level in levels[mod["family"]])
    return mods


def verify(gear, mods, pools):
    """Compare normal affix ID, side and level with RePoE's precomputed pools."""
    indexed = {key: row["mods"] for category in {base["category"] for base in gear.values()}
               for row in pools[category].values() for key in row["bases"]}
    by_tags = {}
    for key, base in gear.items():
        tags = frozenset(base["tags"])
        if tags not in by_tags:
            by_tags[tags] = {k: (v["side"], v["level"]) for k, v in mods.items()
                             if v["source"] == "normal" and first_weight(tags, v["weights"]) > 0}
        expected = {k: (side, level) for side in ("prefix", "suffix")
                    for group in indexed[key].get(side, {}).values() for k, level in group.items()}
        if expected != by_tags[tags]:
            raise ValueError(f"Affix pool mismatch for {key}. Keeping the previous catalogue.")


def build(cache=None):
    version, hashes, records, classes, raw_mods, pools, table = read_inputs(cache)
    bases = equipment(records, classes)
    mods = modifiers(raw_mods, bases, table)
    if len(bases) < 1000 or len(mods) < 1000 or any(
            x["text"].count("#") != len(x["ranges"]) for x in mods.values()):
        raise ValueError("Unexpected PoE2 data format. Keeping the previous catalogue.")
    verify(bases, mods, pools)
    return {"version": version, "sources": dict(SOURCES, sha256=hashes), "bases": bases, "mods": mods}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, help="Reuse cached files and download any missing inputs.")
    args = parser.parse_args()
    catalog = build(args.cache_dir)
    DEST.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile("w", delete=False, dir=DEST.parent, encoding="utf-8") as temp:
        json.dump(catalog, temp, ensure_ascii=False, separators=(",", ":"))
    os.replace(temp.name, DEST)
    print(f"RePoE {catalog['version']}: {len(catalog['bases'])} bases, "
          f"{len(catalog['mods'])} modifiers. Saved {DEST}")
