import { useEffect, useState } from "react";
import { getAll, getAllFromProvider, getAppDetails, getSettings } from "../api";
import { steamUser } from "../steamUser";
import { DEFAULT_EXPANDED } from "../types";
import type { AppData, AppDetails, DataRef, PluginSettings } from "../types";
import { refKey, refIsValid } from "../providers";
import { resolveLanguage, resolveCountry } from "../lang";

// Module-level caches survive the re-splicing of the panel into the app tree,
// so navigating back to a game (or a re-render of renderFunc) never refetches.
// Keyed by the tagged-ref string ("steam:730" / "hasheous:1234") so Steam and
// non-Steam sources never collide even if their numeric ids overlap.
const dataCache = new Map<string, AppData>();
const inflight = new Map<string, Promise<AppData>>();

// First-paint cache: the appdetails-only result (hero, description, features).
// It is requested alongside the full get_all so the panel can paint the moment
// the single store-details request lands, instead of waiting for the slowest of
// appdetails + reviews + news + deck. Steam-only — a non-Steam provider answers
// from one call already, so it has no slower half to run ahead of. Superseded by
// dataCache the moment the full result arrives.
const coreCache = new Map<string, AppData>();
const coreInflight = new Map<string, Promise<AppData | null>>();

// Failures are cached too (with a short TTL): the panel remounts on every tab
// switch (Steam's tab transition is keyed), and without a negative cache a game
// whose store fetch fails would flash loading -> error and refire the request on
// every switch, forever.
const failureCache = new Map<string, { res: AppData; at: number }>();
const FAILURE_TTL_MS = 60_000;

// A good result is reused for this long, then refreshed in the background on
// the next visit (stale-while-revalidate, like the backend; its own cache
// decides whether that costs a Steam request). Without this, a Steam session
// left running for days never showed a game's new update notes or reviews.
const DATA_MAX_AGE_MS = 30 * 60_000;
const fetchedAt = new WeakMap<AppData, number>();

// A Decky callable against a dead/stale Python backend can hang FOREVER (neither
// resolve nor reject) — observed on-device as the panel stuck on "loading" with no
// error. Racing a timeout turns that silence into a visible, actionable message.
// Cold get_all can take ~30s, but the backend itself caps it at 40s (wait_for).
// A dead/unstarted backend never answers, so a shorter frontend cap turns
// "placeholder forever" into a visible error fast. get_settings (trivial, reads
// a local file) uses a much shorter cap — if IT times out the backend is dead.
// Just above the backend's own 40 s cap on get_all, so this fires only when
// the backend really isn't answering. At 25 s it fired on a merely slow
// network too, threw away sections that had already arrived, and blamed a
// dead backend.
const CALL_TIMEOUT_MS = 45_000;
const SETTINGS_TIMEOUT_MS = 6_000;
// The first-paint call is a single HTTP request behind a disk cache; if it has
// not answered well before get_all would, there is nothing to gain from it.
const CORE_TIMEOUT_MS = 20_000;
export function withTimeout<T>(p: Promise<T>, what: string, ms = CALL_TIMEOUT_MS): Promise<T> {
  let timer: ReturnType<typeof setTimeout>;
  return Promise.race([
    p.finally(() => clearTimeout(timer)),
    new Promise<T>((_, reject) => {
      timer = setTimeout(
        () =>
          reject(
            new Error(`${what} timed out after ${ms / 1000}s — plugin backend not responding (Decky may have failed to start it; try a full Steam restart or reinstall)`)
          ),
        ms
      );
    }),
  ]);
}

let settingsCache: PluginSettings | null = null;
let settingsPromise: Promise<PluginSettings> | null = null;
// Bumped by primeSettings; a slow in-flight get_settings only writes the cache
// if no newer prime happened meanwhile (else a stale disk read reverts a toggle
// the user just changed).
let settingsGen = 0;

// Cap the per-appid caches so a long browsing session can't grow the Steam UI
// heap without bound (LRU by Map insertion order).
const CACHE_CAP = 24;
function lruSet<K, V>(m: Map<K, V>, k: K, v: V): void {
  if (m.has(k)) m.delete(k);
  m.set(k, v);
  while (m.size > CACHE_CAP) {
    const oldest = m.keys().next().value as K | undefined;
    if (oldest === undefined) break;
    m.delete(oldest);
  }
}

