// The game page's sections and the order they show in.
import type { SectionToggles } from "./types";

export type SectionKey = keyof SectionToggles;

// The default order.
export const SECTION_KEYS: SectionKey[] = [
  "media", "about", "features", "deck", "reviews", "news", "similar",
];

/**
 * The user's order, made whole: unknown and repeated names are dropped, and a
 * section the saved order has never heard of (added by a later version) goes
 * right after the one it follows by default.
 */
export function sectionOrder(saved: unknown): SectionKey[] {
  const out: SectionKey[] = [];
  for (const k of Array.isArray(saved) ? saved : []) {
    if (SECTION_KEYS.includes(k) && !out.includes(k)) out.push(k);
  }
  SECTION_KEYS.forEach((k, i) => {
    if (!out.includes(k)) out.splice(i ? out.indexOf(SECTION_KEYS[i - 1]) + 1 : 0, 0, k);
  });
  return out;
}

/** `order` with `key` moved one place up (-1) or down (1); unchanged at the ends. */
export function moveSection(order: SectionKey[], key: SectionKey, by: -1 | 1): SectionKey[] {
  const from = order.indexOf(key);
  const to = from + by;
  if (from < 0 || to < 0 || to >= order.length) return order;
  const out = [...order];
  [out[from], out[to]] = [out[to], out[from]];
  return out;
}
