// The home screen's suggestion: one never-played game at a time, a new one each
// time Steam starts and every few hours. homeCard.tsx draws it; Quick Access turns
// it on or off, moves it along and turns games down.
//
// Most are like something the user plays. Every third is a random one from those that
// have been in the library for months without being played, which no likeness would
// ever bring up. With "Show games you don't own" on, another third come from the store.
//
// Everything here belongs to one Steam account (`owner`). On a shared device,
// nobody sees a pick made from someone else's library, or moves theirs along.
import { getHomePick, getStoreSimilar, setHomePick } from "./api";
import { resolveCountry, resolveLanguage } from "./lang";
import { libraryLoaded, owns, playNextIds, readLibrary, wasPlayed } from "./library";
import {
  DEFAULT_LIMITS, favourites, homePicks, limitsOf, nextPick, pickDue, storePick, waitingGames,
} from "./similarCore";
import type { LibGame, Pick, Suggestion, Waiting } from "./similarCore";
import { steamUser } from "./steamUser";
import { withTimeout } from "./timeout";
import type { HomePickState, PluginSettings } from "./types";

// Of every three suggestions, the last has been waiting, and the second is from the store.
const KINDS = 3;
const WAITING_TURN = 0;
const STORE_TURN = 2;
const STORE_SEEDS = 3; // played games to ask the store about, to take the best of it all
const STORE_MS = 15_000; // how long one answer may take: it can mean two requests
const RETRY_MS = 5 * 60_000; // with nothing to suggest, how often to look again...
const LOADING_MS = 3 * 60_000; // ...but just after Steam starts, its library may still
const SOON_MS = 10_000; // be filling up, so sooner
const REREAD_MS = 30_000; // without an answer from the backend, when to ask again
const ANSWER_MS = 10_000; // how long the backend gets: one call that never ends would hold up the rest

let owner = "";
let on = false;
let family = false;
let store = false; // games the user doesn't own, too
let limits = DEFAULT_LIMITS;
let current: Suggestion | null = null;
let triedAt = 0; // when a suggestion was last looked for
// What `owner` has been suggested so far. The backend keeps it in a file (Steam
// doesn't keep localStorage across a restart); null until that has been read, and
// nothing is suggested before then, or every start would begin with the same game.
let saved: HomePickState | null = null;
let askedAt = 0;
let writing: Promise<unknown> = Promise.resolve();
// The store takes a moment to answer. Until it does the suggestion stays as it is, and
// an answer to anything but the latest question is dropped.
let asking = 0;
let waitingForStore = false;
const listeners = new Set<() => void>();
// Later rather than now: a pick can be made while home is being drawn.
const tell = () => queueMicrotask(() => listeners.forEach((l) => l()));

// When this run of Steam's interface began: it changes when Steam starts (and when
// Decky restarts the interface), not on waking from sleep or a plugin update.
const clientStart = (): number => Math.round(window.performance?.timeOrigin ?? 0);

function read(): void {
  const user = owner;
  askedAt = Date.now();
  writing
    .then(() => withTimeout(getHomePick(user), "get_home_pick", ANSWER_MS))
    .then((s) => {
      if (user !== owner || saved) return;
      saved = s;
      refreshPick();
      tell();
    })
    .catch(() => {}); // cyclePick asks again
}

function save(s: HomePickState): void {
  const user = owner;
  saved = s;
  // One at a time, so the last one written is the latest.
  writing = writing
    .then(() => withTimeout(setHomePick(user, s), "set_home_pick", ANSWER_MS))
    .catch(() => {});
}

/** The suggestion is on for whoever is signed in right now. */
export const homePickOn = (): boolean => on && !!owner && owner === steamUser();
export const currentPick = (): Suggestion | null => (homePickOn() ? current : null);
/** How many games the user has asked not to be suggested. */
export const hiddenCount = (): number => (homePickOn() ? (saved?.hidden ?? []).length : 0);

export function onPickChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// One from the user's own games: like something they play, or one that has been waiting.
function ownPick(library: LibGame[], was: HomePickState, keep: boolean, turn: number): Suggestion | null {
  const now = Date.now() / 1000;
  const shown = was.shown ?? [];
  const turnedDown = new Set(was.hidden);
  const seen = new Set(shown);
  const waiting = waitingGames(library, now, limits).filter((w) => !turnedDown.has(w.game.id));
  const unseen = waiting.filter((w) => !seen.has(w.game.id));
  const anyUnseen = (): Waiting | null => unseen[Math.floor(Math.random() * unseen.length)] ?? null;
  const first =
    keep && was.since
      ? waiting.find((w) => w.game.id === was.id)
      : !keep && turn % KINDS === WAITING_TURN && anyUnseen();
  if (first) return first;
  // The favourites nearly always have the answer. Going on to every other game ever
  // played is most of the work in a big library, so only when they don't.
  const picks = homePicks(library, now, playNextIds(), (some) =>
    some.some(({ game: { id } }) => !turnedDown.has(id) && (keep ? id === was.id : !seen.has(id))),
    limits,
  ).filter((p) => !turnedDown.has(p.game.id));
  const kept = keep && picks.find((p) => p.game.id === was.id);
  if (kept) return kept;
  // Each kind stands in when the other has nothing new, before anything repeats.
  const like = nextPick(picks, shown);
  return like && !seen.has(like.game.id) ? like : anyUnseen() ?? like ?? nextPick(waiting, shown);
}

