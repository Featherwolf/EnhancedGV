#!/usr/bin/env python3
"""On a shared device, each Steam user's choices are their own.

Section layout and the suggestion switches belong to a person; language, the
update channel and the IGDB credentials belong to the device. Both live in one
settings.json, so this checks, through the real get_settings/set_settings:

  * one user's layout or switches never show up for another, or get overwritten;
  * settings saved before 0.22.0 (no users) are what everyone starts from;
  * device settings still reach everyone, whoever saved them;
  * the stored IGDB secret survives every one of these saves, and is never
    returned; removing it leaves each user's choices alone;
  * what each user was suggested on the home screen is kept in a file, per user,
    and a broken or hostile value in it is dropped;
  * a bad or missing account is treated as "nobody", never as a file key, and the
    frontend can't write another user's entry.
"""
import asyncio, importlib.util, json, logging, os, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="egv-users-")
stub = types.ModuleType("decky")
for name in ("DECKY_PLUGIN_SETTINGS_DIR", "DECKY_PLUGIN_RUNTIME_DIR", "DECKY_PLUGIN_LOG_DIR", "DECKY_PLUGIN_DIR"):
    setattr(stub, name, TMP)
stub.logger = logging.getLogger("decky-users-gate")
stub.logger.addHandler(logging.NullHandler())
async def _emit(event, *args):
    return None
stub.emit = _emit
sys.modules["decky"] = stub
spec = importlib.util.spec_from_file_location("egv_main", os.path.join(ROOT, "main.py"))
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)
P = main.Plugin()

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  OK   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {extra}")

get = lambda user="": asyncio.run(P.get_settings(user))
put = lambda s, user="": asyncio.run(P.set_settings(s, user))
def on_disk():
    with open(main.SETTINGS_FILE, encoding="utf-8") as fh:
        return json.load(fh)
def save(user, **changes):
    """What the panel does: send back everything it was given, with the change."""
    put({**get(user), **changes}, user)

ANA, BEN = "76561198000000001", "76561198000000002"
SECRET = "s3cret-value"

# A settings.json from before there were users.
put({"sections": {"news": False}, "expanded": {"reviews": True}, "language": "auto",
     "beta": True, "igdbClientId": "client", "igdbClientSecret": SECRET})
check("settings from before 0.22.0 are everyone's starting point",
      all(get(u)["sections"]["news"] is False and get(u)["expanded"]["reviews"] is True
          for u in (ANA, BEN, "")))
check("the home suggestion starts on for everyone", all(get(u)["homePick"] for u in (ANA, BEN, "")))
check("Steam Family games start out", not any(get(u)["familyGames"] for u in (ANA, BEN)))
check("and so do games from the store", not any(get(u)["storeGames"] for u in (ANA, BEN, "")))

save(ANA, homePick=False, familyGames=True, sectionOrder=["news", "media"],
     sections={**get(ANA)["sections"], "news": True, "deck": False})
ana = get(ANA)
check("a user's choices stick, turning the suggestion off included", not ana["homePick"] and ana["familyGames"]
      and ana["sectionOrder"] == ["news", "media"] and ana["sections"]["deck"] is False)
ben = get(BEN)
check("another user doesn't get them", ben["homePick"] and not ben["familyGames"]
      and ben["sectionOrder"] == [] and ben["sections"]["deck"] is True and ben["sections"]["news"] is False)

save(BEN, sectionOrder=["similar"], sections={**ben["sections"], "media": False})
check("saving as one user leaves the other's alone", get(ANA) == ana)
check("both are kept apart", get(BEN)["sectionOrder"] == ["similar"] and get(BEN)["sections"]["media"] is False)
check("a new user still starts from the device's layout", get("76561198000000003")["sections"]["news"] is False)

save(BEN, storeGames=True)
check("games from the store are each user's own choice", get(BEN)["storeGames"] and not get(ANA)["storeGames"])
save(BEN, minMatch=70, minReviews=0)
check("and so are the limits", [(get(u)["minMatch"], get(u)["minReviews"]) for u in (ANA, BEN)] == [(50, 75), (70, 0)])
save(BEN, beta=False, uiLanguage="pt-BR")
check("device settings reach everyone", get(ANA)["beta"] is False and get(ANA)["uiLanguage"] == "pt-BR")

check("the IGDB secret survived every save", on_disk().get("igdbClientSecret") == SECRET)
check("and is never returned, for any user",
      not any(SECRET in json.dumps(get(u)) for u in (ANA, BEN, "")))
check("nor is the list of users", not any("users" in get(u) for u in (ANA, BEN, "")))

before = on_disk()["users"]
put({k: v for k, v in get(ANA).items() if k not in main.USER_SETTINGS}, ANA)
check("a save from before the settings loaded doesn't turn it back on",
      get(ANA)["homePick"] is False and on_disk()["users"][ANA] == before[ANA])
put({**get(BEN), "users": {ANA: {"homePick": True}}}, BEN)
check("one user can't write another's entry", on_disk()["users"][ANA] == before[ANA])
for bad in ("../x", "0", "abc", "-1", "9" * 21, "١٢٣", None, {}):
    put({**get(), "homePick": False}, bad)
check("a bad account name never becomes an entry", set(on_disk()["users"]) == {ANA, BEN},
      sorted(on_disk()["users"]))
asyncio.run(P.clear_igdb_credentials())
check("removing the credentials keeps each user's choices",
      "igdbClientSecret" not in on_disk() and not get(ANA)["homePick"] and get(BEN)["sectionOrder"] == ["similar"])

picks = lambda user: asyncio.run(P.get_home_pick(user))
pick = lambda user, state: asyncio.run(P.set_home_pick(user, state))
EMPTY = {"shown": [], "hidden": []}
check("nothing suggested yet", picks(ANA) == EMPTY)
state = {"id": 5, "at": 1766160000000, "start": 1766150000000, "since": 1600000000, "from": 8, "turn": 3, "shown": [3, 4, 5], "hidden": [9]}
check("what was suggested is kept as saved", pick(ANA, state)["ok"] and picks(ANA) == state, picks(ANA))
pick(BEN, {"id": 7, "shown": [7]})
check("per user", picks(ANA) == state and picks(BEN) == {"id": 7, "shown": [7], "hidden": []}, picks(BEN))
check("in a file that outlives a restart", json.load(open(main.HOME_PICKS_FILE, encoding="utf-8"))[ANA] == state)
for bad in ("../x", "0", "", None, {}):
    check(f"nothing is saved or returned for {bad!r}", pick(bad, state)["ok"] is False and picks(bad) == EMPTY)
pick(BEN, {"id": "7", "at": True, "shown": [1, "2", None, -3, 2.5, 4], "hidden": "all", "extra": {"a": 1}})
check("only whole numbers get in", picks(BEN) == {"shown": [1, 4], "hidden": []}, picks(BEN))
with open(main.HOME_PICKS_FILE, "w", encoding="utf-8") as fh:
    fh.write("not json")
check("a broken file starts afresh", picks(ANA) == EMPTY and pick(ANA, state)["ok"] and picks(ANA) == state)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
