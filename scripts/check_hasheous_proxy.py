"""EnhancedGV's Hasheous app key must unlock IGDB artwork, and go nowhere else.

Release builds carry an application key for Hasheous (written into the package
by CI from a repository secret, never committed). It unlocks Hasheous' IGDB
proxy, so non-Steam games get IGDB covers, screenshots and genres without the
user setting up IGDB credentials. This gate checks, offline:

  * the key is read from the package, and anything that doesn't look like one
    is ignored;
  * it is sent only to hasheous.org, only in the X-Client-API-Key header, over
    verified TLS, through the opener that refuses redirects;
  * it never reaches a log line, the settings the panel receives, or the cache;
  * the proxy's reply shape ({"<id>": {...}} lists, ISO dates, companies as bare
    ids) parses into the same artwork and details IGDB's own API gives;
  * the user's own IGDB credentials win when saved, and with neither, nothing
    is requested at all.

With --live and HASHEOUS_CLIENT_API_KEY set (CI passes the secret to a separate,
non-blocking step), it also asks the real proxy for a known game and prints the
reply's shape, never the key. Without the variable, --live skips.
"""
import asyncio, importlib.util, io, json, logging, os, re, sys, tempfile, time, types, urllib.error, urllib.parse

LIVE = "--live" in sys.argv
LIVE_KEY = os.environ.get("HASHEOUS_CLIENT_API_KEY", "").strip()
if LIVE and not LIVE_KEY:
    print("SKIP - no HASHEOUS_CLIENT_API_KEY in this run (fork PR or secret not set).")
    sys.exit(0)

