// The home screen's suggestion: one never-played game at a time, a new one each
// time Steam starts and every few hours. homeCard.tsx draws it; Quick Access turns
// it on, moves it along and turns games down.
//
// Everything here belongs to one Steam account (`owner`). On a shared device,
// nobody sees a pick made from someone else's library, or moves theirs along.
import { minutesPlayed, playNextIds, readLibrary } from "./library";
import { homePicks, nextPick, pickDue } from "./similarCore";
import type { Pick } from "./similarCore";
import { steamUser } from "./steamUser";
import type { PluginSettings } from "./types";

// Kept in the Steam client, on the device, one entry per account.
const storageKey = (): string => `enhancedgv.homePick.${owner}`;
interface Saved {
  id?: number; // the suggestion
  at?: number; // when it was made
  start?: number; // when the Steam client it was made in started
  shown?: number[]; // what has been suggested, oldest first
  hidden?: number[]; // "Don't suggest this game"
}
const RETRY_MS = 5 * 60_000; // with nothing to suggest, how often to look again

let owner = "";
let on = false;
let family = false;
let current: Pick | null = null;
let triedAt = 0; // when a suggestion was last looked for
const listeners = new Set<() => void>();
// Later rather than now: a pick can be made while home is being drawn.
const tell = () => queueMicrotask(() => listeners.forEach((l) => l()));

// When this run of Steam's interface began: it changes when Steam starts (and when
// Decky restarts the interface), not on waking from sleep or a plugin update.
const clientStart = (): number => Math.round(window.performance?.timeOrigin ?? 0);

function load(): Saved {
  try {
    const s = JSON.parse(window.localStorage.getItem(storageKey()) ?? "{}");
    return s && typeof s === "object" ? s : {};
  } catch {
    return {};
  }
}

function save(s: Saved): void {
  try {
    window.localStorage.setItem(storageKey(), JSON.stringify(s));
  } catch {
    /* storage full: it just isn't remembered */
  }
}

/** The suggestion is on for whoever is signed in right now. */
export const homePickOn = (): boolean => on && !!owner && owner === steamUser();
export const currentPick = (): Pick | null => (homePickOn() ? current : null);
/** How many games the user has asked not to be suggested. */
export const hiddenCount = (): number => (homePickOn() ? (load().hidden ?? []).length : 0);

export function onPickChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Make sure the suggestion is right for now; with `another`, move on from it. */
export function refreshPick(another = false): void {
  let next: Pick | null = null;
  if (homePickOn()) {
    const saved = load();
    const hidden = saved.hidden ?? [];
    const shown = saved.shown ?? [];
    const now = Date.now();
    const library = readLibrary(family);
    // Steam is still loading the library just after it starts: look again soon.
    triedAt = library.length ? now : 0;
    const picks = homePicks(library, now / 1000, playNextIds()).filter(
      (p) => !hidden.includes(p.game.id),
    );
    const keep = !another && !pickDue(saved, now, clientStart());
    next = (keep && picks.find((p) => p.game.id === saved.id)) || nextPick(picks, shown);
    if (next && !(keep && next.game.id === saved.id)) {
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
  const saved = load();
  save({ ...saved, hidden: [...(saved.hidden ?? []), id] });
  refreshPick(true);
}

/** Let every game that was turned down be suggested again. */
export function unhidePicks(): void {
  save({ ...load(), hidden: [] });
  refreshPick();
  tell();
}

/**
 * Move on when it's time, or when the user has played the suggestion. `busy` while
 * the user is on the home screen and using it: then it waits, so the card never
 * changes under them.
 */
export function cyclePick(busy: boolean): void {
  if (busy || !homePickOn()) return;
  const now = Date.now();
  if (!current && now - triedAt < RETRY_MS) return;
  const played = !!current && minutesPlayed(current.game.id) > 0;
  if (!current || played || pickDue(load(), now, clientStart())) refreshPick();
}

/** Follow the settings: called once they load, after each change, and when
 *  someone else signs in (with that user's settings). */
export function applyHomePickSettings(s: PluginSettings): void {
  const user = steamUser();
  if (owner === user && on === !!s.homePick && family === !!s.familyGames) return;
  if (owner !== user) current = null;
  owner = user;
  on = !!s.homePick;
  family = !!s.familyGames;
  refreshPick();
  tell();
}
