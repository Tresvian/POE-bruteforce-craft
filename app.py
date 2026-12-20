"""Standalone PoE2 Workshop desktop launcher and local API."""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import solver
from imports import parse_item
from prices import get_prices


ROOT = Path(__file__).resolve().parent
UI = ROOT / "ui"
ASSETS = {
    "index.html": "text/html; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "bases.js": "text/javascript; charset=utf-8",
    "bases.css": "text/css; charset=utf-8",
    "modifiers.js": "text/javascript; charset=utf-8",
    "modifiers.css": "text/css; charset=utf-8",
    "forge.png": "image/png",
    "app.ico": "image/x-icon",
}
SAMPLE_JSON = """{"i":"Metadata/Items/Armours/BodyArmours/FourBodyStrInt1","m":[{"k":"AttackerTakesDamage1","v":[2,3],"f":[],"p":null},{"k":"LocalBaseArmourAndEnergyShield1","v":[11,6],"f":[],"p":null},{"k":"Strength1","v":[6],"f":[],"p":null},{"k":"ArmourAppliesToElementalDamage1","v":[14],"f":[],"p":null},{"k":"AbyssModBodyShieldKurgalSuffixManaRecoup","v":[10],"f":[],"p":null},{"k":"IncreasedLife1","v":[17],"f":[],"p":null}],"ns":null,"s":[],"q":0,"qt":null,"l":2,"r":"rare","if":[],"ip":[],"e":[],"p":{"armour":25,"energyshield":16},"di":[],"ig":0,"ms":0,"f":["a"],"pt":null,"id":null}"""


def dispatch(action, payload, catalog):
    if action == "ping":
        return {"ok": True}
    if action == "init":
        return {"bases": catalog["bases"], "example": parse_item(SAMPLE_JSON, catalog)}
    if action == "parse":
        return parse_item(payload["text"], catalog)
    if action == "prices":
        return get_prices(payload.get("league", ""))
    if action == "mods":
        return solver.mod_options(payload["base"], payload.get("keys", []), catalog)
    if action == "solve":
        return solver.solve(payload, catalog)
    raise ValueError("Unknown action.")


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass  # Avoid logging the private session URL. Desktop builds have no console.

    def reply(self, status, body, mime="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def endpoint(self):
        server = self.server
        path = self.path.partition("?")[0]
        if (self.headers.get("Host") != server.host
                or self.headers.get("Origin", server.origin) != server.origin
                or not path.startswith(server.prefix)):
            self.reply(404, b'{"error":"Invalid session."}')
            return None
        server.last_activity = time.monotonic()
        return path[len(server.prefix):]

    def do_GET(self):
        name = self.endpoint()
        if name is None:
            return
        name = name or "index.html"
        if name not in ASSETS:
            self.reply(404, b'{"error":"Unknown resource."}')
            return
        self.reply(200, (UI / name).read_bytes(), ASSETS[name])

    def do_POST(self):
        action = self.endpoint()
        if action is None:
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= 1_048_576:
                raise ValueError("Expected a JSON request up to 1 MiB.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object.")
            result = dispatch(action, payload, self.server.catalog)
            body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
        except Exception as exc:
            self.reply(400, json.dumps({"error": str(exc)}).encode())
            return
        self.reply(200, body)


class Workshop(ThreadingHTTPServer):
    def __init__(self, catalog):
        super().__init__(("127.0.0.1", 0), Handler)
        self.catalog = catalog
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.prefix = "/" + secrets.token_urlsafe(24) + "/"
        self.url = self.origin + self.prefix
        self.last_activity = time.monotonic()
        self.timeout = 1

    def run(self):
        while time.monotonic() - self.last_activity < 90:
            self.handle_request()


def launch(url):
    for suffix in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            if os.environ.get(var):
                browser = Path(os.environ[var]) / suffix
                if browser.is_file():
                    try:
                        subprocess.Popen([str(browser), "--app=" + url, "--window-size=1440,960"])
                        return
                    except OSError:
                        continue
    if not webbrowser.open(url):
        raise RuntimeError("Could not launch a browser. Open " + url)


def main():
    parser = argparse.ArgumentParser(description="Exile Forge")
    parser.add_argument("--serve", action="store_true", help="Print local URL without opening a window.")
    parser.add_argument("--self-test", action="store_true", help="Check bundled data, assets and sample plan.")
    parser.add_argument("--test-market", action="store_true", help="Include exchange access in the self-test.")
    args = parser.parse_args()
    catalog = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    if args.self_test or args.test_market:
        for name in ASSETS:
            if not (UI / name).stat().st_size:
                raise RuntimeError("Missing UI asset " + name)
        example = parse_item(SAMPLE_JSON, catalog)
        current = {"base": example["base"], "level": 75, "mods": [], "rarity": "normal"}
        quotes = get_prices()["prices"] if args.test_market else {}
        result = solver.solve({"current": current, "target": example, "prices":quotes}, catalog)
        if len(result["routes"]) != 3 or len(solver.essence_data()) < 70:
            raise RuntimeError("Missing sample routes or essence data.")
        if args.test_market and ("Divine Orb" not in quotes or result["routes"][1]["expected"] is None):
            raise SystemExit(2)
        if sys.stdout:
            print("Exile Forge self-test passed.")
        return
    with Workshop(catalog) as server:
        if args.serve:
            if sys.stdout:
                print(server.url, flush=True)
        else:
            launch(server.url)
        server.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
