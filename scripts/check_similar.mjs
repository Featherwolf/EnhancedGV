// Similar games, the home suggestion and the section order, checked without Steam.
//
// The sources are plain functions over plain data, or over a stand-in for Steam's
// stores. This compiles them with the TypeScript the build already uses and checks what the
// user would notice if it broke: what counts as alike, which games may be
// suggested and why, whose turn it is, when the suggestion changes, where it goes in
// Steam's home row, that a saved section order survives new sections, and that
// on a shared device one Steam user never sees or moves another's suggestion.
//
// Run after `npm install`: node scripts/check_similar.mjs
import { readFileSync } from "node:fs";
import ts from "typescript";

// Compiled modules by name; a relative import becomes the compiled module itself.
const compiled = new Map();
const compile = (name) => {
  if (!compiled.has(name)) {
    const src = readFileSync(new URL(`../src/${name}.ts`, import.meta.url), "utf8");
    const js = ts.transpileModule(src, {
      compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
    }).outputText.replace(/from "\.\/(\w+)"/g, (_, dep) => `from "${compile(dep)}"`);
    compiled.set(name, "data:text/javascript;base64," + Buffer.from(js).toString("base64"));
  }
  return compiled.get(name);
};
// A fresh copy each time, as when Steam starts and Decky loads the plugin again.
let copies = 0;
const load = (name) => import(`${compile(name)}#${++copies}`);
// The backend's side of the home suggestion: a file per device, entries per user.
const files = new Map();
let backendUp = true;
globalThis.__api = {
  getHomePick: async (user) => {
    if (!backendUp) throw new Error("no backend");
    return JSON.parse(files.get(user) ?? "{}");
  },
  setHomePick: async (user, state) => (files.set(user, JSON.stringify(state)), { ok: true }),
  getStoreSimilar: async (appid) => shop(appid),
};
// What the store answers for a game, and which games it was asked about.
let shop = () => ({ ok: false });
compiled.set("api", "data:text/javascript," + encodeURIComponent(
  "export const getHomePick = (u) => __api.getHomePick(u); export const setHomePick = (u, s) => __api.setHomePick(u, s); export const getStoreSimilar = (a) => __api.getStoreSimilar(a);"));
const realTimeout = globalThis.setTimeout;
const settle = () => new Promise((done) => setTimeout(done, 0));
const core = await load("similarCore");
const sec = await load("sections");

let ok = 0;
let fail = 0;
const check = (name, got, want = true) => {
  const pass = JSON.stringify(got) === JSON.stringify(want);
  pass ? ok++ : fail++;
  console.log(`  ${pass ? "OK  " : "FAIL"} ${name}${pass ? "" : `\n         got  ${JSON.stringify(got)}\n         want ${JSON.stringify(want)}`}`);
};

const game = (id, name, tags, more = {}) => ({
  id, name, tags, minutes: 0, lastPlayed: 0, added: 0, reviewPct: 90, installed: false, deckVerified: false, suggestible: true, ...more,
});
const ROGUE = [1, 2, 3, 4, 5, 6];
const CITY = [20, 21, 22, 23, 24, 25];

console.log("Similar games");
{
  const lib = [
    game(1, "Hades II", ROGUE),
    game(2, "Hades", [1, 2, 3, 4, 5, 7]),
    game(3, "Weakly alike", [30, 31, 32, 33, 1, 2]),
    game(4, "Cities", CITY),
    game(5, "Alike, but less so", [6, 40, 41, 1, 2, 42]),
    game(6, "No tags", []),
  ];
  const out = core.similarGames(lib, ROGUE, { id: 1, name: "Hades II" }, { match: 0.35, reviews: 0 });
  check("closest first, unrelated and untagged left out", out.map((m) => m.game.id), [2, 5]);
  check("a game is never similar to itself", out.some((m) => m.game.id === 1), false);
  check("strongest shared tags come first", out[0].shared.slice(0, 3), [1, 2, 3]);
  check("scores stay within 0..1", out.every((m) => m.score > 0 && m.score <= 1));
  check("no tags, no guesses", core.similarGames(lib, [], { id: 9, name: "x" }), []);
  const many = Array.from({ length: 40 }, (_, i) => game(100 + i, `G${i} x${i}`, ROGUE));
  check("the row is capped", core.similarGames(many, ROGUE, { id: 1, name: "z" }).length, 12);
}

