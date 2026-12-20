"""Rebuild data/essences.json after running build_data.py.

    python -B build_essences.py [--cache-dir PATH_TO_REPOE_JSON_DIR]

The source is Path of Building's export of GGG's EssenceMods records. Read the
data as text, never run Lua. Verify outcomes against RePoE and the local catalog.
See also https://poe2db.tw/us/Essence for the human-readable effect chart.
"""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen


SOURCE = "https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/dev/src/Data/Essence.lua"
REPOE = "https://repoe-fork.github.io/poe2/"
OUTPUT = Path(__file__).parent / "data" / "essences.json"
SPECIAL = {"Hysteria", "Delirium", "Horror", "Insanity", "the Abyss", "the Breach"}


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "PoE2-Workshop/1.0"}), timeout=45) as r:
        return r.read(48 * 1024 * 1024)


def chart(text):
    records = {}
    for line in text.splitlines():
        head, sep, mapping = line.partition("mods = {")
        name = re.search(r'name = "([^"]+)"', head)
        if sep and name:
            records[name[1]] = re.findall(r'\["([^"]+)"\] = "([^"]+)"', mapping)
    return records


def plain(text):
    return re.sub(r"\[(?:[^][|]*\|)?([^][]+)\]", r"\1", text)


def variants(key, mods, by_text):
    if not key.startswith("EssenceDisplay"):
        return {key}
    # These display-only records compress several concrete modifiers into one line.
    text = plain(mods[key]["text"])
    if key.startswith("EssenceDisplayAttributes"):
        label = "Strength, Dexterity or Intelligence"
        options = ("Strength", "Dexterity", "Intelligence")
    elif key.startswith("EssenceDisplayDefences"):
        label = "Armour, Evasion and Energy Shield"
        options = ("Armour", "Evasion Rating", "Energy Shield", "Armour and Evasion",
                   "Armour and Energy Shield", "Evasion and Energy Shield", label)
    else:
        raise ValueError(f"Unrecognised display modifier: {key}")
    return set().union(*(by_text[text.replace(label, s)] for s in options))


def match_chart(entries, catalog, bases, classes, mods, pools):
    categories = {base["category"] for base in catalog["bases"].values()}
    ordinary = defaultdict(set)
    for cat in categories:
        for pool in pools[cat].values():
            for side in ("prefix", "suffix"):
                for family in pool["mods"].get(side, {}).values():
                    ordinary[cat].update(family)
    by_text = defaultdict(set)
    for key, mod in mods.items():
        if mod["domain"] == "item" and mod["generation_type"] in ("prefix", "suffix"):
            by_text[plain(mod.get("text") or "")].add(key)

    expected = {item["name"] for item in bases.values()
                if "essence" in item["tags"] and item["release_state"] == "released"}
    expected -= {"Essence of " + name for name in SPECIAL}
    output = {}
    for name in sorted(expected):
        record = defaultdict(set)
        for raw_class, key in entries[name]:
            cat = classes[raw_class]["name"]
            if cat not in categories:
                continue
            keys = variants(key, mods, by_text)
            if name.startswith("Perfect "):
                keys = {k for k in keys if k.startswith("Essence")}
            else:
                # Omit inconsistent data such as Greater Battle referencing the
                # global accuracy modifier on weapons whose pool is local only.
                keys = keys & ordinary[cat]
            if keys:
                for k in keys:
                    if k not in catalog["mods"]:
                        raise ValueError(f"Missing from catalog: {name}, {cat}, {k}")
                record[cat].update(keys)
        if not record:
            raise ValueError(f"No verified outcomes for {name}")
        output[name] = {cat: sorted(keys) if len(keys) > 1 else next(iter(keys))
                        for cat, keys in record.items()}
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args()
    catalog = json.loads(OUTPUT.with_name("catalog.json").read_text(encoding="utf8"))
    tables = []
    for name in ("base_items", "item_classes", "mods", "mods_by_base"):
        filename = name + ".min.json"
        raw = (args.cache_dir / filename).read_bytes() if args.cache_dir else fetch(REPOE + filename)
        digest = catalog["sources"]["sha256"].get(filename)
        if digest and digest != hashlib.sha256(raw).hexdigest():
            raise ValueError(f"Stale catalog for {filename}. Run build_data.py first.")
        tables.append(json.loads(raw))
    results = match_chart(chart(fetch(SOURCE).decode("utf-8")), catalog, *tables)
    OUTPUT.write_text(json.dumps(results, sort_keys=True, indent=2) + "\n", encoding="utf8")
    print(f"{len(results)} essences, {sum(map(len, results.values()))} item-class matches")
