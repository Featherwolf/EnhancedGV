// Lightweight diagnostics shared between the library-page patch and the Quick
// Access panel. The patch records what it found at each hop; the QAM reads it so
// the user can see exactly what happened on their device (which is otherwise
// only visible in the Decky console log).

export interface DiagState {
  ts: number;
  installClass: string | null; // resolved appDetailsClasses.InnerContainer
  appid: number | null;
  renderFuncFound: boolean | null; // HOP1
  overviewFound: boolean | null; // HOP2
  injected: boolean | null;
  containerClasses: string[]; // classNames of array-children nodes on failure
  note: string;
  // --- tab layer ---
  tabs: { id: string; title: string }[] | null; // tabs found on the app page
  path: string | null; // which integration path was taken
  sawTabs: boolean | null; // a tab strip existed at all
  matchedTab: { id: string; title: string } | null; // the tab we replaced
  // --- data / render layer (set by StorePanel) ---
  panelState: "loading" | "rendered" | "hidden" | null;
  panelError: string | null;
  dataOk: {
    appdetails: boolean;
    reviews: boolean;
    news: boolean;
    deck: boolean;
  } | null;
  // Where the panel is in its window, while the diagnostics are open. h === 0 means
  // the page's layout collapsed it; top beyond vh, that it is off the screen.
  panelRect: { w: number; h: number; top: number; vh: number } | null;
}

const EMPTY: DiagState = {
  ts: 0,
  installClass: null,
  appid: null,
  renderFuncFound: null,
  overviewFound: null,
  injected: null,
  containerClasses: [],
  note: "patch not run yet",
  tabs: null,
  path: null,
  sawTabs: null,
  matchedTab: null,
  panelState: null,
  panelError: null,
  dataOk: null,
  panelRect: null,
};

let state: DiagState = { ...EMPTY };
const listeners = new Set<(d: DiagState) => void>();

// Synchronous render probe: incremented in StorePanel's render BODY (not an
// effect), so it counts even if the component mounts+unmounts before effects
// run. Polled by the QAM. Tells us definitively whether our content is being
// rendered by Steam's tab content area at all.
let storeRenders = 0;
export function markStoreRender(): void {
  storeRenders++;
}
export function getStoreRenders(): number {
  return storeRenders;
}

// Injection lifecycle counters (polled by the QAM like storeRenders). These
// pinpoint WHERE the pipeline drops the panel: F renders but injection misses ->
// structural predicate broke; injections apply but the panel unmounts and mounts
// stop -> the committed tree lost our element anyway; mounts < unmounts -> panel
// currently dead (drives the fallback's health check too).
let fFires = 0;
let injectApplies = 0;
let injectMisses = 0;
let lastMissReason = "";
// Timestamps: distinguish "panel died while the page was open" (route renders
// continue after the unmount with no re-apply) from "the user left the page"
// (everything freezes together). Ages are computed by the QAM poll.
let lastRouteRenderAt = 0;
let lastApplyAt = 0;
let lastMountAt = 0;
let lastUnmountAt = 0;
export function markRouteRender(): void {
  fFires++;
  lastRouteRenderAt = Date.now();
}
// Mount/unmount tallies keyed by `${slot}:${appid}`. BOTH dimensions matter:
// a live fallback must not mask a dead primary, and — because Steam keeps
// left-behind pages mounted but hidden — game A's still-mounted panel must not
// mask a dead panel on game B (the page the user is actually looking at).
const panelMounts: Record<string, number> = {};
const panelUnmounts: Record<string, number> = {};
// Lifecycle flight recorder. MUST be console.warn: on-device cef_log.txt captures
// only WARNING+ console messages — a 3.3MB log spanning months contained zero of
// our console.log lines while other plugins' warns/errors all appeared.
const clog = (...a: unknown[]) =>
  console.warn("[EnhancedGV]", new Date().toISOString(), ...a);

