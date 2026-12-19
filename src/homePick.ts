// The home screen's suggestion: one never-played game at a time, a new one each
// time Steam starts and every few hours. homeCard.tsx draws it; Quick Access turns
// it on, moves it along and turns games down.
//
// Everything here belongs to one Steam account (`owner`). On a shared device,
// nobody sees a pick made from someone else's library, or moves theirs along.
import { getHomePick, setHomePick } from "./api";
import { libraryLoaded, playNextIds, readLibrary, wasPlayed } from "./library";
import { homePicks, nextPick, pickDue } from "./similarCore";
import type { Pick } from "./similarCore";
import { steamUser } from "./steamUser";
import { withTimeout } from "./timeout";
import type { HomePickState, PluginSettings } from "./types";

const RETRY_MS = 5 * 60_000; // with nothing to suggest, how often to look again...
const LOADING_MS = 3 * 60_000; // ...but just after Steam starts, its library may still
const SOON_MS = 10_000; // be filling up, so sooner
const REREAD_MS = 30_000; // without an answer from the backend, when to ask again
const ANSWER_MS = 10_000; // how long the backend gets: one call that never ends would hold up the rest

let owner = "";
let on = false;
let family = false;
let current: Pick | null = null;
let triedAt = 0; // when a suggestion was last looked for
// What `owner` has been suggested so far. The backend keeps it in a file (Steam
// doesn't keep localStorage across a restart); null until that has been read, and
// nothing is suggested before then, or every start would begin with the same game.
let saved: HomePickState | null = null;
let askedAt = 0;
let writing: Promise<unknown> = Promise.resolve();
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
export const currentPick = (): Pick | null => (homePickOn() ? current : null);
/** How many games the user has asked not to be suggested. */
export const hiddenCount = (): number => (homePickOn() ? (saved?.hidden ?? []).length : 0);

export function onPickChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Make sure the suggestion is right for now; with `another`, move on from it. */
export function refreshPick(another = false): void {
  let next: Pick | null = null;
  if (homePickOn() && saved) {
    const was = saved;
    const hidden = saved.hidden ?? [];
    const shown = saved.shown ?? [];
    const now = Date.now();
    triedAt = libraryLoaded() ? now : 0;
    const keep = !another && !pickDue(was, now, clientStart());
    const turnedDown = new Set(hidden);
    const seen = new Set(shown);
    // The favourites nearly always have the answer. Going on to every other game ever
    // played is most of the work in a big library, so only when they don't.
    const picks = homePicks(readLibrary(family), now / 1000, playNextIds(), (some) =>
      some.some(({ game: { id } }) => !turnedDown.has(id) && (keep ? id === was.id : !seen.has(id))),
    ).filter((p) => !turnedDown.has(p.game.id));
    next = (keep && picks.find((p) => p.game.id === was.id)) || nextPick(picks, shown);
    if (next && !(keep && next.game.id === was.id)) {
      const id = next.game.id;
      save({ id, at: now, start: clientStart(), shown: [...shown.filter((x) => x !== id), id], hidden });
    }
  }
  const changed =
    next?.game.id !== current?.game.id || next?.because.id !== current?.because.id;
  current = next;
  if (changed) tell();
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
  const played = !!current && wasPlayed(current.game.id);
  if (!current || played || pickDue(saved, now, clientStart())) refreshPick();
}

/** Follow the settings: called once they load, after each change, and when
 *  someone else signs in (with that user's settings). */
export function applyHomePickSettings(s: PluginSettings): void {
  const user = steamUser();
  if (owner === user && on === !!s.homePick && family === !!s.familyGames) return;
  if (owner !== user) current = saved = null;
  owner = user;
  on = !!s.homePick;
  family = !!s.familyGames;
  if (on && owner && !saved) read();
  refreshPick();
  tell();
}