ROOT = os.environ.get("EGV_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="egv-hasheous-")
PLUGIN_DIR = os.path.join(TMP, "plugin")   # never the repo: the key file goes here
stub = types.ModuleType("decky")
for name, sub in (("DECKY_PLUGIN_SETTINGS_DIR", "settings"), ("DECKY_PLUGIN_RUNTIME_DIR", "data"),
                  ("DECKY_PLUGIN_LOG_DIR", "logs")):
    path = os.path.join(TMP, sub); os.makedirs(path, exist_ok=True); setattr(stub, name, path)
os.makedirs(PLUGIN_DIR, exist_ok=True)
stub.DECKY_PLUGIN_DIR = PLUGIN_DIR
LOG = io.StringIO()
stub.logger = logging.getLogger("decky-hasheous-gate")
stub.logger.addHandler(logging.StreamHandler(LOG))
stub.logger.setLevel(logging.DEBUG)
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

def put_key(value):
    if value is None:
        if os.path.exists(main.HASHEOUS_KEY_FILE):
            os.remove(main.HASHEOUS_KEY_FILE)
        return
    with open(main.HASHEOUS_KEY_FILE, "w", encoding="utf-8") as fh:
        fh.write(value)

def run(coro):
    return asyncio.run(coro)

if LIVE:
    print("== live: Hasheous' IGDB proxy with the real app key ==")
    put_key(LIVE_KEY)
    check("the key in this run is accepted as a key", main._hasheous_app_key() == LIVE_KEY)
    try:
        raw = main._hasheous_proxy_get_sync(
            "Game", {"Id": 1103, "expandColumns": main.HASHEOUS_IGDB_EXPAND}, LIVE_KEY)
    except urllib.error.HTTPError as exc:
        raw = None
        check("the proxy answers", False, f"HTTP {exc.code}")
    if isinstance(raw, dict):
        check("the proxy answers with a game", True)
        print("     reply keys and types (values not shown):")
        for k in sorted(raw):
            v = raw[k]
            inner = ""
            if isinstance(v, dict) and v:
                first = next(iter(v.values()))
                inner = (f" keyed by {list(v)[:2]}..., items {sorted(first)[:6]}"
                         if isinstance(first, dict) else f" keys {sorted(v)[:6]}")
            print(f"       {k}: {type(v).__name__}{inner}")
    async def _no_creds(self):
        return (None, None)
    main.Plugin._igdb_ready = _no_creds   # the app-key path, not a user's own credentials
    delta = run(main.Plugin()._igdb_delta(1103))
    check("Super Metroid gets a name", bool(delta.get("name")), delta.get("name"))
    check("and a cover", str(delta.get("header_image", "")).startswith("https://images.igdb.com/"),
          delta.get("header_image"))
    check("and screenshots", len(delta.get("screenshots") or []) > 0, len(delta.get("screenshots") or []))
    check("and genres", len(delta.get("genres") or []) > 0, delta.get("genres"))
    check("and a developer or publisher", bool(delta.get("developers") or delta.get("publishers")),
          (delta.get("developers"), delta.get("publishers")))
    check("and a release date", bool(delta.get("release_date")), delta.get("release_date"))

    print("== live: IGDB's own search through the app, per system (with timings) ==")
    try:
        t0 = time.monotonic()
        raw = main._hasheous_proxy_get_sync(
            "Search/Platform/130/Game", {"SearchString": "Kirby and the Forgotten Land"}, LIVE_KEY)
        ms = int((time.monotonic() - t0) * 1000)
        first = raw[0] if isinstance(raw, list) and raw else {}
        print(f"     raw search reply: {type(raw).__name__} of {len(raw) if isinstance(raw, list) else '?'}"
              f" in {ms} ms; first item's keys: {sorted(first)[:14] if isinstance(first, dict) else '-'}")
    except urllib.error.HTTPError as exc:
        check("the search endpoint answers", False, f"HTTP {exc.code}")
    try:
        raw = main._hasheous_proxy_get_sync(
            "Search/Platform/130/Game", {"SearchString": "Super Smash Bros. Ultimate"}, LIVE_KEY)
        print("     Hasheous' own top results for 'Super Smash Bros. Ultimate' on the Switch:")
        for g in (raw if isinstance(raw, list) else [])[:6]:
            g = main._from_hasheous_proxy(g)
            print(f"       {main._igdb_pick(g, 'id')}: {main._igdb_pick(g, 'name')!r} "
                  f"(game_type {main._igdb_pick(g, 'game_type')}, "
                  f"edition of {main._igdb_pick(g, 'version_parent') or '-'}, "
                  f"adds to {main._igdb_pick(g, 'parent_game') or '-'})")
    except urllib.error.HTTPError as exc:
        print(f"     (search for Smash: HTTP {exc.code})")
    P = main.Plugin()
    for title, system, want, year in (
            ("Kirby and the Forgotten Land", "Nintendo Switch", "Kirby and the Forgotten Land", "2022"),
            ("Metroid Dread", "Nintendo Switch", "Metroid Dread", "2021"),
            ("The Legend of Zelda: Link's Awakening", "Nintendo Switch",
             "The Legend of Zelda: Link's Awakening", "2019"),
            ("Super Mario World", "Super Nintendo Entertainment System", "Super Mario World", "1990"),
            ("Pokemon Emerald", "Game Boy Advance", "Pokémon Emerald Version", "2004"),
            ("Super Smash Bros. Ultimate", "Nintendo Switch", "Super Smash Bros. Ultimate", "2018")):
        t0 = time.monotonic()
        r = run(P._hasheous_igdb_resolve(title, system))
        ms = int((time.monotonic() - t0) * 1000)
        check(f"{title!r} on {system}: {r.get('name')!r} ({r.get('year')}), IGDB {r.get('id')}, {ms} ms",
              r.get("ok") is True and main._norm_title(r.get("name")) == main._norm_title(want)
              and r.get("year") == year, r)
    t0 = time.monotonic()
    found = run(P._hasheous_igdb_resolve("Kirby and the Forgotten Land", "Nintendo Switch"))
    print(f"     the same search again (Hasheous' cache): {int((time.monotonic() - t0) * 1000)} ms")
    if found.get("ok"):
        t0 = time.monotonic()
        game = run(P._hasheous_igdb_game(int(found["id"]), LIVE_KEY))
        check(f"details for it through the app, companies named: "
              f"{int((time.monotonic() - t0) * 1000)} ms",
              isinstance(game, dict) and bool(game.get("involved_companies")),
              (game or {}).get("involved_companies") if isinstance(game, dict) else game)
    check("the key is in no log line", LIVE_KEY not in LOG.getvalue())
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)

