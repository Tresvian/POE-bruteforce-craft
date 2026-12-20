"""Read PoE2 exchange estimates from https://poe.ninja/docs/api."""

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API = "https://poe.ninja/poe2/api/economy/"
CATEGORIES = ("Currency", "Essences", "Ritual", "Abyss", "Breach", "Forgemarks")
_cache = {}
_refresh = Lock()


def _fetch(path):
    """Coalesce refreshes in-process. Revalidate cached data on the next pull."""
    cached = _cache.get(path)
    if cached and time.monotonic() < cached["expires"]:
        return cached["body"], cached["asof"]
    headers = {"User-Agent": "PoE2-Workshop/1.0 (personal desktop)", "Accept": "application/json"}
    if cached and cached["etag"]:
        headers["If-None-Match"] = cached["etag"]
    try:
        with urlopen(Request(API + path, headers=headers), timeout=6) as response:
            body = json.loads(response.read(4 * 1024 * 1024))
            metadata = response.headers
    except HTTPError as exc:
        if exc.code != 304 or not cached:
            raise
        body, metadata = cached["body"], exc.headers
        exc.close()
    asof = datetime.now(timezone.utc).isoformat(timespec="seconds")
    control = metadata.get("Cache-Control", "").lower()
    if "no-store" not in control:
        age = re.search(r"\bmax-age=(\d+)", control)
        ttl = max(300, int(age[1]) if age else 0)
        _cache[path] = {
            "body": body, "asof": asof, "expires": time.monotonic() + ttl,
            "etag": metadata.get("ETag", cached["etag"] if cached else ""),
        }
    return body, asof


def _positive(number):
    return type(number) in (float, int) and math.isfinite(number) and number > 0


def _convert(data):
    core = data["core"]
    rates = core["rates"]
    primary = core["primary"]
    scale = 1.0 if primary == "exalted" else rates.get("exalted")
    if not _positive(scale):
        raise ValueError("no Exalted Orb exchange rate")
    names = {item["id"]: item["name"] for item in data["items"] + core["items"]}
    prices = {}
    for row in data["lines"]:
        value, name = row.get("primaryValue"), names.get(row["id"])
        if name and _positive(value) and _positive(value * scale):
            prices[name] = value * scale
    if not prices:
        raise ValueError("no quotes")
    # Core rates are units per primary orb. The 'exalted' line itself is rounded.
    prices["Exalted Orb"] = 1.0
    if primary in names:
        prices[names[primary]] = scale
    return prices


def _category(league, category):
    path = "exchange/current/overview?" + urlencode({"league": league, "type": category})
    try:
        body, asof = _fetch(path)
        return _convert(body), asof, ""
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        return {}, "", f"{category} ({exc})"


def get_prices(league=""):
    """Return a single-league snapshot. Missing quotes are omitted, never set to zero."""
    result = {"league": league, "leagues": [], "prices": {}, "asof": "",
              "source": API + "leagues", "error": ""}
    with _refresh:
        try:
            leagues, _ = _fetch("leagues")
            ids = [league_info["id"] for league_info in leagues if league_info.get("id")]
            if not ids or not all(isinstance(name, str) for name in ids):
                raise ValueError("missing league IDs")
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as exc:
            result["error"] = f"League list unavailable ({exc})"
            return result
        result["leagues"] = ids
        league = league or ids[0]
        if league not in ids:
            result["error"] = "Select an active PoE2 economy league."
            return result
        result["league"] = league
        result["source"] = API + "exchange/current/overview?" + urlencode({"league": league, "type": "Currency"})
        failures = []
        with ThreadPoolExecutor(max_workers=3) as pool:
            for prices, stamp, error in pool.map(lambda category: _category(league, category), CATEGORIES):
                if error:
                    failures.append(error)
                    continue
                for name, value in prices.items():
                    result["prices"].setdefault(name, value)
                result["asof"] = min(result["asof"] or stamp, stamp)
        if failures:
            result["error"] = "Missing prices for " + ", ".join(failures)
    return result


if __name__ == "__main__":
    import sys

    snapshot = get_prices(" ".join(sys.argv[1:]))
    print(json.dumps(snapshot, indent=2))
    if snapshot["prices"]:
        assert snapshot["prices"]["Exalted Orb"] == 1.0
        assert all(_positive(v) for v in snapshot["prices"].values())