// Subscribers (open panels) get notified when settings change so a Quick Access
// toggle is reflected live, not only after a reload.
const settingsListeners = new Set<(s: PluginSettings) => void>();

const DEFAULT_SETTINGS: PluginSettings = {
  sections: {
    media: true,
    about: true,
    features: true,
    reviews: true,
    news: true,
    deck: true,
    similar: true,
  },
  // "auto" = follow the Steam client language/region (resolved at fetch time via
  // resolveLanguage/resolveCountry). An explicit language name is an override.
  language: "auto",
  country: "auto",
  nonSteamSources: false,
};

function mergeSettings(s: Partial<PluginSettings> | null | undefined): PluginSettings {
  return {
    ...DEFAULT_SETTINGS,
    ...(s ?? {}),
    sections: { ...DEFAULT_SETTINGS.sections, ...(s?.sections ?? {}) },
    expanded: { ...DEFAULT_EXPANDED, ...(s?.expanded ?? {}) },
  };
}

// The account the settings were last loaded for.
let settingsUser: string | null = null;
/** Someone else signed in to Steam: load their settings and tell everyone. Cheap to call often. */
export function followSteamUser(): void {
  const user = steamUser();
  if (user === settingsUser) return;
  const first = settingsUser === null;
  settingsUser = user;
  if (first) return;
  settingsGen++;
  settingsCache = null;
  settingsPromise = null;
  void loadSettings().then((s) => settingsListeners.forEach((l) => l(s)));
}

/** Run `fn` with the saved settings, then again after every change. */
export function followSettings(fn: (s: PluginSettings) => void): () => void {
  settingsListeners.add(fn);
  void loadSettings().then((s) => {
    if (settingsListeners.has(fn)) fn(s);
  });
  return () => settingsListeners.delete(fn);
}

/** Seed the shared settings cache and notify open panels. Called after a save. */
export function primeSettings(next: PluginSettings): void {
  settingsGen++;
  settingsCache = mergeSettings(next);
  settingsPromise = null;
  settingsListeners.forEach((l) => l(settingsCache as PluginSettings));
}

// Reviews chip-filter cache lives in ReviewsSection; register a clearer so
// "Clear cached store data" flushes it too (kept coherent with dataCache).
const extraCacheClearers = new Set<() => void>();
export function registerCacheClearer(fn: () => void): () => void {
  extraCacheClearers.add(fn);
  return () => extraCacheClearers.delete(fn);
}

/** Drop the in-memory app-data caches so re-viewing a game forces a refetch. */
export function clearFrontendCache(): void {
  dataCache.clear();
  inflight.clear();
  failureCache.clear();
  coreCache.clear();
  coreInflight.clear();
  extraCacheClearers.forEach((fn) => {
    try {
      fn();
    } catch {
      /* ignore */
    }
  });
}

async function loadSettings(): Promise<PluginSettings> {
  if (settingsCache) return settingsCache;
  if (!settingsPromise) {
    const gen = settingsGen;
    settingsPromise = withTimeout(getSettings(), "get_settings", SETTINGS_TIMEOUT_MS)
      .then((s) => {
        const merged = mergeSettings(s);
        // Only adopt the disk read if the user hasn't changed settings while it
        // was in flight (primeSettings bumps settingsGen).
        if (gen === settingsGen && !settingsCache) settingsCache = merged;
        return settingsCache ?? merged;
      })
      .catch(() => {
        // Don't pin defaults for the whole session: let a later call retry.
        settingsPromise = null;
        // If the user changed settings while this read was in flight, honor the
        // primed value instead of reverting the panel to defaults on error.
        return settingsCache ?? DEFAULT_SETTINGS;
      });
  }
  return settingsPromise;
}

async function loadData(ref: DataRef, settings: PluginSettings): Promise<AppData> {
  const key = refKey(ref);
  const cached = dataCache.get(key);
  if (cached) {
    fetchInfo = { startedAt: 0, settledAt: Date.now(), note: `cache hit (${key})` };
    if (Date.now() - (fetchedAt.get(cached) ?? 0) > DATA_MAX_AGE_MS) {
      // Answer from memory now; the refresh lands in dataCache for next time.
      void fetchFull(ref, settings, key).catch(() => null);
    }
    return cached;
  }

  const failed = failureCache.get(key);
  if (failed) {
    if (Date.now() - failed.at < FAILURE_TTL_MS) return failed.res;
    failureCache.delete(key); // TTL expired -> allow a retry
  }
  return fetchFull(ref, settings, key);
}

