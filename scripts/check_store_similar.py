#!/usr/bin/env python3
"""Games the user doesn't own come from Steam's store, and only what is fit to show.

"Show games you don't own" adds a row to Similar games. The store's list for a game is
a web page of bare ids; their names, tags and covers come from Steam's item service.
Offline, against replies in the shape both gave in December 2026:

  * one page and one request for all its games, then a week from the cache;
  * the page is only ever fetched from store.steampowered.com;
  * bundles, the game itself, DLC, unreleased and untagged entries are left out;
  * covers are Steam CDN addresses, whatever the reply says;
  * a failure is an answer, not an exception, and an old answer beats none.
"""
import asyncio, importlib.util, json, logging, os, sys, tempfile, types, urllib.parse

ROOT = os.environ.get("EGV_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="egv-store-")
stub = types.ModuleType("decky")
for name in ("DECKY_PLUGIN_SETTINGS_DIR", "DECKY_PLUGIN_RUNTIME_DIR", "DECKY_PLUGIN_LOG_DIR", "DECKY_PLUGIN_DIR"):
    setattr(stub, name, TMP)
stub.logger = logging.getLogger("decky-store-gate")
stub.logger.addHandler(logging.NullHandler())
stub.logger.propagate = False
async def _emit(event, *args):
    return None
stub.emit = _emit
sys.modules["decky"] = stub
spec = importlib.util.spec_from_file_location("egv_main", os.path.join(ROOT, "main.py"))
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  OK   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {extra}")

def item(i, name="Game", **more):
    return {"success": 1, "visible": True, "type": 0, "appid": i, "name": f"{name} {i}", "tagids": list(range(1, 25)),
            "assets": {"asset_url_format": f"steam/apps/{i}/${{FILENAME}}?t=1", "library_capsule": "ab/library_600x900.jpg", "header_2x": "header_2x.jpg", "header": "header.jpg"},
            "reviews": {"summary_filtered": {"percent_positive": 91, "review_count": 500}}, **more}

ITEMS = {20: item(20), 30: item(30, type=4), 40: item(40, release={"is_coming_soon": True}), 50: item(50, visible=False),
         60: item(60, tagids=[]),
         70: item(70, assets={}, reviews={"summary_filtered": {"percent_positive": 100, "review_count": 3}}), 80: {"success": 42, "appid": 80},
         90: item(90, assets={"asset_url_format": "@evil.example/${FILENAME}", "library_capsule": "x.jpg"})}
PAGE = "".join(f'<a data-ds-appid="{i}" href="#"></a>' for i in (10, 20, 20, 30, 40, 50, 60, 70, 80, 90)) + \
    '<a data-ds-appid="1,2,3"></a><a data-ds-appid="x"></a>'
asked = []
def get_text(url, hosts):
    asked.append((url, tuple(hosts)))
    if isinstance(PAGE, Exception):
        raise PAGE
    return PAGE
def get_json(url, headers=None):
    asked.append((url, None))
    q = json.loads(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["input_json"][0])
    asked[-1] = (url, q)
    return {"response": {"store_items": [ITEMS[i["appid"]] for i in q["ids"] if i["appid"] in ITEMS]}}
main._http_get_text, main._http_get_json = get_text, get_json
P = main.Plugin()
ask = lambda *a: asyncio.run(P.get_store_similar(*a))

r = ask(10, "german", "de")
check("only games that are out, with tags", [g["id"] for g in r.get("items", [])] == [20, 70, 90], r)
check("name, tags and review score", (r["items"][0]["name"], len(r["items"][0]["tags"]), r["items"][0]["reviewPct"]) == ("Game 20", 20, 91))
check("a score from a few reviews counts as none", (r["items"][0]["reviews"], r["items"][1]["reviewPct"]) == (500, 0), r["items"][1])
check("the cover is on Steam's CDN",
      r["items"][0]["cover"] == "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/20/ab/library_600x900.jpg?t=1",
      r["items"][0]["cover"])
check("the sharper picture when there is one, nothing when there is none",
      (r["items"][0]["header"].rsplit("/", 1)[-1], r["items"][0]["hero"], r["items"][1]["cover"]) == ("header_2x.jpg?t=1", "", ""),
      r["items"][0])
check("no picture can come from anywhere else",
      all(urllib.parse.urlsplit(g[k]).hostname in (None, "shared.fastly.steamstatic.com")
          for g in r["items"] for k in ("cover", "header", "hero")), r["items"])
check("one page and one request", len(asked) == 2, asked)
check("the page comes from the store, and nowhere else",
      asked[0] == ("https://store.steampowered.com/recommended/morelike/app/10/", ("store.steampowered.com",)), asked[0])
check("asked for each game once, not for the game itself or bundles",
      [i["appid"] for i in asked[1][1]["ids"]] == [20, 30, 40, 50, 60, 70, 80, 90], asked[1][1]["ids"])
check("in the user's language and country", asked[1][1]["context"] == {"language": "german", "country_code": "DE"})
asked.clear()
check("then from the cache", ask(10, "german", "de") == r and not asked, asked)

PAGE = OSError("offline")
check("no connection: an answer, not an exception", ask(11)["ok"] is False)
asked.clear()
check("...that isn't asked for again right away", ask(11)["ok"] is False and not asked)
path = main._cache_path("store_similar", "10_german_de")
with open(path, encoding="utf-8") as fh:
    entry = json.load(fh)
entry["fetched_at"] -= main.TTL["store_similar"] + 60
with open(path, "w", encoding="utf-8") as fh:
    json.dump(entry, fh)
check("an old answer beats none", ask(10, "german", "de") == r)
PAGE = "<html>nothing</html>"
check("a game the store has nothing for", ask(12)["ok"] is False)
check("not an app id", ask("x")["ok"] is False and ask(None)["ok"] is False)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
