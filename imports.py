"""Read Craft of Exile's PoE2 item JSON or share URL and English game tooltips."""

import base64
import binascii
import json
import re
from collections import defaultdict
from urllib.parse import parse_qs, urlsplit


_NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
_RANGE = re.compile(rf"(?<=\d)\(\s*{_NUMBER}\s*[-–]\s*{_NUMBER}\s*\)")
_MARK = re.compile(r"\((implicit|rune|enchant(?:ment)?|socketed|augmented|fractured|crafted|desecrated|corrupted|scourge)\)", re.I)
_HEADER = re.compile(r"^\{(.*?)\}$")
_TIER = re.compile(r"\bT(?:ier)?\s*:?\s*(\d+)\b", re.I)
_BRACKET_TIER = re.compile(r"\[\s*T(?:ier)?\s*:?\s*(\d+)\s*\]", re.I)
_SIDES = re.compile(r"\b(Prefix|Suffix)\b", re.I)
_NON_AFFIX = re.compile(r"\b(Implicit|Rune|Enchant(?:ment)?|Socketed|Scourge)\b", re.I)
_IGNORE = {"implicit", "rune", "enchant", "enchantment", "socketed", "scourge"}
_RARITIES = {"normal", "magic", "rare"}


def _new_item(base, name, level, rarity, corrupted, mirrored):
    if rarity not in _RARITIES:
        raise ValueError("Choose a normal, magic or rare equipment item.")
    if isinstance(level, str) and level.isdecimal():
        level = int(level)
    if type(level) is not int or not 1 <= level <= 100:
        raise ValueError("An item level between 1 and 100 is required.")
    return dict(base=base, name=name, level=level, rarity=rarity, mods=[],
                warnings=[], corrupted=corrupted, mirrored=mirrored)


def _mod(key, values, raw, side, name, flags, tier=None, candidates=()):
    return dict(key=key, values=values, raw=raw, side=side, name=name,
                fractured="fractured" in flags, crafted="crafted" in flags,
                desecrated="desecrated" in flags, tier=tier, candidates=list(candidates))


def _flags(value):
    if not isinstance(value, list) or any(not isinstance(s, str) for s in value):
        raise ValueError("Invalid Craft of Exile flags.")
    return {s.lower() for s in value}


def _export(text, catalog):
    if text.lower().startswith(("http://", "https://")):
        link = urlsplit(text.replace("\\&", "&").replace("&amp;", "&"))
        if link.hostname not in {"craftofexile.com", "www.craftofexile.com", "beta.craftofexile.com"}:
            raise ValueError("Paste a Craft of Exile PoE2 link or a copied item.")
        query = parse_qs(link.query, max_num_fields=100)
        if query.get("game", ["poe2"])[0] != "poe2" or "details" not in query:
            raise ValueError("Choose a PoE2 link with item details or paste the exported item JSON.")
        data = query["details"][0].replace(" ", "+")
        try:
            text = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True).decode("utf-8-sig")
        except (binascii.Error, UnicodeError, ValueError) as exc:
            raise ValueError("The Craft of Exile item link is incomplete or damaged.") from exc
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid item JSON. Copy the entire item from Craft of Exile.") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("i"), str) or not obj["i"].lower().startswith("metadata/items/"):
        raise ValueError("Expected Craft of Exile item JSON with a Metadata/Items/ base.")
    base = obj["i"]
    data = catalog["bases"].get(base, {})
    flags = _flags(obj.get("f", []))
    item = _new_item(base, data.get("name", base.split("/")[-1]), obj.get("l"),
                     str(obj.get("r", "")).lower(), bool(flags & {"corrupted", "c"}) or obj.get("corrupted") is True,
                     bool(flags & {"mirrored", "mirror"}) or obj.get("mirrored") is True)
    if not data:
        item["warnings"].append(f"Unknown equipment base {base}. Select the base manually.")
    entries = obj.get("m")
    if not isinstance(entries, list) or len(entries) > 24:
        raise ValueError("The Craft of Exile item needs a modifier list.")
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("k"), str) or not entry["k"]:
            raise ValueError("Invalid Craft of Exile modifier key.")
        key = entry["k"]
        values = entry.get("v")
        if values is None:
            values = []
        if not isinstance(values, list) or any(type(n) not in (int, float) or not -1e9 < n < 1e9 for n in values):
            raise ValueError(f"Invalid rolls for {key}.")
        meta = catalog["mods"].get(key, {})
        if meta.get("side") == "implicit":
            continue
        flags = _flags(entry.get("f", []))
        if flags & {"f", "fracture", "fractured"}:
            flags.add("fractured")
        if meta.get("source") == "abyss":
            flags.add("desecrated")
        if not meta:
            item["warnings"].append(f"Unknown modifier {key}. Review it before calculating.")
        item["mods"].append(_mod(key, values, meta.get("text", key), meta.get("side", ""),
                                 meta.get("name") or key, flags))
    return item