function fetchFull(ref: DataRef, settings: PluginSettings, key: string): Promise<AppData> {
  let promise = inflight.get(key);
  if (!promise) {
    fetchInfo = { startedAt: Date.now(), settledAt: 0, note: `get_all(${key}) in flight` };
    const lang = resolveLanguage(settings.language);
    const cc = resolveCountry(settings.country);
    // Steam appid -> get_all; any other provider -> get_all_provider (same shape).
    const call =
      ref.provider === "steam"
        ? getAll(Number(ref.id), lang, cc)
        : getAllFromProvider(ref.provider, ref.id, lang, cc);
    promise = withTimeout(call, "get_all")
      .then((res) => {
        fetchInfo = {
          startedAt: fetchInfo.startedAt,
          settledAt: Date.now(),
          note: res && res.ok ? `ok (${key})` : `not ok: ${res?.error ?? "?"}`,
        };
        // get_all succeeds even when only the store details failed. A
        // transient details failure (throttling, an empty reply, a timeout)
        // goes in failureCache like any failure, so a visit a minute later
        // tries again; a real "no store page" stays for the session (#11).
        /* Same for a Switch update history still loading in the backend: it
           lands in the backend cache, so the next ask picks it up. */
        const retryable =
          !!res?.ok &&
          ((res.appdetails?.ok === false && !!res.appdetails.transient) ||
            (res.news?.ok === false && !!res.news.transient));
        if (res && res.ok && !retryable) {
          lruSet(dataCache, key, res);
          fetchedAt.set(res, Date.now());
        } else lruSet(failureCache, key, { res, at: Date.now() });
        return res;
      })
      .catch((e) => {
        fetchInfo = {
          startedAt: fetchInfo.startedAt,
          settledAt: Date.now(),
          note: `rejected: ${String(e)}`,
        };
        // Negative-cache the failure (incl. the 45s timeout) so a hung backend
        // serves the error instantly on the next remount instead of re-hanging.
        lruSet(failureCache, key, {
          res: { ok: false, error: String(e) } as AppData,
          at: Date.now(),
        });
        throw e;
      })
      .finally(() => inflight.delete(key));
    inflight.set(key, promise);
  }
  return promise;
}

// A first-paint AppData: real store details, the other three sections marked
// pending so StorePanel shows their loading placeholder rather than "no data".
const PENDING_SECTION = { ok: false, error: "loading" };
function corePaint(appid: number, d: AppDetails): AppData {
  return {
    ok: true,
    appid,
    appdetails: d,
    reviews: PENDING_SECTION as unknown as AppData["reviews"],
    news: PENDING_SECTION as unknown as AppData["news"],
    deck: PENDING_SECTION as unknown as AppData["deck"],
    partial: true,
  };
}

// appdetails on its own, for the first paint. Non-Steam refs resolve to null
// (nothing to run ahead of), as do failures — get_all is the authority and
// reports the real error.
function loadCore(ref: DataRef, settings: PluginSettings): Promise<AppData | null> {
  if (ref.provider !== "steam") return Promise.resolve(null);
  const appid = Number(ref.id);
  const key = refKey(ref);
  const cached = coreCache.get(key) ?? dataCache.get(key);
  if (cached) return Promise.resolve(cached);

  let promise = coreInflight.get(key);
  if (!promise) {
    promise = withTimeout(
      getAppDetails(appid, resolveLanguage(settings.language), resolveCountry(settings.country)),
      "get_appdetails",
      CORE_TIMEOUT_MS
    )
      .then((d) => {
        if (!d || !d.ok) return null;
        const paint = corePaint(appid, d);
        lruSet(coreCache, key, paint);
        return paint;
      })
      .catch(() => null)
      .finally(() => coreInflight.delete(key));
    coreInflight.set(key, promise);
  }
  return promise;
}

/**
 * Start the store fetch for a game BEFORE the panel mounts. The injector calls
 * this the moment Steam renders the app-page route, so the round-trip overlaps
 * the page transition and the panel's own DOM/portal work instead of starting
 * after it. Purely speculative: results land in the same caches the panel reads,
 * and every failure path is swallowed.
 */
