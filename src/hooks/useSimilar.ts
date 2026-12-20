import { useEffect, useState } from "react";
import { getStoreSimilar, getStoreTags } from "../api";
import { getGameIdentity } from "../identity";
import { resolveCountry, resolveLanguage } from "../lang";
import { libraryTags, owns, readLibrary } from "../library";
import { steamAppidOf } from "../providers";
import { similarGames, similarInStore } from "../similarCore";
import type { Limits, Match } from "../similarCore";
import type { DataRef } from "../types";

// The tags of the game on the page: the client already has them for library games. A
// non-Steam game matched to a Steam page the user doesn't own gets that page's.
async function tagsOf(appid: number, steamId: number | null): Promise<number[]> {
  const tags = libraryTags(appid);
  if (tags.length || !steamId) return tags;
  const known = libraryTags(steamId);
  return known.length ? known : (await getStoreTags(steamId).catch(() => null))?.tags ?? [];
}

const selfOf = (appid: number, steamId: number | null) => ({
  id: steamId ?? appid,
  name: getGameIdentity(appid).title,
});

/**
 * What Steam's store lists as similar to `steamId` and the user doesn't own. [] when
 * there is nothing, or no answer.
 */
export async function storeSimilar(
  appid: number,
  steamId: number,
  family: boolean,
  limits: Limits,
): Promise<Match[]> {
  const [tags, res] = await Promise.all([
    tagsOf(appid, steamId),
    getStoreSimilar(steamId, resolveLanguage(), resolveCountry()).catch(() => null),
  ]);
  const items = (res?.items ?? []).filter((g) => !owns(g.id, family));
  return similarInStore(items, tags, selfOf(appid, steamId), limits);
}

/**
 * Library games like the one on the page; null until worked out.
 */
export function useSimilar(
  appid: number,
  ref: DataRef | null,
  enabled: boolean,
  family: boolean,
  { match, reviews }: Limits,
): Match[] | null {
  const steamId = steamAppidOf(ref);
  const [matches, setMatches] = useState<Match[] | null>(null);
  useEffect(() => {
    setMatches(null);
    if (!enabled) return;
    let alive = true;
    const run = async () => {
      const tags = await tagsOf(appid, steamId);
      if (!alive) return;
      setMatches(tags.length ? similarGames(readLibrary(family), tags, selfOf(appid, steamId), { match, reviews }) : []);
    };
    // It is below the fold: let the page settle first.
    const timer = setTimeout(run, 400);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [appid, steamId, enabled, family, match, reviews]);
  return matches;
}