KEY = "egv-test-key-0123456789abcdef"

print("== the key is read from the package, and only if it looks like one ==")
put_key(None)
check("no file: no key", main._hasheous_app_key() == "")
put_key(KEY + "\n")
check("a key file is read (trailing newline ignored)", main._hasheous_app_key() == KEY)
for bad in ("short", "has a space in it", "line1\nline2-0123456789", "x" * 600):
    put_key(bad)
    check(f"rejected: {bad[:20]!r}", main._hasheous_app_key() == "")
put_key(KEY)

# A fake network: what each proxy endpoint answers, plus a record of every
# request as it would leave the device.
GAME = {
    "id": 1103, "name": "Super Metroid", "summary": "Samus returns to Zebes.",
    "url": "https://www.igdb.com/games/super-metroid",
    "first_release_date": "1994-03-19T00:00:00+00:00",
    "cover": {"id": 77, "image_id": "co1abc"},
    "screenshots": {"11": {"id": 11, "image_id": "sc1"}, "12": {"id": 12, "image_id": "sc2"}},
    "artworks": {"21": {"id": 21, "image_id": "ar1"}},
    "genres": {"8": {"id": 8, "name": "Platform"}, "31": {"id": 31, "name": "Adventure"}},
    "platforms": {"19": {"id": 19, "name": "Super Nintendo Entertainment System"}},
    "involved_companies": {"501": {"id": 501, "company": 70, "developer": True, "publisher": False},
                           "502": {"id": 502, "company": 71, "developer": False, "publisher": True},
                           "503": {"id": 503, "company": 72, "developer": False, "publisher": False}},
}
COMPANIES = {70: {"id": 70, "name": "Nintendo R&D1"}, 71: {"id": 71, "name": "Nintendo"}}
sent = []
class Reply(io.BytesIO):
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
def fake_open(req, timeout=None):
    sent.append(req)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(req.full_url).query))
    if req.full_url.startswith(main.HASHEOUS_PROXY_IGDB + "/Game?"):
        return Reply(json.dumps(GAME).encode())
    if req.full_url.startswith(main.HASHEOUS_PROXY_IGDB + "/Company?"):
        return Reply(json.dumps(COMPANIES.get(int(q.get("Id", 0)), {})).encode())
    raise AssertionError(f"unexpected request {req.full_url}")
main._IGDB_OPENER.open = fake_open
main._read_cache_entry = lambda kind, key: (None, False)
writes = []
main._write_cache = lambda kind, key, data, negative=False: writes.append((kind, key, data))
async def no_creds(self):
    return (None, None)
main.Plugin._igdb_ready = no_creds
P = main.Plugin()

print("== without IGDB credentials, the app key brings IGDB's artwork ==")
delta = run(P._igdb_delta(1103))
check("cover from the expanded cover object",
      delta.get("header_image") == main._igdb_img("co1abc", main.IGDB_SIZE_COVER), delta.get("header_image"))
check("screenshots from the {id: {...}} map, artworks after",
      [s["thumb"].rsplit("/", 1)[-1] for s in delta.get("screenshots", [])] == ["sc1.jpg", "sc2.jpg", "ar1.jpg"],
      delta.get("screenshots"))
check("genres by name", [g["description"] for g in delta.get("genres", [])] == ["Platform", "Adventure"],
      delta.get("genres"))
check("developer and publisher named by follow-up lookups",
      (delta.get("developers"), delta.get("publishers")) == (["Nintendo R&D1"], ["Nintendo"]),
      (delta.get("developers"), delta.get("publishers")))
check("an uncredited company costs no lookup",
      not any("Id=72" in r.full_url for r in sent), [r.full_url for r in sent])
check("name carried for IGDB-matched panels", delta.get("name") == "Super Metroid", delta.get("name"))
check("ISO release date read as a date", delta.get("release_date") == "19 Mar, 1994", delta.get("release_date"))
check("platform carried", (delta.get("categories") or [{}])[0].get("description")
      == "Super Nintendo Entertainment System", delta.get("categories"))

