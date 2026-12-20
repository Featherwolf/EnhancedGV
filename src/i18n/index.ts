// UI localization: the plugin's OWN interface text (settings, section titles,
// empty-state messages), independent of the Steam STORE CONTENT language
// (description/reviews/news), which lang.ts/resolveLanguage already handles.
//
// "auto" (the default) follows the same Steam-locale detection lang.ts uses
// for store content (detectStoreLanguage), so a Brazilian Steam client gets a
// Portuguese plugin UI out of the box; an explicit choice in Settings →
// Language overrides it. English is the hardcoded fallback: any key missing
// from a non-English dictionary, or any dictionary entirely, resolves to the
// English string rather than the raw key.
import { call } from "@decky/api";
import { useEffect, useState } from "react";
import { detectStoreLanguage } from "../lang";
import { en, TranslationKey } from "./en";
import { ptBR } from "./pt-BR";

export type { TranslationKey } from "./en";

export type Language = "en" | "pt-BR";
export type LanguagePreference = "auto" | Language;

const DICTIONARIES: Record<Language, Record<TranslationKey, string>> = {
  en,
  "pt-BR": ptBR,
};

export const LANGUAGE_UPDATED_EVENT = "enhancedgv:ui-language-updated";

function detectSystemLanguage(): Language {
  return detectStoreLanguage() === "brazilian" ? "pt-BR" : "en";
}

function isKnownLanguage(v: unknown): v is Language {
  return v === "en" || v === "pt-BR";
}

let currentLanguage: Language = detectSystemLanguage();
let initialized = false;
const listeners = new Set<() => void>();

async function resolveUiLanguage(): Promise<Language> {
  try {
    const settings = await call<[], { uiLanguage?: LanguagePreference }>("get_settings");
    const pref = settings?.uiLanguage || "auto";
    // A saved preference from a newer build (a language this build doesn't
    // ship a dictionary for) must not become `currentLanguage` as-is: every
    // DICTIONARIES[currentLanguage] lookup below would then be undefined and
    // throw on the very next t() call, breaking the whole UI rather than
    // just that one string.
    if (pref === "auto") return detectSystemLanguage();
    return isKnownLanguage(pref) ? pref : detectSystemLanguage();
  } catch {
    return detectSystemLanguage();
  }
}

async function refreshLanguage() {
  currentLanguage = await resolveUiLanguage();
  listeners.forEach((listener) => listener());
}

function ensureInitialized() {
  if (initialized) return;
  initialized = true;
  refreshLanguage();
  window.addEventListener(LANGUAGE_UPDATED_EVENT, refreshLanguage);
}

/** Plugin unload: without this, each reload left a listener behind. */
export function stopTranslations(): void {
  window.removeEventListener(LANGUAGE_UPDATED_EVENT, refreshLanguage);
  initialized = false;
}

export function getLanguage(): Language {
  return currentLanguage;
}

export function translate(key: TranslationKey, vars?: Record<string, string | number>): string {
  const template = DICTIONARIES[currentLanguage]?.[key] ?? en[key] ?? key;
  if (!vars) return template;
  return Object.entries(vars).reduce(
    (acc, [name, value]) => acc.split(`{${name}}`).join(String(value)),
    template,
  );
}

/** A month and year in the interface's language: "March 2021". */
export function monthYear(seconds: number): string {
  return new Date(seconds * 1000).toLocaleDateString(currentLanguage, { month: "long", year: "numeric" });
}

/**
 * Subscribe to language changes (fired via LANGUAGE_UPDATED_EVENT, dispatched
 * after the user changes the Language setting).
 */
export function subscribeToLanguage(listener: () => void): () => void {
  ensureInitialized();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * React hook giving components a `t()` function that re-renders when the
 * resolved UI language changes (system detection or manual override).
 */
export function useTranslation() {
  const [, forceRender] = useState(0);

  useEffect(() => subscribeToLanguage(() => forceRender((n) => n + 1)), []);

  return { t: translate, language: currentLanguage };
}