console.log("Games not owned");
{
  const sold = (id, tags, reviewPct = 90, reviews = 5000) =>
    ({ id, name: `Sold ${id}`, tags, reviewPct, reviews, cover: "c", header: "h", hero: "b" });
  const CLOSE = [1, 2, 3, 4, 5, 7];
  const items = [sold(1, [1, 2, 3, 30, 4, 31]), sold(2, CLOSE), sold(3, CITY), sold(4, ROGUE, 60)];
  const x = { id: 9, name: "x" };
  const ids = (list, limits) => core.similarInStore(list, ROGUE, x, limits).map((m) => m.game.id);
  const out = core.similarInStore(items, ROGUE, x);
  check("compared like the library's, with their own pictures", [out.map((m) => m.game.id), out[0].store],
    [[2, 1], { cover: "c", header: "h", hero: "b" }]);
  check("equally close: the better reviewed first", ids([sold(1, CLOSE, 80), sold(2, CLOSE, 97)]), [2, 1]);
  check("a little less close but far better reviewed goes first",
    ids([sold(1, ROGUE, 76), sold(2, CLOSE, 97)]), [2, 1]);
  check("but a great score doesn't make up for little in common",
    ids([sold(1, [1, 2, 3, 30, 4, 31], 99), sold(2, ROGUE, 80)]), [2, 1]);
  check("a perfect score from a handful of players isn't the best one",
    ids([sold(1, CLOSE, 100, 12), sold(2, CLOSE, 96, 20000)]), [2, 1]);
  check("the user's own limits: reviews", [ids(items, { match: 0.5, reviews: 0 }).includes(4), ids(items, { match: 0.5, reviews: 95 })], [true, []]);
  check("and match", ids(items, { match: 0.8, reviews: 75 }), [2]);
  const seed = game(10, "Hades II", ROGUE, { minutes: 600, lastPlayed: 1_999_900_000 });
  const best = core.storePick(items, seed, 2_000_000_000);
  check("suggested: the closest well-reviewed one, and what it is like",
    [best.game.id, best.because.id, best.playing, !!best.store], [2, 10, true, true]);
  check("nothing close enough, nothing suggested", core.storePick([sold(3, CITY)], seed, 2_000_000_000), null);
}

console.log("Same game under another name");
check("editions match", core.sameGame("Grand Theft Auto V Legacy", "Grand Theft Auto V Enhanced"));
check("remasters match", core.sameGame("DARK SOULS™: REMASTERED", "Dark Souls"));
check("sequels don't", core.sameGame("Hades", "Hades II"), false);
check("non-Latin titles still compare", core.sameGame("黑神话:悟空", "原神"), false);
check("a title of only edition words matches nothing", core.sameGame("The Game", "The Complete Edition"), false);