print("== the key goes only to hasheous.org, in its header, never redirected ==")
check("requests were made", len(sent) == 3, len(sent))
for r in sent:
    parts = urllib.parse.urlsplit(r.full_url)
    check(f"{parts.path} is https://hasheous.org", (parts.scheme, parts.hostname) == ("https", "hasheous.org"))
    check("key in the X-Client-API-Key header", r.get_header("X-client-api-key") == KEY, r.header_items())
    check("key not in the URL", KEY not in r.full_url)
check("the opener refuses redirects",
      any(isinstance(h, main._NoRedirect) for h in main._IGDB_OPENER.handlers))
real_verify = main._ssl_verifies
main._ssl_verifies = lambda ctx=None: False
before = len(sent)
try:
    main._hasheous_proxy_get_sync("Game", {"Id": 1}, KEY)
    check("without TLS verification the key is not sent", False)
except RuntimeError:
    check("without TLS verification the key is not sent", len(sent) == before)
main._ssl_verifies = real_verify

print("== the key never reaches a log, the panel's settings or the cache ==")
def rejecting_open(req, timeout=None):
    raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, None)
main._IGDB_OPENER.open = rejecting_open
LOG.truncate(0)
check("a rejected key degrades to no data", run(P._igdb_delta(99)) == {})
check("the failure is logged without the key", "401" in LOG.getvalue() and KEY not in LOG.getvalue(),
      LOG.getvalue())
main._IGDB_OPENER.open = fake_open
settings = run(P.get_settings())
check("the panel is told a key exists", settings.get("hasheousAppKey") is True, settings.get("hasheousAppKey"))
check("but never the key", KEY not in json.dumps(settings))
run(P.set_settings({**settings, "hasheousAppKey": True}))
on_disk = open(main.SETTINGS_FILE, encoding="utf-8").read() if os.path.exists(main.SETTINGS_FILE) else ""
check("a report, never saved as a setting", "hasheousAppKey" not in on_disk)
check("no cache write holds the key", all(KEY not in json.dumps(d) for _k, _i, d in writes))

print("== EnhancedGV's Hasheous app answers first; the user's own account is the fallback ==")
asked_own = []
async def creds(self):
    return ("cid", "tok")
async def own_game(self, igdb_id, cid, token):
    asked_own.append(igdb_id)
    return {"id": igdb_id, "name": "From IGDB itself", "cover": {"image_id": "own"}}
main.Plugin._igdb_ready = creds
main.Plugin._igdb_game = own_game
sent.clear()
d = run(P._igdb_delta(5))
check("with both saved, the app answers", d.get("name") == "Super Metroid", d.get("name"))
check("and the user's account isn't asked", not asked_own, asked_own)
main._IGDB_OPENER.open = rejecting_open
d = run(P._igdb_delta(7))
check("the app rejected: the user's account answers",
      d.get("name") == "From IGDB itself" and asked_own == [7], d)
def empty_open(req, timeout=None):
    sent.append(req)
    return Reply(b"{}")
main._IGDB_OPENER.open = empty_open
asked_own.clear()
d = run(P._igdb_delta(8))
check("the app knows no such game: the user's account answers",
      d.get("name") == "From IGDB itself" and asked_own == [8], d)
main._IGDB_OPENER.open = fake_open
put_key(None)
sent.clear()
d = run(P._igdb_delta(9))
check("no app key: the user's account answers", d.get("name") == "From IGDB itself", d)
check("and Hasheous isn't asked", not sent, [r.full_url for r in sent])
main.Plugin._igdb_ready = no_creds
sent.clear()
check("no credentials and no key: no data", run(P._igdb_delta(6)) == {})
check("and no request", not sent, [r.full_url for r in sent])
put_key(KEY)

