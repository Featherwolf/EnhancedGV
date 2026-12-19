// The home screen's suggestion: one never-played game, a different one each day.
// homeCard.tsx draws it; Quick Access turns it on and moves it along.
//
// Everything here belongs to one Steam account (`owner`). On a shared device,
// nobody sees a pick made from someone else's library, or moves theirs along.
import { playNextIds, readLibrary } from "./library";
import { homePicks, pickForDay } from "./similarCore";
import type { Pick } from "./similarCore";
import { steamUser } from "./steamUser";
import type { PluginSettings } from "./types";

// What was picked today, so it stays put all day even as the ranking shifts, and
// how often "Show another" was pressed. Kept in the Steam client, on the device,
// one entry per account.
const storageKey = (): string => `enhancedgv.homePick.${owner}`;
interface Saved {
  day: number;
  skip: number;
  id: number;
}

let owner = "";
let on = false;
let family = false;
let current: Pick | null = null;
const listeners = new Set<() => void>();

const today = (): number =>
  Math.floor((Date.now() - new Date().getTimezoneOffset() * 60_000) / 86_400_000);

function load(): Partial<Saved> {
  try {
    return JSON.parse(window.localStorage.getItem(storageKey()) ?? "{}") ?? {};
  } catch {
    return {};
  }
}

/** The suggestion is on for whoever is signed in right now. */
export const homePickOn = (): boolean => on && !!owner && owner === steamUser();
export const currentPick = (): Pick | null => (homePickOn() ? current : null);

export function onPickChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Work out today's pick; `skip` more moves on to another. */
export function refreshPick(skip = 0): void {
  let next: Pick | null = null;
  if (homePickOn()) {
    const saved = load();
    const day = today();
    const total = (Number(saved.skip) || 0) + skip;
    const picks = homePicks(readLibrary(family), playNextIds());
    next =
      (!skip && saved.day === day && picks.find((p) => p.game.id === saved.id)) ||
      pickForDay(picks, day, total);
    if (next) {
      try {
        window.localStorage.setItem(
          storageKey(),
          JSON.stringify({ day, skip: total, id: next.game.id }),
        );
      } catch {
        /* storage full: today's pick just isn't remembered */
      }
    }
  }
  const changed =
    next?.game.id !== current?.game.id || next?.because.id !== current?.because.id;
  current = next;
  if (changed) listeners.forEach((l) => l());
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
  listeners.forEach((l) => l());
}
