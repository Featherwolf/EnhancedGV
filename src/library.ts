// The user's library as Steam's client already holds it: tags, play time, review
// score and cover for every game. Nothing here goes over the network. Every read
// is guarded: these are Steam internals, and a missing one must mean "no
// suggestions", never an error in Steam's UI.
import type { LibGame } from "./similarCore";

type AnyObj = any;

const APP_TYPE_GAME = 1;
const DECK_UNSUPPORTED = 1;
const DECK_VERIFIED = 3;

const stores = () =>
  window as unknown as { appStore?: AnyObj; collectionStore?: AnyObj; playNextStore?: AnyObj };

/** The signed-in user's games, hidden ones left out. Steam Family games only if asked. */
export function readLibrary(family: boolean): LibGame[] {
  const games: LibGame[] = [];
  try {
    const { appStore, collectionStore, playNextStore } = stores();
    // Dismissed from Steam's own Play Next suggestions: not wanted here either.
    const turnedDown = new Set(playNextStore?.m_rgLocalIgnoredAppIDs ?? []);
    // Asked as one list: asking about each game in turn took 200 times longer.
    const hidden = new Set(
      (collectionStore?.GetCollection?.("hidden")?.allApps ?? []).map((a: AnyObj) => a.appid),
    );
    for (const a of appStore?.allApps ?? []) {
      if (a?.app_type !== APP_TYPE_GAME || hidden.has(a.appid)) continue;
      const borrowed = !!a.BIsBorrowed?.();
      if (!family && borrowed) continue;
      games.push({
        id: a.appid,
        name: String(a.display_name ?? ""),
        tags: Array.from((a.store_tag ?? []) as Iterable<number>),
        minutes: a.minutes_playtime_forever ?? 0,
        lastPlayed: a.rt_last_time_played ?? 0,
        // For a shared game this is when its owner got it, which says nothing here.
        added: borrowed ? 0 : a.rt_purchased_time ?? 0,
        reviewPct: a.review_percentage_with_bombs ?? 0,
        installed: !!a.local_per_client_data?.installed,
        deckVerified: a.steam_deck_compat_category === DECK_VERIFIED,
        suggestible:
          !a.vr_only && a.steam_deck_compat_category !== DECK_UNSUPPORTED && !turnedDown.has(a.appid),
      });
    }
  } catch {
    /* Steam's stores changed shape: no suggestions */
  }
  return games;
}

/** Whether the game is the user's: in the library, and not just shared with them. */
export function owns(appid: number, family: boolean): boolean {
  try {
    const a = stores().appStore?.GetAppOverviewByAppID?.(appid);
    return !!a && (family || !a.BIsBorrowed?.());
  } catch {
    return false;
  }
}

/** Whether the game has been started by now, as Steam counts it. */
export function wasPlayed(appid: number): boolean {
  try {
    const a = stores().appStore?.GetAppOverviewByAppID?.(appid);
    return !!(a?.minutes_playtime_forever || a?.rt_last_time_played);
  } catch {
    return false;
  }
}

/** Whether Steam has any of the library yet: it loads a little after Steam starts. */
export function libraryLoaded(): boolean {
  try {
    return !!stores().appStore?.allApps?.length;
  } catch {
    return false;
  }
}

/** One library game's store tags, strongest first; [] when Steam has none. */
export function libraryTags(appid: number): number[] {
  try {
    const a = stores().appStore?.GetAppOverviewByAppID?.(appid);
    return Array.from((a?.store_tag ?? []) as Iterable<number>);
  } catch {
    return [];
  }
}

/** A store tag's name in the Steam client's language, "" if unknown. */
export function tagName(tag: number): string {
  try {
    return String(stores().appStore?.GetLocalizationForStoreTag?.(tag) ?? "");
  } catch {
    return "";
  }
}

/**
 * Where the game's portrait cover may be, best first: the user's own art, then
 * the client's local copies, then Steam's image server.
 */
export function coverUrls(appid: number): string[] {
  try {
    const { appStore } = stores();
    const a = appStore?.GetAppOverviewByAppID?.(appid);
    if (!a) return [];
    return [
      appStore.GetCustomVerticalCapsuleURLs?.(a),
      appStore.GetCachedVerticalCapsuleURL?.(a),
      appStore.GetVerticalCapsuleURLForApp?.(a),
    ].flat().filter((u): u is string => typeof u === "string" && !!u);
  } catch {
    return [];
  }
}

/** Steam's own Play Next suggestions, if the client has already fetched them. */
export function playNextIds(): number[] {
  try {
    const ids = stores().playNextStore?.m_cachedPlayNext?.appids;
    return Array.isArray(ids) ? [...ids] : [];
  } catch {
    return [];
  }
}