def _fold(text):
    return " ".join(text.casefold().replace("’", "'").split())


def _find_base(display, category, bases):
    label = _fold(display)
    matches = []
    for key, base in bases.items():
        name = _fold(base["name"])
        if not name or f" {name} " not in f" {label} ":
            continue
        score = (name == label, _fold(base.get("category", "")) == _fold(category), len(name))
        matches.append((score, key))
    if not matches:
        return ""
    matches.sort(reverse=True)
    if len(matches) > 1 and matches[0][0] == matches[1][0]:
        return ""
    return matches[0][1]


def _clean_stat(text):
    return _RANGE.sub("", _MARK.sub("", _BRACKET_TIER.sub("", text))).strip()


def _pattern(text):
    text = _fold(text).replace("−", "-")
    return re.sub(r"[+-]?#", "#", re.sub(_NUMBER, "#", text))


def _rolls(text):
    values = []
    for value in re.findall(_NUMBER, text.replace("−", "-")):
        roll = float(value) if "." in value else int(value)
        if not -1e9 < roll < 1e9:
            raise ValueError("Invalid modifier value in copied item.")
        values.append(roll)
    return values


def _eligible(meta, tags):
    for tag, weight in meta.get("weights", []):
        if tag in tags or tag == "default":
            return weight > 0
    return not meta.get("weights")


class _Matcher:
    def __init__(self, item, catalog):
        self.item = item
        self.mods = catalog["mods"]
        self.patterns = defaultdict(list)
        tags = set(catalog["bases"].get(item["base"], {}).get("tags", []))
        for key, meta in self.mods.items():
            if meta.get("side") not in {"prefix", "suffix"}:
                continue
            if tags and meta.get("source") != "essence" and not _eligible(meta, tags):
                continue
            self.patterns[_pattern(meta.get("text", ""))].append(key)

    def match(self, raw, header=""):
        side_match = _SIDES.search(header)
        side = side_match[1].lower() if side_match else ""
        quoted = re.search(r'["“]([^"”]+)["”]', header)
        name = quoted[1] if quoted else ""
        tier = _TIER.search(header) or _BRACKET_TIER.search(raw)
        flags = set(re.findall(r"\b(fractured|crafted|desecrated)\b", header.lower()))
        flags.update(s.lower() for s in _MARK.findall(raw))
        clean = _clean_stat(raw)
        values = _rolls(clean)
        keys = self.patterns.get(_pattern(clean), [])
        if name:
            keys = [k for k in keys if _fold(self.mods[k].get("name", "")) == _fold(name)]
        keys = [k for k in keys if not side or self.mods[k]["side"] == side]
        if "desecrated" in flags:
            # The Well of Souls can offer a regular affix as a desecrated choice.
            keys = [k for k in keys if self.mods[k].get("source") in {"normal","abyss"}]
        elif not name:
            keys = [k for k in keys if self.mods[k].get("source") != "abyss"]
        if len(keys) > 1 or not name:
            possible = []
            for key in keys:
                ranges = self.mods[key].get("ranges", [])
                if not ranges or (len(ranges) == len(values) and all(
                    min(r) <= value <= max(r) for value, r in zip(values, ranges)
                )):
                    possible.append(key)
            keys = possible
        if len(keys) > 1:
            available = [k for k in keys if self.mods[k].get("level", 0) <= self.item["level"]]
            if available:
                keys = available
        key = keys[0] if len(keys) == 1 else ""
        data = self.mods.get(key, {})
        return _mod(key, values, raw, side or data.get("side", ""), name or data.get("name") or raw,
                    flags, int(tier[1]) if tier else None, keys if not key else ())

    def append(self, mod):
        if not mod["key"]:
            reason = "Multiple possible modifiers" if mod["candidates"] else "Unrecognized modifier"
            self.item["warnings"].append(f"{reason}: {mod['raw']}. Review it before calculating.")
        self.item["mods"].append(mod)


