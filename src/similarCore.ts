// Which games in the library are alike, worked out on the device.
//
// Steam gives every library game its ~20 store tags, strongest first. Two games
// are as alike as the tags they share, with a tag counting for more the higher
// it ranks on both. Checked against Steam's own "More like this" pages for 60
// well-played games: one of Steam's picks was in the top 6 here for 93% of them
// and in the top 12 for all of them, better than weighting rare tags up.
//
// Pure functions over plain data (library.ts reads it from Steam), so
// scripts/check_similar.mjs can test them without Steam.

export interface LibGame {
  id: number;
  name: string;
  tags: number[]; // store tag ids, strongest first
  minutes: number; // played, all time
  lastPlayed: number; // unix seconds, 0 = never
  added: number; // to the library, unix seconds, 0 = Steam doesn't say
  reviewPct: number; // positive reviews, 0 = too few to say
  installed: boolean;
  deckVerified: boolean;
  // Fine as a "play this next" suggestion: not VR-only, unsupported on Deck, or
  // turned down before.
  suggestible: boolean;
}

/** Pictures of a game that isn't in the library, where Steam has none to offer. */
export interface StoreArt {
  cover: string;
  header: string;
  hero: string;
}

export interface Match {
  game: LibGame;
  score: number; // 0..1
  shared: number[]; // shared tag ids, most telling first
  store?: StoreArt; // the user doesn't own it
}

export interface Pick {
  game: LibGame;
  score: number; // likeness to `because`, 0..1
  because: LibGame; // the played game it resembles most
  playing: boolean; // that one was played in the last two weeks
  store?: StoreArt; // the user doesn't own it
}

/** The other reason to suggest a game: it has been in the library a long time, unplayed. */
export interface Waiting {
  game: LibGame;
  because: null;
  since: number; // when it was added, unix seconds
}
export type Suggestion = Pick | Waiting;

/** What a game must at least have to be suggested. Both are the user's to set. */
export interface Limits {
  match: number; // likeness, 0..1
  reviews: number; // positive reviews, in percent
}
export const DEFAULT_LIMITS: Limits = { match: 0.5, reviews: 75 };
export function limitsOf(s: { minMatch?: number; minReviews?: number }): Limits {
  const percent = (v: unknown, or: number) =>
    typeof v === "number" && v >= 0 && v <= 100 ? v : or;
  return {
    match: percent(s.minMatch, DEFAULT_LIMITS.match * 100) / 100,
    reviews: percent(s.minReviews, DEFAULT_LIMITS.reviews),
  };
}

const MAX_SIMILAR = 12;
const DAY = 86_400;
const PLAYING_DAYS = 14;
const WAITING_DAYS = 180;
// The games suggestions follow: what was played lately and what was played most.
const RECENT = { games: 10, days: 120, minutes: 30 };
const MOST = { games: 6, minutes: 120 };

type Vec = Map<number, number>;

// A library is the same few hundred games on every page, so what each one works out
// to is kept: its tags' weights by id, its bare title by name.
const vectors = new Map<number, { tags: number[]; v: Vec }>();
function vectorOf(g: LibGame): Vec {
  const known = vectors.get(g.id);
  if (known?.tags.length === g.tags.length && known.tags.every((t, i) => t === g.tags[i])) {
    return known.v;
  }
  const v = vector(g.tags);
  vectors.set(g.id, { tags: g.tags, v });
  return v;
}

function vector(tags: number[]): Vec {
  const v: Vec = new Map();
  let sum = 0;
  tags.forEach((t, i) => {
    const w = 1 - i / (tags.length + 5);
    v.set(t, w);
    sum += w * w;
  });
  const norm = Math.sqrt(sum) || 1;
  v.forEach((w, t) => v.set(t, w / norm));
  return v;
}

function likeness(a: Vec, b: Vec): number {
  let score = 0;
  a.forEach((w, t) => (score += w * (b.get(t) ?? 0)));
  return score;
}

// The tags both have, most telling first.
function sharedTags(a: Vec, b: Vec): number[] {
  const weight = (t: number) => (a.get(t) ?? 0) * (b.get(t) ?? 0);
  return [...a.keys()].filter((t) => b.has(t)).sort((s, t) => weight(t) - weight(s));
}

// "Grand Theft Auto V Legacy" and "... V Enhanced" are one game to a player, so
// neither is a suggestion for the other.
const EDITION =
  /\b(the|of|edition|legacy|enhanced|remastered|remaster|definitive|complete|goty|game|year|hd|deluxe|ultimate|directors|cut|anniversary|special)\b/g;
