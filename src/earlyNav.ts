// Early-navigation replay.
//
// The panel is injected into a page Steam already owns, so there is always a
// window — however short — between the app page becoming interactive and the
// panel being focusable: first our host <div> does not exist, then it exists but
// is empty until the panel renders into it. A D-pad Down (or a stick flick) in
// that window moves the cursor from the header/Play area straight past our slot
// to the tab strip, and when the panel then fills in the user has "skipped" a
// section they never saw: the tab they are on is pushed far below the screen,
// and the next press jumps.
//
// So we keep a short history of focus moves in Steam's UI document. When a host
// lands on a page, a crossing of its slot in the moments before or after is
// replayed by putting focus on the panel's first stop — exactly where the press
// would have landed had the panel been there.
//
// The history is always on. It used to be armed by our route patch, but Decky
// does not call route patches on every page enter (in desktop Big Picture it
// called ours once, at plugin load, and never for a game page), so presses went
// unrecorded and were never replayed.
//
// Only DOM focus is read (Valve's nav sets real focus on its active element, so
// `focusin` mirrors gamepad navigation); nothing is intercepted or swallowed.

import { focusFirstStop } from "./focus";

interface Move {
  from: HTMLElement | null;
  to: HTMLElement;
  at: number;
}

// How long before or after the host lands a crossing still counts as "the user
// pressed down before the panel appeared". Long enough for a slow cold page,
// short enough that a deliberate move to the tabs is never hijacked.
const GRACE_MS = 2500;

let watched: Document | null = null;
let last: HTMLElement | null = null;
let moves: Move[] = [];
let onMove: (() => void) | null = null;
// The newest host, until a crossing of it is replayed or its grace runs out.
let slot: { host: HTMLElement; alive: () => boolean; at: number } | null = null;

// Past the grace period neither is of use, and one element in them is enough to keep
// a whole page in memory after Steam has removed it.
let forgetting: ReturnType<typeof setTimeout> | undefined;
function forgetLater(): void {
  clearTimeout(forgetting);
  forgetting = setTimeout(() => {
    moves = [];
    slot = null;
  }, GRACE_MS + 100);
}

// Where `el` sits relative to our host, counting only elements of the host's own
// page (its parent, the app-details root) and outside the host itself.
function position(host: HTMLElement, el: Element | null | undefined): number {
  if (!el || host.contains(el) || !host.parentElement?.contains(el)) return 0;
  return host.compareDocumentPosition(el);
}
const isAbove = (host: HTMLElement, el: Element | null | undefined): boolean => {
  const rel = position(host, el);
  // PRECEDING and not an ancestor of the host (ancestors precede it too).
  return !!(rel & Node.DOCUMENT_POSITION_PRECEDING) && !(rel & Node.DOCUMENT_POSITION_CONTAINS);
};
const isBelow = (host: HTMLElement, el: Element | null | undefined): boolean =>
  !!(position(host, el) & Node.DOCUMENT_POSITION_FOLLOWING);

// If one of `candidates` crossed the watched slot, move focus into the panel.
function check(candidates: Move[]): void {
  const s = slot;
  if (!s) return;
  try {
    if (!s.alive() || Date.now() - s.at > GRACE_MS) {
      slot = null;
      return;
    }
    if (!candidates.some((m) => isAbove(s.host, m.from) && isBelow(s.host, m.to))) return;
    slot = null;
    // ...and only while the user is still down there: if they came back up,
    // they are already where they wanted to be, and pulling them into the panel
    // would be the hijack this is meant to avoid. The panel may not have
    // rendered its first stop yet, so keep trying for up to a second.
    let tries = 20;
    const attempt = () => {
      if (!s.alive() || !isBelow(s.host, s.host.ownerDocument.activeElement)) return;
      if (!focusFirstStop(s.host) && --tries > 0) setTimeout(attempt, 50);
    };
    setTimeout(attempt, 0);
  } catch {
    slot = null;
  }
}

function onFocusIn(e: Event): void {
  const move = { from: last, to: e.target as HTMLElement, at: Date.now() };
  moves.push(move);
  if (moves.length > 8) moves.shift();
  forgetLater();
  last = move.to;
  check([move]);
  onMove?.();
}

/**
 * Record focus moves in `doc` (Steam's UI document) and call `cb` after each.
 * Cheap to call repeatedly: it only re-attaches when the document changes.
 */
export function watchEarlyNav(doc: Document | null | undefined, cb: () => void): void {
  onMove = cb;
  if (!doc || doc === watched) return;
  try {
    watched?.removeEventListener("focusin", onFocusIn, true);
    doc.addEventListener("focusin", onFocusIn, true);
    watched = doc;
    last = (doc.activeElement as HTMLElement) ?? null;
    moves = [];
  } catch {
    /* focus history is an optimization — never let it break injection */
  }
}

/** Full teardown on plugin unload. */
export function stopEarlyNav(): void {
  try {
    watched?.removeEventListener("focusin", onFocusIn, true);
  } catch {
    /* ignore */
  }
  clearTimeout(forgetting);
  watched = null;
  last = null;
  moves = [];
  onMove = null;
  slot = null;
}

/**
 * `host` just landed on a page: replay, once, a press that crossed its slot in
 * the GRACE_MS before, or that crosses it in the GRACE_MS after (the host is
 * empty until the panel renders into it). `alive` says whether it is still ours.
 */
export function replaySlotCrossing(host: HTMLElement, alive: () => boolean): void {
  const at = Date.now();
  slot = { host, alive, at };
  forgetLater();
  check(moves.filter((m) => m.at >= at - GRACE_MS));
}
