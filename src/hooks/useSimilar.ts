import { useEffect, useState } from "react";
import { getStoreTags } from "../api";
import { getGameIdentity } from "../identity";
import { libraryTags, readLibrary } from "../library";
import { steamAppidOf } from "../providers";
import { similarGames } from "../similarCore";
import type { Match } from "../similarCore";
import type { DataRef } from "../types";

/**
 * Library games like the one on the page; null until worked out. Steam games use
 * the tags the client already has. A non-Steam game matched to a Steam page the
 * user doesn't own gets that page's tags from the store.
 */
export function useSimilar(
  appid: number,
  ref: DataRef | null,
  enabled: boolean,
  family: boolean,
): Match[] | null {
  const steamId = steamAppidOf(ref);
  const [matches, setMatches] = useState<Match[] | null>(null);
  useEffect(() => {
    setMatches(null);
    if (!enabled) return;
    let alive = true;
    // After the page has painted: comparing a big library takes a few frames.
    const timer = setTimeout(async () => {
      let tags = libraryTags(appid);
      if (!tags.length && steamId) tags = libraryTags(steamId);
      if (!tags.length && steamId) {
        tags = (await getStoreTags(steamId).catch(() => null))?.tags ?? [];
      }
      const self = { id: steamId ?? appid, name: getGameIdentity(appid).title };
      if (alive) setMatches(similarGames(readLibrary(family), tags, self));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [appid, steamId, enabled, family]);
  return matches;
}
