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
  reviewPct: number; // positive reviews, 0 = too few to say
  // Fine as a "play this next" suggestion: not hidden, VR-only or unsupported.
  suggestible: boolean;
}

export interface Match {
  game: LibGame;
  score: number; // 0..1
  shared: number[]; // shared tag ids, most telling first
}

export interface Pick extends Match {
  because: LibGame; // the played game it resembles
}

const MIN_SIMILAR = 0.35;
const MAX_SIMILAR = 12;
const MIN_PICK = 0.5;
const MIN_PICK_REVIEWS = 75;
const MIN_SEED_MINUTES = 120;

type Vec = Map<number, number>;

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

function compare(a: Vec, b: Vec): { score: number; shared: number[] } {
  const shared: [number, number][] = [];
  let score = 0;
  a.forEach((w, t) => {
    const x = w * (b.get(t) ?? 0);
    if (x > 0) {
      score += x;
      shared.push([t, x]);
    }
  });
  shared.sort((p, q) => q[1] - p[1]);
  return { score, shared: shared.map(([t]) => t) };
}

// "Grand Theft Auto V Legacy" and "... V Enhanced" are one game to a player, so
// neither is a suggestion for the other.
const EDITION =
  /\b(the|of|edition|legacy|enhanced|remastered|remaster|definitive|complete|goty|game|year|hd|deluxe|ultimate|directors|cut|anniversary|special)\b/g;
export function sameGame(a: string, b: string): boolean {
  const key = (s: string) =>
    s.toLowerCase().replace(/['’]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").replace(EDITION, " ")
      .replace(/\s+/g, " ").trim();
  const k = key(a);
  return !!k && k === key(b);
}

/** Library games most like one with `tags`, best first. `self` is left out. */
export function similarGames(
  library: LibGame[],
  tags: number[],
  self: { id: number; name: string },
): Match[] {
  if (!tags.length) return [];
  const v = vector(tags);
  return library
    .filter((g) => g.id !== self.id && g.tags.length && !sameGame(g.name, self.name))
    .map((game) => ({ game, ...compare(v, vector(game.tags)) }))
    .filter((m) => m.score >= MIN_SIMILAR)
    .sort((a, b) => b.score - a.score || b.game.reviewPct - a.game.reviewPct)
    .slice(0, MAX_SIMILAR);
}

/**
 * Never-played games worth suggesting, best first, each with the played game it
 * resembles most. Only well-reviewed games close to one the user has put real
 * time into; more time there, better reviews, and a place in Steam's own Play
 * Next list (`playNext`) all move a game up.
 */
export function homePicks(library: LibGame[], playNext: number[] = []): Pick[] {
  const seeds = library
    .filter((g) => g.minutes >= MIN_SEED_MINUTES && g.tags.length)
    .map((g) => ({ g, v: vector(g.tags), love: Math.min(1, Math.log10(g.minutes / 60 + 1) / 1.7) }));
  const boosted = new Set(playNext);
  const picks: (Pick & { rank: number })[] = [];
  for (const game of library) {
    if (!game.suggestible || game.minutes > 0 || game.lastPlayed > 0) continue;
    if (!game.tags.length || game.reviewPct < MIN_PICK_REVIEWS) continue;
    const v = vector(game.tags);
    let best: (Pick & { rank: number }) | null = null;
    for (const { g, v: sv, love } of seeds) {
      const { score, shared } = compare(v, sv);
      if (score < MIN_PICK || sameGame(game.name, g.name)) continue;
      const rank =
        score * (0.6 + 0.4 * love) * (0.6 + (0.4 * game.reviewPct) / 100) *
        (boosted.has(game.id) ? 1.1 : 1);
      if (!best || rank > best.rank) best = { game, because: g, score, shared, rank };
    }
    if (best) picks.push(best);
  }
  return picks.sort((a, b) => b.rank - a.rank || a.game.id - b.game.id);
}

const POOL = 30;

/**
 * The pick for `day` (a running day number), moved on by `skip` presses of
 * "Show another": one of the best POOL, a different one each day.
 */
export function pickForDay(picks: Pick[], day: number, skip: number): Pick | null {
  const n = Math.min(POOL, picks.length);
  return n ? picks[(day + skip) % n] : null;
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