print("== company names cost one extra round trip, not one each ==")
inflight, peak = [0], [0]
def slow_open(req, timeout=None):
    if "/Company?" in req.full_url:
        inflight[0] += 1
        peak[0] = max(peak[0], inflight[0])
        time.sleep(0.2)
        inflight[0] -= 1
    return fake_open(req, timeout)
main._IGDB_OPENER.open = slow_open
sent.clear()
game = run(P._hasheous_igdb_game(1103, KEY))
check("both credited companies looked up at the same time", peak[0] == 2, peak[0])
check("developers still first, names unchanged",
      [(_ic["company"]["name"], bool(_ic.get("developer"))) for _ic in game["involved_companies"]]
      == [("Nintendo R&D1", True), ("Nintendo", False)], game["involved_companies"])
main._IGDB_OPENER.open = fake_open

print("== IGDB's own search through the app: per system, sanitised, bounded ==")
SEARCH = {  # (IGDB platform id, SearchString) -> the proxy's reply
    (130, "Kirby and the Forgotten Land"): [
        {"id": 9001, "name": "Kirby and the Forgotten Land: Expansion Pass", "game_type": 1,
         "first_release_date": "2022-03-25T00:00:00+00:00"},
        {"id": 145, "name": "Kirby and the Forgotten Land", "game_type": 0,
         "first_release_date": "2022-03-25T00:00:00+00:00"}],
    (130, "The Legend of Zelda: Link's Awakening"): [
        {"id": 115289, "name": "The Legend of Zelda: Link's Awakening", "game_type": {"id": 8},
         "first_release_date": 1569456000}],
    (99, "Zelda no Densetsu"): [{"id": 5555, "name": "Zelda no Densetsu", "category": 0}],
}
SEARCH_PATH = re.compile(r"^/api/v1/MetadataProxy/IGDB/Search/Platform/(\d+)/Game$")
def search_open(req, timeout=None):
    sent.append(req)
    parts = urllib.parse.urlsplit(req.full_url)
    m = SEARCH_PATH.match(parts.path)
    if not m:
        raise AssertionError(f"unexpected request {req.full_url}")
    q = dict(urllib.parse.parse_qsl(parts.query))
    hit = SEARCH.get((int(m.group(1)), q.get("SearchString", "")))
    if hit is None:   # how Hasheous says "no games found"
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)
    return Reply(json.dumps(hit).encode())
def searched():
    return [(urllib.parse.urlsplit(r.full_url).path,
             dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.full_url).query)).get("SearchString"))
            for r in sent]
main._IGDB_OPENER.open = search_open
sent.clear()
r = run(P._hasheous_igdb_resolve("Kirby and the Forgotten Land", "Nintendo Switch"))
check("a Switch game Hasheous' ROM index lacks is found on IGDB",
      r.get("ok") is True and r.get("provider") == "igdb" and r.get("exact") is True, r)
check("...the game itself, not the expansion pass listed first", r.get("id") == 145, r.get("id"))
check("...with its year and system", (r.get("year"), r.get("platform")) == ("2022", "Nintendo Switch"), r)
check("...in one search of IGDB's Switch platform (130)",
      searched() == [("/api/v1/MetadataProxy/IGDB/Search/Platform/130/Game", "Kirby and the Forgotten Land")],
      searched())
for q in sent:
    parts = urllib.parse.urlsplit(q.full_url)
    check("search goes to https://hasheous.org with the key in its header only",
          (parts.scheme, parts.hostname) == ("https", "hasheous.org")
          and q.get_header("X-client-api-key") == KEY and KEY not in q.full_url)
SEARCH[(130, "Kirby Forgotten Land")] = SEARCH[(130, "Kirby and the Forgotten Land")]
sent.clear()
r = run(P._hasheous_igdb_resolve("Kirby Forgotten Land", "Nintendo Switch"))
check("no exact title: the game still beats the expansion pass IGDB listed first",
      r.get("ok") is True and r.get("id") == 145 and r.get("exact") is False, r)
sent.clear()
r = run(P._hasheous_igdb_resolve("The Legend of Zelda: Link's Awakening [0100D2D013B70000] (v1.0.2)",
                                 "Nintendo Switch"))