const titles = new Map<string, string>();
function titleKey(s: string): string {
  let k = titles.get(s);
  if (k === undefined) {
    k = s.toLowerCase().replace(/['’]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").replace(EDITION, " ")
      .replace(/\s+/g, " ").trim();
    titles.set(s, k);
  }
  return k;
}
export function sameGame(a: string, b: string): boolean {
  const k = titleKey(a);
  return !!k && k === titleKey(b);
}

/**
 * Library games most like one with `tags`, best first: closest, or by `value`. `self`
 * is left out.
 */
export function similarGames(
  library: LibGame[],
  tags: number[],
  self: { id: number; name: string },
  limits = DEFAULT_LIMITS,
  value: (game: LibGame, score: number) => number = (_, score) => score,
): Match[] {
  if (!tags.length) return [];
  const v = vector(tags);
  return library
    .filter((g) => g.id !== self.id && g.tags.length > 0 && !sameGame(g.name, self.name))
    .map((game) => ({ game, score: likeness(v, vectorOf(game)) }))
    .filter((m) => m.score >= limits.match)
    .map((m) => ({ ...m, value: value(m.game, m.score) }))
    .sort((a, b) => b.value - a.value || b.game.reviewPct - a.game.reviewPct)
    .slice(0, MAX_SIMILAR)
    .map(({ game, score }) => ({ game, score, shared: sharedTags(v, vectorOf(game)) }));
}

interface StoreItem extends StoreArt {
  id: number;
  name: string;
  tags: number[];
  reviewPct: number;
  reviews: number;
}

// A review score that counts for less the fewer reviews there are: 100% of 12 is not
// better than 96% of 20,000.
const rating = ({ reviewPct, reviews }: StoreItem): number =>
  reviewPct - (reviewPct - 50) * 2 ** -Math.log10(reviews + 1);

/**
 * Games from the store compared with one the way the library's are, best first: those
 * that are both most like it and best reviewed.
 */
export function similarInStore(
  items: StoreItem[],
  tags: number[],
  self: { id: number; name: string },
  limits = DEFAULT_LIMITS,
): Match[] {
  const good = items.filter((g) => g.reviewPct >= limits.reviews);
  const art = new Map(good.map(({ id, cover, header, hero }) => [id, { cover, header, hero }]));
  const worth = new Map(good.map((g) => [g.id, rating(g)]));
  const games = good.map(({ id, name, tags: own, reviewPct }) => ({
    id, name, tags: own, reviewPct,
    minutes: 0, lastPlayed: 0, added: 0, installed: false, deckVerified: false, suggestible: true,
  }));
  return similarGames(games, tags, self, limits, (g, score) => score * (worth.get(g.id) ?? 0)).map(
    (m) => ({ ...m, store: art.get(m.game.id) }),
  );
}

/** The best of them as a suggestion, and how good it is, to compare it with others'. */
export function storePick(
  items: StoreItem[],
  seed: LibGame,
  now: number,
  limits = DEFAULT_LIMITS,
): (Pick & { worth: number }) | null {
  const best = similarInStore(items, seed.tags, seed, limits)[0];
  const item = items.find((g) => g.id === best?.game.id);
  if (!best || !item) return null;
  const { game, score, store } = best;
  const playing = now - seed.lastPlayed < PLAYING_DAYS * DAY;
  return { game, score, store, because: seed, playing, worth: score * rating(item) };
}

// Well-reviewed games the user has never played, under this title or another edition's.
function unplayed(library: LibGame[], limits: Limits): LibGame[] {
  const played = new Set(
    library.filter((g) => g.minutes > 0 || g.lastPlayed > 0).map((g) => titleKey(g.name)),
  );
  played.delete("");
  return library.filter(
    (g) =>
      g.suggestible && !g.minutes && !g.lastPlayed && g.reviewPct >= limits.reviews &&
      !played.has(titleKey(g.name)),
  );
}

/** The ones that have been in the library for 6 months or more, in no order. */
export function waitingGames(library: LibGame[], now: number, limits = DEFAULT_LIMITS): Waiting[] {
  return unplayed(library, limits)
    .filter((g) => g.added > 0 && now - g.added >= WAITING_DAYS * DAY)
    .map((game) => ({ game, because: null, since: game.added }));
}

/**
 * The played games suggestions follow, most important first: two of the latest
 * for each of the most played, so both count and the latest count for more. Over
 * a real library's play dates, that found as many games the user went on to play
 * as ranking everything by hours did, and what was played lately told the most.
 */
export function favourites(library: LibGame[], now: number): LibGame[] {
  const recent = library
    .filter((g) => g.minutes >= RECENT.minutes && now - g.lastPlayed < RECENT.days * DAY)
    .sort((a, b) => b.lastPlayed - a.lastPlayed)
    .slice(0, RECENT.games);
  const most = library
    .filter((g) => g.minutes >= MOST.minutes)
    .sort((a, b) => b.minutes - a.minutes)
    .slice(0, MOST.games);
  const out = new Set<LibGame>();
  const next = (from: LibGame[]) => {
    let g = from.shift();
    while (g && (!g.tags.length || out.has(g))) g = from.shift();
    if (g) out.add(g);
  };
  while (recent.length || most.length) {
    next(recent);
    next(recent);
    next(most);
  }
  return [...out];
}

/**
 * Never-played games worth suggesting, in the order to suggest them. Each belongs
 * to the favourite it resembles most, which is the reason given for it, and the
 * favourites take turns, so neither the reason nor the kind of game repeats.
 * Within a favourite, better reviews, a likeness to several favourites, Steam's
 * own Play Next list (`playNext`), being installed and being Deck Verified all
 * move a game up. Once the favourites run out, every other game the user has played
 * for a while gets its turn, unless what the favourites gave is already `enough`.
 */
export function homePicks(
  library: LibGame[],
  now: number,
  playNext: number[] = [],
  enough: (picks: Pick[]) => boolean = () => false,
  limits = DEFAULT_LIMITS,
): Pick[] {
  const nextUp = new Set(playNext);
  let left = unplayed(library, limits)
    .filter((g) => g.tags.length > 0)
    .map((game) => ({ game, v: vectorOf(game) }));

  const turns = (seeds: LibGame[]): Pick[] => {
    const groups = seeds.map((g) => ({ g, v: vectorOf(g), picks: [] as (Pick & { rank: number })[] }));
    left = left.filter(({ game, v }) => {
      // The game it resembles most, and how much it resembles the closest four.
      let best = groups[0];
      const top = [0, 0, 0, 0];
      for (const s of groups) {
        const score = likeness(v, s.v);
        if (score <= top[3]) continue;
        if (score > top[0]) best = s;
        top[3] = score;
        top.sort((a, b) => b - a);
      }
      const score = top[0];
      if (!score || score < limits.match) return true;
      const several = (top[0] + top[1] + top[2] + top[3]) / 4;
      best.picks.push({
        game,
        because: best.g,
        playing: now - best.g.lastPlayed < PLAYING_DAYS * DAY,
        score,
        rank:
          (score + several / 2) * (0.6 + (0.4 * game.reviewPct) / 100) *
          (nextUp.has(game.id) ? 1.1 : 1) * (game.installed ? 1.1 : 1) * (game.deckVerified ? 1.05 : 1),
      });
      return false;
    });
    for (const { picks } of groups) picks.sort((a, b) => b.rank - a.rank || a.game.id - b.game.id);
    const out: Pick[] = [];
    for (let i = 0; groups.some((s) => i < s.picks.length); i++) {
      for (const { picks } of groups) if (i < picks.length) out.push(picks[i]);
    }
    return out;
  };

  const first = favourites(library, now);
  const picks = turns(first);
  if (enough(picks)) return picks;
  const rest = library
    .filter((g) => g.minutes >= MOST.minutes && g.tags.length && !first.includes(g))
    .sort((a, b) => b.lastPlayed - a.lastPlayed);
  return [...picks, ...turns(rest)];
}

/**
 * The one to suggest next: the first not `shown` yet. When all have been, the one
 * shown longest ago (`shown` runs from oldest to newest).
 */
export function nextPick<T extends Suggestion>(picks: T[], shown: number[]): T | null {
  const when = new Map(shown.map((id, i) => [id, i]));
  let oldest: T | null = null;
  for (const p of picks) {
    const at = when.get(p.game.id);
    if (at === undefined) return p;
    if (!oldest || at < (when.get(oldest.game.id) as number)) oldest = p;
  }
  return oldest;
}

const CYCLE_MS = 6 * 3_600_000;

/**
 * Time for another suggestion: Steam has started since (`start` is when the
 * running client did), or it has been up for 6 hours. A clock set back counts.
 */
export function pickDue(saved: { at?: number; start?: number }, now: number, start: number): boolean {
  const age = now - (saved.at ?? 0);
  return saved.start !== start || age >= CYCLE_MS || age < 0;
}

/**
 * Steam's home row with `pick` first. A running game leads the row, followed by
 * a 0 that Steam draws as a separator; the pick goes after those.
 */
export function rowWithPick(games: number[], pick: number): number[] {
  if (games[0] === pick) return games;
  const at = games[1] === 0 ? 2 : 0;
  const rest = games.slice(at).filter((id) => id !== pick);
  return [...games.slice(0, at), pick, ...rest];
}