export function prefetchAppData(ref: DataRef): void {
  if (!refIsValid(ref)) return;
  if (dataCache.has(refKey(ref))) return;
  void (async () => {
    try {
      const s = await loadSettings();
      void loadCore(ref, s).catch(() => null);
      void loadData(ref, s).catch(() => null);
    } catch {
      /* prefetch is best-effort */
    }
  })();
}

/** Read settings once at plugin start so they are never on the panel's path. */
export function warmSettings(): void {
  void loadSettings().catch(() => null);
}

export interface UseAppData {
  data: AppData | null;
  settings: PluginSettings;
  loading: boolean;
  error: string | null;
}

// Live fetch telemetry for the QAM diagnostics: answers "is the data call in
// flight, and for how long / how did it end" without needing console access.
let fetchInfo = { startedAt: 0, settledAt: 0, note: "idle" };
export function getFetchInfo(): { startedAt: number; settledAt: number; note: string } {
  return fetchInfo;
}

const hasFreshResult = (key: string | null): boolean => {
  if (!key) return false;
  if (dataCache.has(key) || coreCache.has(key)) return true;
  const f = failureCache.get(key);
  return !!f && Date.now() - f.at < FAILURE_TTL_MS;
};

// ref is null while the game is still being resolved (or a non-Steam game has no
// match) — no fetch happens in that case. The primitive `key` (not the ref
// object) drives the effect and the caches, so a fresh ref object with the same
// provider+id never refires the fetch.
export function useAppData(ref: DataRef | null): UseAppData {
  const key = refIsValid(ref) ? refKey(ref) : null;
  const cachedFor = (k: string | null): AppData | null =>
    k ? dataCache.get(k) ?? coreCache.get(k) ?? null : null;
  const [data, setData] = useState<AppData | null>(cachedFor(key));
  const [settings, setSettings] = useState<PluginSettings>(
    settingsCache ?? DEFAULT_SETTINGS
  );
  const [loading, setLoading] = useState<boolean>(!hasFreshResult(key));
  const [error, setError] = useState<string | null>(null);

  // Reconcile state DURING render when the ref changes (e.g. a QAM match edit
  // flips the resolved source X->Y): the async reset in the effect below runs
  // only after paint, which would flash the previous ref's cached content for one
  // frame. Adjusting state here re-renders synchronously before paint.
  const [prevKey, setPrevKey] = useState<string | null>(key);
  if (key !== prevKey) {
    setPrevKey(key);
    setData(cachedFor(key));
    setError(null);
    setLoading(!hasFreshResult(key));
  }

  // Live settings updates (e.g. section toggled in Quick Access).
  useEffect(() => {
    const listener = (s: PluginSettings) => setSettings(s);
    settingsListeners.add(listener);
    return () => {
      settingsListeners.delete(listener);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    // Reset from cache on ref change (covers a reused panel instance).
    setData(cachedFor(key));
    setError(null);

    // Null (still resolving) / invalid refs won't have data; skip the round-trip.
    // StorePanel gates on the resolver status, so this "no data" state is never
    // shown as an error to the user.
    if (!key || !refIsValid(ref)) {
      setLoading(false);
      setError("no appid");
      return;
    }

    setLoading(!hasFreshResult(key));

    (async () => {
      try {
        const s = await loadSettings();
        if (!cancelled) setSettings(s);
        // Two requests, one round trip apart at worst: whichever of the two
        // lands first paints. The first-paint result is only adopted while the
        // full one is still outstanding (and is a no-op for non-Steam refs).
        let full = false;
        void loadCore(ref, s).then((paint) => {
          if (cancelled || full || !paint) return;
          setData(paint);
          setLoading(false);
        });
        let res: AppData;
        try {
          res = await loadData(ref, s);
        } finally {
          // Also on failure: a first paint landing after get_all has failed
          // would otherwise leave its sections waiting forever.
          full = true;
        }
        if (cancelled) return;
        if (res && res.ok) {
          setData(res);
        } else {
          setError(res?.error ?? "unavailable");
          // Keep a first paint that is already on screen, but stop the remaining
          // sections from waiting on a result that will never arrive.
          setData((d) => (d && d.partial ? { ...d, partial: false } : d));
        }
      } catch (e) {
        if (!cancelled) {
          setError(String(e));
          setData((d) => (d && d.partial ? { ...d, partial: false } : d));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
    // Depend on the primitive key; `ref` is captured in the closure and is
    // consistent with `key` for this render (both derive from the same ref).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return { data, settings, loading, error };
}