check("bracketed tags are dropped from the search, and a remake counts as a game",
      r.get("ok") is True and r.get("id") == 115289 and r.get("year") == "2019"
      and searched()[0][1] == "The Legend of Zelda: Link's Awakening", (r, searched()))
sent.clear()
r = run(P._hasheous_igdb_resolve("Zelda no Densetsu", "Nintendo Entertainment System"))
check("NES: nothing on IGDB's NES (a 404), found on its Famicom",
      r.get("ok") is True and r.get("id") == 5555
      and [p.rsplit("/", 2)[-2] for p, _q in searched()] == ["18", "99"], (r, searched()))
sent.clear()
run(P._hasheous_igdb_resolve('Evil "game"; fields *; where id = 1', "Nintendo Switch"))
q = searched()[0][1] if sent else ""
check("quotes, backslashes and semicolons never reach Hasheous' IGDB query",
      q and not any(c in q for c in '";\\'), q)
sent.clear()
run(P._hasheous_igdb_resolve("Some Game", "Game Boy|Game Boy Color|Game Boy Advance|Nintendo DS"))
check(f"at most {main.HASHEOUS_IGDB_MAX_SEARCHES} searches per game",
      len(sent) == main.HASHEOUS_IGDB_MAX_SEARCHES, len(sent))
sent.clear()
r = run(P._hasheous_igdb_resolve("Kirby and the Forgotten Land", ""))
check("no system: no search, no request", r.get("ok") is False and not sent, (r, searched()))
put_key(None)
r = run(P._hasheous_igdb_resolve("Kirby and the Forgotten Land", "Nintendo Switch"))
check("no app key: no search, no request", r.get("ok") is False and not sent, (r, searched()))
put_key(KEY)
print("== an edition or an add-on leads to its game ==")
SMASH = {"id": 90101, "name": "Super Smash Bros. Ultimate", "game_type": 0, "version_parent": 0,
         "first_release_date": "2018-12-07T00:00:00+00:00"}
SMASH_SE = {"id": 136326, "name": "Super Smash Bros. Ultimate: Special Edition", "game_type": 0,
            "version_parent": 90101, "first_release_date": "2018-12-07T00:00:00+00:00"}
GAMES_BY_ID = {90101: SMASH}
def edition_open(req, timeout=None):
    parts = urllib.parse.urlsplit(req.full_url)
    if parts.path == "/api/v1/MetadataProxy/IGDB/Game":
        sent.append(req)
        game = GAMES_BY_ID.get(int(dict(urllib.parse.parse_qsl(parts.query)).get("Id", 0)))
        if game is None:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)
        return Reply(json.dumps(game).encode())
    return search_open(req, timeout)
main._IGDB_OPENER.open = edition_open
SEARCH[(130, "Super Smash Bros. Ultimate")] = [SMASH_SE]
sent.clear()
r = run(P._hasheous_igdb_resolve("Super Smash Bros. Ultimate", "Nintendo Switch"))
check("only the Special Edition came back: the game it is an edition of is used",
      (r.get("id"), r.get("name"), r.get("year"), r.get("exact"))
      == (90101, "Super Smash Bros. Ultimate", "2018", True), r)
check("...fetched by its id in one extra request, with the key, from hasheous.org",
      len(sent) == 2 and urllib.parse.urlsplit(sent[1].full_url).path == "/api/v1/MetadataProxy/IGDB/Game"
      and dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(sent[1].full_url).query)) == {"Id": "90101"}
      and sent[1].get_header("X-client-api-key") == KEY, [x.full_url for x in sent])
SEARCH[(130, "Smash Bros Ultimate")] = [SMASH_SE, SMASH]
sent.clear()
r = run(P._hasheous_igdb_resolve("Smash Bros Ultimate", "Nintendo Switch"))
check("both came back, neither title exact: the game, not its edition, and no extra request",
      r.get("id") == 90101 and len(sent) == 1, (r, [x.full_url for x in sent]))