console.log("Home suggestion: which games");
const DAY = 86_400;
const NOW = 2_000_000_000;
const ago = (days) => NOW - days * DAY;
{
  const played = game(10, "Hades II", ROGUE, { minutes: 5400, lastPlayed: ago(200) });
  const barely = game(11, "Cities", CITY, { minutes: 10, lastPlayed: ago(2) });
  const id = (extra, pn) => core.homePicks([played, barely, ...extra], NOW, pn).map((p) => p.game.id);
  const near = (n, more) => game(n, `Rogue ${n}`, [1, 2, 3, 4, 5, 60 + n], more);
  const [p] = core.homePicks([played, near(1)], NOW);
  check("says which played game it resembles", [p.game.id, p.because.id], [1, 10]);
  check("only never-played games", id([near(1, { minutes: 1 }), near(2, { lastPlayed: 5 })]), []);
  check("only well-reviewed ones", id([near(1, { reviewPct: 60 }), near(2, { reviewPct: 0 })]), []);
  check("not VR-only, unsupported or turned down ones", id([near(1, { suggestible: false })]), []);
  check("a game tried for minutes is not a reason", id([game(1, "Town", CITY)]), []);
  check("another edition of a played game is not a suggestion",
    id([game(1, "Hades II Deluxe Edition", ROGUE)]), []);
  check("Steam's Play Next moves a game up", id([near(1), near(2)], [2]), [2, 1]);
  check("so does being installed", id([near(1), near(2, { installed: true })]), [2, 1]);
  check("and being Deck Verified", id([near(1), near(2, { deckVerified: true })]), [2, 1]);
}

console.log("Home suggestion: whose turn");
{
  const tags = (k) => Array.from({ length: 6 }, (_, i) => k * 100 + i);
  const seed = (k, hours, days) => game(k, `Seed ${k}`, tags(k), { minutes: hours * 60, lastPlayed: ago(days) });
  const like = (k, n) => game(k * 1000 + n, `Like ${k} no ${n}`, [...tags(k).slice(0, 5), 9000 + k * 10 + n]);
  // 1-4 played lately for a few hours; 5 and 6 long ago, for hundreds.
  const seeds = [seed(1, 2, 1), seed(2, 3, 5), seed(3, 2, 20), seed(4, 5, 40), seed(5, 400, 900), seed(6, 300, 800)];
  check("two of the latest for each of the most played", core.favourites(seeds, NOW).map((g) => g.id), [1, 2, 5, 3, 4, 6]);
  const lib = [...seeds, ...seeds.flatMap((s) => [like(s.id, 1), like(s.id, 2)])];
  const picks = core.homePicks(lib, NOW);
  check("favourites take turns", picks.map((p) => p.because.id), [1, 2, 5, 3, 4, 6, 1, 2, 5, 3, 4, 6]);
  check("every suggestion is made once", new Set(picks.map((p) => p.game.id)).size, 12);
  check("'playing' only for the last two weeks", picks.slice(0, 6).map((p) => p.playing), [true, true, false, false, false, false]);

  const both = game(7000, "Between", [...tags(5).slice(0, 5), ...tags(1).slice(0, 2)]);
  check("the reason is the game it resembles most, not the one whose turn it is",
    core.homePicks([seed(1, 2, 1), seed(5, 400, 900), both], NOW)[0].because.id, 5);

  const many = Array.from({ length: 30 }, (_, i) => seed(i + 1, 3 + (i % 7), 1 + i));
  const all = core.homePicks([...many, ...many.map((s) => like(s.id, 1))], NOW);
  check("other played games get a turn after the favourites", all.length, 30);
  const few = core.homePicks([...many, ...many.map((s) => like(s.id, 1))], NOW, [], () => true);
  check("but aren't gone through when the favourites are enough",
    [few.length < 30, few.map((p) => p.game.id)], [true, all.slice(0, few.length).map((p) => p.game.id)]);

  const one = [seed(1, 2, 400), like(1, 1)];
  check("a game finished long ago still counts", core.homePicks(one, NOW).length, 1);
  check("nothing played, nothing suggested", core.homePicks([like(1, 1)], NOW), []);
}

