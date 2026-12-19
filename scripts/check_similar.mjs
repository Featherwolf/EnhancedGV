// Similar games, the home suggestion and the section order, checked without Steam.
//
// The sources are plain functions over plain data, or over a stand-in for Steam's
// stores. This compiles them with the TypeScript the build already uses and checks what the
// user would notice if it broke: what counts as alike, which games may be
// suggested and why, that the pick holds for a day and then changes, where it goes
// in Steam's home row, that a saved section order survives new sections, and that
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
const load = (name) => import(compile(name));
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
  id, name, tags, minutes: 0, lastPlayed: 0, reviewPct: 90, suggestible: true, ...more,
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
  const out = core.similarGames(lib, ROGUE, { id: 1, name: "Hades II" });
  check("closest first, unrelated and untagged left out", out.map((m) => m.game.id), [2, 5]);
  check("a game is never similar to itself", out.some((m) => m.game.id === 1), false);
  check("strongest shared tags come first", out[0].shared.slice(0, 3), [1, 2, 3]);
  check("scores stay within 0..1", out.every((m) => m.score > 0 && m.score <= 1));
  check("no tags, no guesses", core.similarGames(lib, [], { id: 9, name: "x" }), []);
  const many = Array.from({ length: 40 }, (_, i) => game(100 + i, `G${i} x${i}`, ROGUE));
  check("the row is capped", core.similarGames(many, ROGUE, { id: 1, name: "z" }).length, 12);
}

console.log("Same game under another name");
check("editions match", core.sameGame("Grand Theft Auto V Legacy", "Grand Theft Auto V Enhanced"));
check("remasters match", core.sameGame("DARK SOULS™: REMASTERED", "Dark Souls"));
check("sequels don't", core.sameGame("Hades", "Hades II"), false);
check("non-Latin titles still compare", core.sameGame("黑神话:悟空", "原神"), false);
check("a title of only edition words matches nothing", core.sameGame("The Game", "The Complete Edition"), false);

console.log("Home suggestion");
{
  const played = game(10, "Hades II", ROGUE, { minutes: 5400, lastPlayed: 1 });
  const barely = game(11, "Cities", CITY, { minutes: 60, lastPlayed: 1 });
  const id = (extra, pn) => core.homePicks([played, barely, ...extra], pn).map((p) => p.game.id);
  const near = (n, more) => game(n, `Rogue ${n}`, [1, 2, 3, 4, 5, 60 + n], more);
  const [p] = core.homePicks([played, near(1)]);
  check("says which played game it resembles", [p.game.id, p.because.id], [1, 10]);
  check("only never-played games", id([near(1, { minutes: 1 }), near(2, { lastPlayed: 5 })]), []);
  check("only well-reviewed ones", id([near(1, { reviewPct: 60 }), near(2, { reviewPct: 0 })]), []);
  check("not hidden, VR-only or unsupported ones", id([near(1, { suggestible: false })]), []);
  check("barely played games don't count as a reason", id([game(1, "Town", CITY)]), []);
  check("another edition of a played game is not a suggestion",
    id([game(1, "Hades II Deluxe Edition", ROGUE)]), []);
  check("Steam's Play Next breaks a tie", id([near(1), near(2)], [2]), [2, 1]);

  const picks = core.homePicks([played, ...Array.from({ length: 40 }, (_, i) => near(i + 1))]);
  const day = 20_000;
  const on = (d, s = 0) => core.pickForDay(picks, d, s).game.id;
  check("the same all day", on(day), on(day));
  check("another one tomorrow", on(day) !== on(day + 1));
  check("Show another moves on", on(day, 1) !== on(day));
  check("30 days without a repeat", new Set(Array.from({ length: 30 }, (_, i) => on(day + i))).size, 30);
  check("nothing to pick from", core.pickForDay([], day, 0), null);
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
  const storage = new Map();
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
      collectionStore: { GetCollection: () => ({ allApps: [] }) },
      localStorage: { getItem: (k) => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v) },
    };
  };
  const pick = await load("homePick");
  const ON = { homePick: true, familyGames: false };
  const names = () => pick.currentPick() && [pick.currentPick().game.name.split(" ")[0], pick.currentPick().because.name];

  signIn("111");
  pick.applyHomePickSettings({ homePick: false });
  check("off means no pick", pick.currentPick(), null);
  pick.applyHomePickSettings(ON);
  check("the first user's pick comes from their games", names(), ["Rogue", "Hades II"]);
  const first = pick.currentPick().game.id;

  signIn("222");
  check("nothing of theirs once someone else signs in", [pick.currentPick(), pick.homePickOn()], [null, false]);
  pick.refreshPick();
  check("not even when home opens before the new settings load", pick.currentPick(), null);
  pick.applyHomePickSettings(ON);
  check("the second user's pick comes from theirs", names(), ["Town", "Cities"]);
  pick.refreshPick(1);
  pick.refreshPick(1);
  pick.refreshPick(1);

  signIn("111");
  pick.applyHomePickSettings(ON);
  check("Show another moved only the second user's", pick.currentPick().game.id, first);
  check("each has their own saved pick", [...storage.keys()].sort(), ["enhancedgv.homePick.111", "enhancedgv.homePick.222"]);
  const seen = new Set();
  for (let i = 0; i < 6; i++) {
    pick.refreshPick(1);
    seen.add(pick.currentPick().game.id);
  }
  check("Steam Family games stay out unless asked for", seen.has(4), false);
  pick.applyHomePickSettings({ homePick: true, familyGames: true });
  for (let i = 0; i < 6; i++) {
    pick.refreshPick(1);
    seen.add(pick.currentPick().game.id);
  }
  check("and come in when they are", seen.has(4));

  signIn("");
  pick.applyHomePickSettings(ON);
  check("nobody signed in, nothing suggested or saved", [pick.currentPick(), storage.size], [null, 2]);
}

console.log(`\n${ok} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