# What the search answered from December 2026: not the game, only a DLC bundle
# that names no game, and mods that do.
SMASH_DLC = {"id": 133834, "name": "Super Smash Bros. Ultimate: Fighters Pass Vol. 2", "game_type": 3,
             "version_parent": 0, "parent_game": 0, "first_release_date": "2020-01-28T00:00:00+00:00"}
SMASH_MOD = {"id": 385636, "name": "Super Smash Bros. Ultimate: Chaos Moveset", "game_type": 5,
             "version_parent": 0, "parent_game": 90101, "first_release_date": "2025-12-24T00:00:00+00:00"}
for order, hits in (("first", [SMASH_DLC, SMASH_MOD]), ("last", [SMASH_MOD, SMASH_DLC])):
    SEARCH[(130, "Super Smash Bros. Ultimate")] = hits
    sent.clear()
    r = run(P._hasheous_igdb_resolve("Super Smash Bros. Ultimate", "Nintendo Switch"))
    check(f"only add-ons came back, the one naming no game {order}: the game the other adds to",
          (r.get("id"), r.get("name"), r.get("year"), r.get("exact"), len(sent))
          == (90101, "Super Smash Bros. Ultimate", "2018", True, 2), (r, [x.full_url for x in sent]))
SEARCH[(130, "Super Smash Bros. Ultimate")] = [SMASH_DLC]
r = run(P._hasheous_igdb_resolve("Super Smash Bros. Ultimate", "Nintendo Switch"))
check("only an add-on naming no game came back: it stands rather than nothing", r.get("id") == 133834, r)
check("a match saved before this is worked out again, unless the user chose it",
      main._match_is_stale({"provider": "igdb", "provider_id": 133834, "source": "auto", "gen": 3})
      and not main._match_is_stale({"provider": "igdb", "provider_id": 133834, "source": "manual", "gen": 3}))
SEARCH[(130, "Super Smash Bros. Ultimate")] = [SMASH_SE]
GAMES_BY_ID.clear()
sent.clear()
r = run(P._hasheous_igdb_resolve("Super Smash Bros. Ultimate", "Nintendo Switch"))
check("the game can't be fetched: the edition stands rather than nothing", r.get("id") == 136326, r)
GAMES_BY_ID[145] = {"id": 145, "name": "Kirby and the Forgotten Land", "version_parent": 0,
                    "parent_game": 0, "first_release_date": "2022-03-25T00:00:00+00:00"}
SEARCH[(130, "Kirby Expansion Pass")] = [
    {"id": 200001, "name": "Kirby and the Forgotten Land: Expansion Pass", "game_type": 1, "parent_game": 145}]
r = run(P._hasheous_igdb_resolve("Kirby Expansion Pass", "Nintendo Switch"))
check("only an add-on came back: the game it adds to", r.get("id") == 145, r)
GAMES_BY_ID[26758] = {"id": 26758, "name": "Xenoblade Chronicles 2", "version_parent": 0, "parent_game": 0}
SEARCH[(130, "Torna The Golden Country")] = [
    {"id": 300001, "name": "Xenoblade Chronicles 2: Torna - The Golden Country", "game_type": 4,
     "parent_game": 26758}]
r = run(P._hasheous_igdb_resolve("Torna The Golden Country", "Nintendo Switch"))
check("a standalone expansion is a game of its own", r.get("id") == 300001, r)

def broken_open(req, timeout=None):
    sent.append(req)
    raise urllib.error.HTTPError(req.full_url, 503, "Unavailable", None, None)
main._IGDB_OPENER.open = broken_open
LOG.truncate(0); LOG.seek(0)
r = run(P._hasheous_igdb_resolve("Kirby and the Forgotten Land", "Nintendo Switch"))
check("a failing search gives no match, logged without the key",
      r.get("ok") is False and "503" in LOG.getvalue() and KEY not in LOG.getvalue(), LOG.getvalue())
main._IGDB_OPENER.open = fake_open

print(f"\n{ok} passed, {fail} failed")
if fail:
    print("FAIL - the Hasheous app key is mishandled, or its replies don't parse.")
    sys.exit(1)
print("PASS - the app key brings IGDB artwork, and goes only where it should.")