console.log("Limits the user sets");
{
  check("sensible without any", core.limitsOf({}), { match: 0.5, reviews: 75 });
  check("theirs when set, zero included", core.limitsOf({ minMatch: 70, minReviews: 0 }), { match: 0.7, reviews: 0 });
  check("nonsense is ignored", core.limitsOf({ minMatch: "x", minReviews: 900 }), { match: 0.5, reviews: 75 });
  const lib = [game(1, "Hades II", ROGUE, { minutes: 900, lastPlayed: ago(1) }), game(2, "Close", [1, 2, 3, 4, 5, 7], { reviewPct: 80 }),
    game(3, "Loose", [1, 2, 3, 30, 4, 31], { reviewPct: 95, added: ago(900) })];
  const home = (limits) => core.homePicks(lib, NOW, [], undefined, limits).map((p) => p.game.id).sort();
  check("the home screen keeps to them", [home({ match: 0.5, reviews: 75 }), home({ match: 0.8, reviews: 75 }), home({ match: 0.5, reviews: 90 })],
    [[2, 3], [2], [3]]);
  check("so do games that have been waiting", core.waitingGames(lib, NOW, { match: 0.5, reviews: 96 }), []);
  const row = (limits) => core.similarGames(lib, ROGUE, { id: 1, name: "Hades II" }, limits).map((m) => m.game.id);
  check("Similar games keeps to the match, and shows the user's own whatever their reviews",
    [row({ match: 0.5, reviews: 99 }), row({ match: 0.8, reviews: 99 })], [[2, 3], [2]]);
}

console.log("Home suggestion: games that have been waiting");
{
  const had = (n, days, more) => game(n, `Old ${n}`, [], { added: ago(days), ...more });
  const ids = (...games) => core.waitingGames(games, NOW).map((w) => w.game.id);
  check("in the library for 6 months, and no less", ids(had(1, 181), had(2, 179), had(3, 4000)), [1, 3]);
  check("never played, not even under another edition",
    ids(had(1, 400, { minutes: 1 }), had(2, 400, { lastPlayed: 5 }), had(3, 400, { name: "Hades Deluxe Edition" }),
      game(9, "Hades", [], { minutes: 90 })), []);
  check("well reviewed and not turned down in Steam",
    ids(had(1, 400, { reviewPct: 60 }), had(2, 400, { suggestible: false })), []);
  check("not when Steam doesn't say since when", ids(game(1, "No date", [])), []);
  check("says since when", core.waitingGames([had(1, 400)], NOW)[0].since, ago(400));
}

console.log("Home suggestion: when it changes");
{
  const p = (id) => ({ game: { id } });
  const picks = [p(1), p(2), p(3)];
  const next = (shown) => core.nextPick(picks, shown)?.game.id ?? null;
  check("nothing repeats until everything has been shown", [next([]), next([1]), next([1, 2]), next([2, 1])], [1, 2, 3, 3]);
  check("then the one shown longest ago", [next([2, 3, 1]), next([3, 1, 2])], [2, 3]);
  check("nothing to pick from", core.nextPick([], [1]), null);
  const HOUR = 3_600_000;
  const due = (hours, start = 5) => core.pickDue({ at: 100 * HOUR, start: 5 }, (100 + hours) * HOUR, start);
  check("not within 6 hours, then due", [due(0), due(5.9), due(6)], [false, false, true]);
  check("due as soon as Steam has started again", due(0.1, 6));
  check("due if the clock went back, or nothing was saved", [due(-1), core.pickDue({}, 100 * HOUR, 5)], [true, true]);
}

console.log("Steam's home row");
check("the pick goes first", core.rowWithPick([5, 6, 7], 9), [9, 5, 6, 7]);
check("no duplicate if it was in the row", core.rowWithPick([5, 9, 7], 9), [9, 5, 7]);
check("a running game stays first", core.rowWithPick([5, 0, 6, 7], 9), [5, 0, 9, 6, 7]);
check("the pick itself running stays put", core.rowWithPick([9, 0, 6], 9), [9, 0, 6]);
{
  const games = [5, 6];
  core.rowWithPick(games, 9);
  check("Steam's own list is not changed", games, [5, 6]);
}