def _tooltip(text, catalog):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 350 or any(len(line) > 4096 for line in lines):
        raise ValueError("Paste one item at a time.")
    rarity = [i for i, line in enumerate(lines) if line.lower().startswith("rarity:")]
    if len(rarity) != 1:
        raise ValueError("Paste one English PoE2 item (Ctrl+Alt+C) or Craft of Exile item JSON.")
    idx = rarity[0]
    category = next((s.partition(":")[2].strip() for s in lines if s.lower().startswith("item class:")), "")
    rarity = lines[idx].partition(":")[2].strip().lower()
    header = []
    for line in lines[idx+1:]:
        if line.startswith("----"):
            break
        header.append(line)
    if not header:
        raise ValueError("The item has no base name.")
    level = next((i for i, line in enumerate(lines) if line.lower().startswith("item level:")), None)
    if level is None:
        raise ValueError("The item level is missing. Copy the item from the game again.")
    base = _find_base(header[-1], category, catalog["bases"])
    states = {_fold(line) for line in lines}
    item = _new_item(base, header[0], lines[level].partition(":")[2].strip(), rarity,
                     "corrupted" in states, "mirrored" in states)
    if "unidentified" in states:
        raise ValueError("Identify the item before importing its modifiers.")
    if not base:
        item["warnings"].append(f"Could not uniquely identify {header[-1]}. Select the base manually.")
    matcher = _Matcher(item, catalog)
    head = ""
    stats = []
    plain = False
    for line in lines[level+1:] + ["--------"]:
        if _BRACKET_TIER.fullmatch(line) and head and not stats:
            head += " " + line
            continue
        if line.startswith("----") or _HEADER.fullmatch(line) or _BRACKET_TIER.fullmatch(line):
            if head and (_SIDES.search(head) or not _NON_AFFIX.search(head)):
                matcher.append(matcher.match("\n".join(stats) or head, head))
            elif not head:
                for stat in stats:
                    matcher.append(matcher.match(stat))
                    plain = True
            head = "" if line.startswith("----") else line
            stats = []
        elif (line.casefold() not in {"corrupted", "mirrored", "fractured item", "desecrated item", "split", "synthesised item"}
              and not _IGNORE.intersection(tag.lower() for tag in _MARK.findall(line))
              and not line.lower().startswith(("note:", "sockets:", "quality:", "requires:", "grants skill:"))
              and not line.startswith("(")):
            stats.append(line)
    if plain or (rarity != "normal" and not item["mods"]):
        item["warnings"].insert(0, "Basic copy can merge multiple affixes. Use Ctrl+Alt+C in-game to verify the exact modifiers.")
    if "fractured item" in states and not any(m["fractured"] for m in item["mods"]):
        item["warnings"].append("Fractured item: the locked modifier could not be identified. Use Ctrl+Alt+C.")
    return item


def parse_item(text, catalog):
    """Parse a single paste locally. Unknown modifiers remain visible for correction."""
    if not isinstance(text, str) or not text.strip() or len(text) > 131072:
        raise ValueError("Paste one item, up to 128 KB.")
    text = text.strip().strip("\ufeff`").strip()
    if text.lower().startswith(("http://", "https://", "{", "[")):
        return _export(text, catalog)
    return _tooltip(text, catalog)