// One the user doesn't own, like a game they play; with `keep`, the same one again.
async function fromStore(library: LibGame[], was: HomePickState, keep: boolean, turn: number): Promise<Pick | null> {
  const now = Date.now() / 1000;
  const skip = new Set([...(was.hidden ?? []), ...(keep ? [] : was.shown ?? [])]);
  const follow = favourites(library, now);
  const at = Math.floor(turn / KINDS) % (follow.length || 1);
  const seeds = keep
    ? library.filter((g) => g.id === was.from)
    : [...follow.slice(at), ...follow.slice(0, at)].slice(0, STORE_SEEDS);
  const found = await Promise.all(
    seeds.map(async (seed) => {
      const answer = await withTimeout(
        getStoreSimilar(seed.id, resolveLanguage(), resolveCountry()), "get_store_similar", STORE_MS,
      ).catch(() => null);
      const items = (answer?.items ?? []).filter(
        (g) => !skip.has(g.id) && !owns(g.id, family) && (!keep || g.id === was.id),
      );
      return storePick(items, seed, now, limits);
    }),
  );
  return found.reduce((best, p) => (p && (!best || p.worth > best.worth) ? p : best), null);
}

// Put `next` up, and remember it unless it is the one that was there already.
function settle(next: Suggestion | null, keep: boolean, turn: number): void {
  if (next && saved && !(keep && next.game.id === saved.id)) {
    const { id } = next.game;
    save({
      id,
      at: Date.now(),
      start: clientStart(),
      since: next.because ? undefined : next.since,
      from: next.because && next.store ? next.because.id : undefined,
      turn,
      shown: [...(saved.shown ?? []).filter((x) => x !== id), id],
      hidden: saved.hidden ?? [],
    });
  }
  // Bought since, it is the same game for the same reason, but now it has a page.
  const what = (s: Suggestion | null) =>
    s && [s.game.id, s.because?.id, !!(s.because && s.store)].join();
  const changed = what(next) !== what(current);
  current = next;
  if (changed) tell();
}

/** Make sure the suggestion is right for now; with `another`, move on from it. */
export function refreshPick(another = false): void {
  if (waitingForStore && !another) return;
  const mine = ++asking;
  waitingForStore = false;
  if (!homePickOn() || !saved) return settle(null, true, 0);
  const was = saved;
  const now = Date.now();
  triedAt = libraryLoaded() ? now : 0;
  const library = readLibrary(family);
  const keep = !another && !pickDue(was, now, clientStart());
  const turn = (was.turn ?? 0) + 1;
  if (!store || !library.length || !(keep ? was.from : turn % KINDS === STORE_TURN)) {
    return settle(ownPick(library, was, keep, turn), keep, turn);
  }
  waitingForStore = true;
  void fromStore(library, was, keep, turn).then((found) => {
    if (mine !== asking) return;
    waitingForStore = false;
    if (homePickOn() && saved) settle(found ?? ownPick(library, saved, keep, turn), keep, turn);
  });
}

/** Never suggest the current game again, and move on. */
export function hidePick(): void {
  const id = currentPick()?.game.id;
  if (!id) return;
  save({ ...saved, hidden: [...(saved?.hidden ?? []), id] });
  refreshPick(true);
}

/** Let every game that was turned down be suggested again. */
export function unhidePicks(): void {
  if (!saved) return;
  save({ ...saved, hidden: [] });
  refreshPick();
  tell();
}

/**
 * Move on when it's time, or when the user has played the suggestion. `busy` while
 * the user is on the home screen and using it: then it waits, so the card never
 * changes under them.
 */
export function cyclePick(busy: boolean): void {
  if (!homePickOn()) return;
  const now = Date.now();
  if (!saved) {
    if (now - askedAt > REREAD_MS) read();
    return;
  }
  if (busy) return;
  if (!current && now - triedAt < (now - clientStart() < LOADING_MS ? SOON_MS : RETRY_MS)) return;
  // Played since, or bought.
  const done = !!current && (wasPlayed(current.game.id) || (!!current.because && !!current.store && owns(current.game.id, family)));
  if (!current || done || pickDue(saved, now, clientStart())) refreshPick();
}

/** Follow the settings: called once they load, after each change, and when
 *  someone else signs in (with that user's settings). */
export function applyHomePickSettings(s: PluginSettings): void {
  const user = steamUser();
  const now = limitsOf(s);
  if (
    owner === user && on === !!s.homePick && family === !!s.familyGames && store === !!s.storeGames &&
    limits.match === now.match && limits.reviews === now.reviews
  ) {
    return;
  }
  if (owner !== user) current = saved = null;
  owner = user;
  on = !!s.homePick;
  family = !!s.familyGames;
  store = !!s.storeGames;
  limits = now;
  waitingForStore = false; // whatever was asked, was asked under other settings
  if (on && owner && !saved) read();
  refreshPick();
  tell();
}