console.log("Section order");
{
  const def = sec.SECTION_KEYS;
  check("default order when nothing is saved", [sec.sectionOrder(undefined), sec.sectionOrder([])], [def, def]);
  check("the saved order is kept", sec.sectionOrder([...def].reverse()), [...def].reverse());
  check("unknown and repeated names are dropped",
    sec.sectionOrder(["news", "nope", "news", 3, ...def.filter((k) => k !== "news")]),
    ["news", ...def.filter((k) => k !== "news")]);
  check("a section added later follows its default neighbour",
    sec.sectionOrder(["news", "media", "about", "features", "deck", "reviews"]),
    ["news", "similar", "media", "about", "features", "deck", "reviews"]);
  check("a broken value falls back to the default", sec.sectionOrder("media"), def);
  check("move up", sec.moveSection(def, "about", -1).slice(0, 2), ["about", "media"]);
  check("move down", sec.moveSection(def, "media", 1).slice(0, 2), ["about", "media"]);
  check("the ends stay put", [sec.moveSection(def, def[0], -1), sec.moveSection(def, def.at(-1), 1)], [def, def]);
}

console.log("One Steam user at a time");
{
  const overview = (g) => ({
    appid: g.id, display_name: g.name, app_type: 1, store_tag: g.tags,
    minutes_playtime_forever: g.minutes, rt_last_time_played: g.lastPlayed,
    review_percentage_with_bombs: g.reviewPct, steam_deck_compat_category: 3,
    BIsBorrowed: () => !!g.borrowed,
  });
  const rogue = (n, more) => game(n, `Rogue ${n}`, [1, 2, 3, 4, 5, 60 + n], more);
  const town = (n, more) => game(n, `Town ${n}`, [20, 21, 22, 23, 24, 60 + n], more);
  const users = {
    "111": [game(10, "Hades II", ROGUE, { minutes: 5400, lastPlayed: 1 }), rogue(1), rogue(2), rogue(3), rogue(4, { borrowed: true })],
    "222": [game(20, "Cities", CITY, { minutes: 900, lastPlayed: 1 }), town(5), town(6), rogue(1)],
  };
  const signIn = (id) => {
    globalThis.window = {
      App: { GetCurrentUser: () => (id ? { strSteamID: id } : null) },
      appStore: { allApps: (users[id] ?? []).map(overview) },
      performance: { timeOrigin: 1 },
      collectionStore: { GetCollection: () => ({ allApps: [] }) },
    };
  };
  const pick = await load("homePick");
  const ON = { homePick: true, familyGames: false };
  const names = () => pick.currentPick() && [pick.currentPick().game.name.split(" ")[0], pick.currentPick().because.name];

  signIn("111");
  pick.applyHomePickSettings({ homePick: false });
  check("off means no pick", pick.currentPick(), null);
  pick.applyHomePickSettings(ON);
  check("nothing is suggested before what was suggested is known", pick.currentPick(), null);
  await settle();
  check("the first user's pick comes from their games", names(), ["Rogue", "Hades II"]);
  const first = pick.currentPick().game.id;

  signIn("222");
  check("nothing of theirs once someone else signs in", [pick.currentPick(), pick.homePickOn()], [null, false]);
  pick.refreshPick();
  check("not even when home opens before the new settings load", pick.currentPick(), null);
  pick.applyHomePickSettings(ON);
  await settle();
  check("the second user's pick comes from theirs", names(), ["Town", "Cities"]);
  pick.refreshPick(true);
  pick.refreshPick(true);
  pick.refreshPick(true);

  signIn("111");
  pick.applyHomePickSettings(ON);
  await settle();
  check("Show another moved only the second user's", pick.currentPick().game.id, first);
  check("each has their own saved pick", [...files.keys()].sort(), ["111", "222"]);
  signIn("222");
  pick.applyHomePickSettings(ON);
  signIn("111");
  pick.applyHomePickSettings(ON);
  await settle();
  check("switching back before the other's was read mixes nothing up", pick.currentPick().game.id, first);
  const seen = new Set();
  for (let i = 0; i < 6; i++) {
    pick.refreshPick(true);
    seen.add(pick.currentPick().game.id);
  }
  check("Steam Family games stay out unless asked for", seen.has(4), false);
  pick.applyHomePickSettings({ homePick: true, familyGames: true });
  for (let i = 0; i < 6; i++) {
    pick.refreshPick(true);
    seen.add(pick.currentPick().game.id);
  }
  check("and come in when they are", seen.has(4));

  signIn("");
  pick.applyHomePickSettings(ON);
  await settle();
  check("nobody signed in, nothing suggested or saved", [pick.currentPick(), files.size], [null, 2]);
}