export function markInjectApply(): void {
  injectApplies++;
  lastApplyAt = Date.now();
  clog("inject apply", `#${injectApplies}`);
}
export function markInjectMiss(reason: string): void {
  injectMisses++;
  // Logged only when the reason changes: the resync heartbeat repeats a miss
  // every 2 s, which was ~1,800 identical lines an hour in Steam's CEF log.
  if (reason !== lastMissReason) clog("inject MISS", reason);
  lastMissReason = reason;
}
export function markPanelMount(slot: string, appid: number): void {
  const k = `${slot}:${appid}`;
  panelMounts[k] = (panelMounts[k] ?? 0) + 1;
  lastMountAt = Date.now();
  clog("panel MOUNT", k, `(${panelMounts[k]})`);
}
export function markPanelUnmount(slot: string, appid: number): void {
  const k = `${slot}:${appid}`;
  panelUnmounts[k] = (panelUnmounts[k] ?? 0) + 1;
  lastUnmountAt = Date.now();
  clog("panel UNMOUNT", k, `(${panelUnmounts[k]})`);
}
// appid omitted = "any game's panel in this slot is alive" (QAM display only —
// gates that decide recovery MUST pass the appid).
export function isPanelAlive(slot: string, appid?: number): boolean {
  if (appid != null) {
    const k = `${slot}:${appid}`;
    return (panelMounts[k] ?? 0) > (panelUnmounts[k] ?? 0);
  }
  const keys = new Set([...Object.keys(panelMounts), ...Object.keys(panelUnmounts)]);
  return [...keys].some(
    (k) => k.startsWith(`${slot}:`) && (panelMounts[k] ?? 0) > (panelUnmounts[k] ?? 0)
  );
}
export function getProbeCounters(): {
  fFires: number;
  injectApplies: number;
  injectMisses: number;
  lastMissReason: string;
  mounts: string;
  ages: string;
} {
  const slots = new Set([...Object.keys(panelMounts), ...Object.keys(panelUnmounts)]);
  const mounts =
    [...slots]
      .map((s) => `${s} ${panelMounts[s] ?? 0}/${panelUnmounts[s] ?? 0}`)
      .join(" · ") || "none";
  const ago = (t: number) => (t ? `${Math.round((Date.now() - t) / 1000)}s` : "—");
  const ages = `route ${ago(lastRouteRenderAt)} · apply ${ago(lastApplyAt)} · mnt ${ago(lastMountAt)} · unmnt ${ago(lastUnmountAt)}`;
  return { fFires, injectApplies, injectMisses, lastMissReason, mounts, ages };
}

// Gamepad nav-bridge state (fiber capture of Steam's FocusNavNode) — polled by
// the QAM; the decisive readout for whether the panel joined the focus tree.
let navBridgeNote = "—";
export function setNavBridgeNote(note: string): void {
  navBridgeNote = note;
  clog("navBridge:", note);
}
export function getNavBridgeNote(): string {
  return navBridgeNote;
}

// Video pipeline probe: the hero reports WHY playback isn't happening (autoplay
// policy rejection vs dead progressive URLs vs codec) — polled by the QAM.
let videoNote = "—";
export function setVideoNote(note: string): void {
  videoNote = note;
  clog("video:", note);
}
export function getVideoNote(): string {
  return videoNote;
}

// The Steam UI document the panel mounts into (stashed by the panel's host in
// patchLibraryApp.tsx). The plugin's own `document` global is a hidden ~1px context — DOM-level
// injection must target this one.
let lastPanelDoc: Document | null = null;
export function stashPanelDoc(doc: Document | null | undefined): void {
  if (doc) lastPanelDoc = doc;
}
export function getPanelDoc(): Document | null {
  return lastPanelDoc;
}

// The panel on screen, for measurePanel.
let panel: HTMLElement | null = null;
export function trackPanel(el: HTMLElement | null): () => void {
  panel = el;
  return () => {
    if (panel === el) panel = null; // or the whole page stays in memory with it
  };
}

// Where the panel is and how big, for the diagnostics readout. Only called while
// that is showing: measuring makes Steam lay out the whole page on the spot, and
// doing it on every render caused the longest freezes as a game page opened.
export function measurePanel(): void {
  const r = panel?.isConnected ? panel.getBoundingClientRect() : null;
  setDiag({
    panelRect: r && {
      // Against the window the panel is in: the plugin's own is a hidden ~1px one.
      vh: panel?.ownerDocument.defaultView?.innerHeight ?? 0,
      w: Math.round(r.width),
      h: Math.round(r.height),
      top: Math.round(r.top),
    },
  });
}

export function setDiag(patch: Partial<DiagState>): void {
  state = { ...state, ...patch, ts: Date.now() };
  listeners.forEach((l) => {
    try {
      l(state);
    } catch {
      /* ignore listener errors */
    }
  });
}

export function getDiag(): DiagState {
  return state;
}

export function subscribeDiag(fn: (d: DiagState) => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

// Enumerate every element in a render output that has both a className and an
// array of children — i.e. every candidate injection container — so a broken
// class-module lookup can be diagnosed from a single log/QAM paste.
export function collectContainerClasses(node: unknown): string[] {
  const seen: string[] = [];
  const visit = (n: any, depth: number) => {
    if (!n || depth > 40) return;
    if (
      typeof n?.props?.className === "string" &&
      Array.isArray(n?.props?.children)
    ) {
      seen.push(n.props.className);
    }
    const kids = n?.props?.children;
    if (Array.isArray(kids)) kids.forEach((k) => visit(k, depth + 1));
    else if (kids) visit(kids, depth + 1);
  };
  try {
    visit(node, 0);
  } catch {
    /* defensive */
  }
  return seen;
}