console.log("One suggestion to the next");
{
  let pick = await load("homePick");
  const realNow = Date.now;
  let now = NOW * 1000;
  let timeOrigin = 111;
  Date.now = () => now;
  const overviews = new Map();
  const put = (g) => overviews.set(g.id, {
    appid: g.id, display_name: g.name, app_type: 1, store_tag: g.tags, minutes_playtime_forever: g.minutes,
    rt_last_time_played: g.lastPlayed, review_percentage_with_bombs: 90, steam_deck_compat_category: 2,
  });
  put(game(10, "Hades II", ROGUE, { minutes: 600, lastPlayed: ago(3) }));
  for (let i = 1; i <= 5; i++) put(game(i, `Rogue ${i}`, [1, 2, 3, 4, 5, 60 + i]));
  globalThis.window = {
    App: { GetCurrentUser: () => ({ strSteamID: "333" }) },
    appStore: { get allApps() { return [...overviews.values()]; }, GetAppOverviewByAppID: (id) => overviews.get(id) },
    playNextStore: { m_rgLocalIgnoredAppIDs: [5] },
    performance: { get timeOrigin() { return timeOrigin; } },
  };
  const id = () => pick.currentPick()?.game.id;
  const HOUR = 3_600_000;
  pick.applyHomePickSettings({ homePick: true });
  await settle();
  const first = id();
  pick.cyclePick(false);
  check("it stays put until it's time", id(), first);
  now += 7 * HOUR;
  pick.cyclePick(true);
  check("never changes while home is in use", id(), first);
  pick.cyclePick(false);
  const second = id();
  check("changes after 6 hours once it isn't", second !== first);
  timeOrigin = 222;
  pick.cyclePick(false);
  const third = id();
  check("changes when Steam starts", new Set([first, second, third]).size, 3);
  pick.cyclePick(false);
  check("but only once per start", id(), third);

  overviews.get(third).minutes_playtime_forever = 12;
  pick.cyclePick(false);
  const fourth = id();
  check("moves on once the suggestion has been played", new Set([first, second, third, fourth]).size, 4);
  overviews.get(fourth).rt_last_time_played = ago(0);
  pick.cyclePick(false);
  check("or only just started, before Steam has counted a minute", id() !== fourth);
  overviews.get(fourth).rt_last_time_played = 0;
  check("a game dismissed from Steam's Play Next never came up", [first, second, third, fourth].includes(5), false);

  const gone = id();
  pick.hidePick();
  const left = new Set();
  for (let i = 0; i < 8; i++) {
    left.add(id());
    pick.refreshPick(true);
  }
  check("'Don't suggest this game' sticks", [left.has(gone), pick.hiddenCount()], [false, 1]);
  pick.unhidePicks();
  for (let i = 0; i < 8; i++) {
    left.add(id());
    pick.refreshPick(true);
  }
  check("until it's brought back", [left.has(gone), pick.hiddenCount()], [true, 0]);

  // Steam starts again: the plugin loads afresh, with only the file to go by.
  const restart = async () => {
    await settle();
    timeOrigin++;
    pick = await load("homePick");
    pick.applyHomePickSettings({ homePick: true });
    await settle();
    return id();
  };
  files.clear();
  for (let i = 30; i <= 45; i++) put(game(i, `Rogue ${i}`, [1, 2, 3, 4, 5, 60 + i]));
  const starts = [await restart(), await restart()];
  pick.refreshPick(true);
  starts.push(id(), await restart());
  check("a new one each time Steam starts, 'Show another' included", new Set(starts).size, 4);
  pick.hidePick();
  const hidden = starts[3];
  const later = [id()];
  for (let i = 0; i < 6; i++) later.push(await restart());
  check("'Don't suggest this game' outlives a restart", [later.includes(hidden), pick.hiddenCount()], [false, 1]);
  const same = id();
  pick = await load("homePick");
  pick.applyHomePickSettings({ homePick: true });
  await settle();
  check("a plugin update alone doesn't change it", id(), same);
  backendUp = false;
  const saved = files.get("333");
  check("no answer from the backend: nothing is suggested", (await restart()) ?? null, null);
  backendUp = true;
  now += 31_000;
  pick.cyclePick(true);
  await settle();
  check("...and once it answers, what was saved still counts",
    [typeof id(), id() === same, JSON.parse(files.get("333")).hidden], ["number", false, JSON.parse(saved).hidden]);

  // A save that never gets an answer must not hold up the ones after it.
  const realSave = globalThis.__api.setHomePick;
  globalThis.setTimeout = (fn, ms, ...a) => realTimeout(fn, ms >= 10_000 ? 5 : ms, ...a);
  globalThis.__api.setHomePick = () => new Promise(() => {});
  pick.refreshPick(true);
  await settle();
  globalThis.__api.setHomePick = realSave;
  pick.refreshPick(true);
  await new Promise((done) => realTimeout(done, 40));
  globalThis.setTimeout = realTimeout;
  check("a save the backend never answers doesn't block the next", JSON.parse(files.get("333")).id, id());

  // Someone with no games of their own: the library isn't gone through every tick.
  const kept = [...overviews];
  const borrowed = { ...overviews.get(10), appid: 77, BIsBorrowed: () => (asked++, true) };
  let asked = 0;
  overviews.clear();
  overviews.set(77, borrowed);
  await restart();
  asked = 0;
  for (let i = 0; i < 30; i++) {
    now += 2000;
    pick.cyclePick(false);
  }
  check("with nothing to suggest, the library is left alone between tries", [pick.currentPick(), asked], [null, 0]);
  overviews.clear();
  kept.forEach(([k, v]) => overviews.set(k, v));
  now += 6 * 60_000;
  pick.cyclePick(false);
  check("...and looked at again later", typeof id(), "number");

  pick.unhidePicks();
  for (let i = 100; i < 350; i++) put(game(i, `Rogue ${i}`, [1, 2, 3, 4, 5, 60 + i]));
  const all = new Set();
  for (let i = 0; i < 250; i++) {
    pick.refreshPick(true);
    all.add(id());
  }
  check("a big library: 250 suggestions without a repeat", all.size, 250);

  files.clear();
  check("with nothing saved it starts afresh", typeof (await restart()), "number");

  // Both kinds: 12 like the one played, and 12 unlike anything that have been waiting.
  overviews.clear();
  put(game(10, "Hades II", ROGUE, { minutes: 600, lastPlayed: ago(3) }));
  for (let i = 1; i <= 12; i++) {
    put(game(100 + i, `Rogue ${i}`, [1, 2, 3, 4, 5, 60 + i]));
    put(game(200 + i, `Town ${i}`, CITY));
    overviews.get(200 + i).rt_purchased_time = ago(300 + i);
  }
  files.clear();
  const order = [await restart()];
  for (let i = 0; i < 23; i++) order.push(await restart());
  const waited = order.map((n) => n > 200);
  check("every third one has been waiting", waited.slice(0, 18).map((w, i) => w === (i % 3 === 2)).every(Boolean));
  check("nothing repeats until both kinds have run out", new Set(order).size, 24);
  check("picked at random, not in the library's order",
    order.filter((n) => n > 200).join() !== [...order.filter((n) => n > 200)].sort().join());
  files.clear();
  await restart();
  await restart();
  const old = await restart();
  const since = pick.currentPick().since;
  pick = await load("homePick");
  pick.applyHomePickSettings({ homePick: true });
  await settle();
  check("it stays, with its reason, when only the plugin reloads",
    [id(), pick.currentPick().because, pick.currentPick().since], [old, null, since]);
  // And with games from the store as well.
  const sold = (i) => ({ id: 900 + i, name: `Sold ${i}`, tags: [1, 2, 3, 4, 5, 80 + i], reviewPct: 90, reviews: 900, cover: "", header: "", hero: "" });
  const askedFor = [];
  shop = (appid) => (askedFor.push(appid), { ok: true, items: [{ ...sold(0), id: 101 }, ...Array.from({ length: 9 }, (_, i) => sold(i + 1))] });
  const ALL = { homePick: true, storeGames: true };
  const start = async () => {
    await settle();
    timeOrigin++;
    pick = await load("homePick");
    pick.applyHomePickSettings(ALL);
    for (let i = 0; i < 6; i++) await settle();
    return pick.currentPick();
  };
  files.clear();
  const kinds = [];
  const ids = [];
  for (let i = 0; i < 9; i++) {
    const p = await start();
    kinds.push(p.because ? (p.store ? "store" : "own") : "waiting");
    ids.push(p.game.id);
  }
  check("each kind gets its turn", kinds, Array(3).fill(["own", "store", "waiting"]).flat());
  check("no repeats, and never one the user owns", [new Set(ids).size, ids.filter((_, i) => i % 3 === 1).every((n) => n > 900)], [9, true]);
  check("asked about a game they play", new Set(askedFor), new Set([10]));
  files.clear();
  await start();
  const bought = await start();
  pick = await load("homePick");
  pick.applyHomePickSettings(ALL);
  for (let i = 0; i < 6; i++) await settle();
  check("a store one stays too when the plugin reloads", [pick.currentPick().game.id, !!pick.currentPick().store], [bought.game.id, true]);
  put(game(bought.game.id, "Bought", ROGUE));
  pick.cyclePick(false);
  for (let i = 0; i < 6; i++) await settle();
  check("bought, it is a game of theirs", [pick.currentPick().game.id, !!pick.currentPick().store], [bought.game.id, false]);
  overviews.delete(bought.game.id);
  shop = () => new Promise((done) => realTimeout(() => done({ ok: true, items: [sold(9)] }), 30));
  files.clear();
  await start();
  const before = pick.currentPick().game.id;
  pick.refreshPick(true);
  check("the one before stays up while the store is asked", pick.currentPick().game.id, before);
  pick.applyHomePickSettings({ homePick: true });
  const other = pick.currentPick().game.id;
  await new Promise((done) => realTimeout(done, 60));
  check("an answer that comes after it was turned off is dropped", [pick.currentPick().game.id, !!pick.currentPick().store], [other, false]);
  shop = () => ({ ok: false });
  files.clear();
  await start();
  check("no answer from the store: one of their own instead", (await start()).store === undefined);
  files.clear();

  pick = await load("homePick");
  overviews.delete(10);
  files.clear();
  check("someone who has played nothing gets these", (await restart()) > 200);
  overviews.get(201).BIsBorrowed = () => true;
  for (let i = 2; i <= 12; i++) overviews.delete(200 + i);
  files.clear();
  check("but not for a game shared with them: that date is its owner's", (await restart()) ?? null, null);
  pick.applyHomePickSettings({ homePick: true, familyGames: true });
  await settle();
  check("even with Steam Family games on", id() ?? null, null);
  Date.now = realNow;
}

console.log(`\n${ok} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
