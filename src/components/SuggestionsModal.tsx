import { useEffect, useRef, useState } from "react";
import { DialogButton, ModalRoot, SliderField, ToggleField } from "@decky/ui";
import { hiddenCount, onPickChange, unhidePicks } from "../homePick";
import { useTranslation } from "../i18n";
import type { TranslationKey } from "../i18n";
import { limitsOf } from "../similarCore";
import type { PluginSettings } from "../types";

// One line for the panel: whose games, what they must have, and how many are kept out.
export function suggestionSummary(
  s: PluginSettings,
  hidden: number,
  t: (k: TranslationKey, vars?: Record<string, string | number>) => string,
): string {
  const { match, reviews } = limitsOf(s);
  return [
    t("suggestions.yours"),
    s.familyGames && t("suggestions.family"),
    s.storeGames && t("suggestions.store"),
    t("suggestions.limits", { match: Math.round(match * 100), reviews }),
    hidden > 0 && t("suggestions.hidden", { count: hidden }),
  ].filter(Boolean).join(" · ");
}

/** Which games Similar games and the home screen may suggest. */
export function SuggestionsModal({
  initial,
  onSave,
  closeModal,
}: {
  initial: PluginSettings;
  onSave: (next: PluginSettings) => void;
  closeModal?: () => void;
}) {
  const { t } = useTranslation();
  const [settings, setLocal] = useState(initial);
  const [hidden, setHidden] = useState(hiddenCount);
  useEffect(() => onPickChange(() => setHidden(hiddenCount())), []);
  // A slider reports every step it passes. Save where it stops, or on closing.
  const unsaved = useRef<PluginSettings | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const flush = useRef(() => {});
  flush.current = () => {
    clearTimeout(timer.current);
    const next = unsaved.current;
    unsaved.current = null;
    if (next) onSave(next);
  };
  useEffect(() => () => flush.current(), []);
  const change = (part: Partial<PluginSettings>) => {
    const next = { ...settings, ...part };
    setLocal(next);
    unsaved.current = next;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => flush.current(), 500);
  };
  const { match, reviews } = limitsOf(settings);
  return (
    <ModalRoot onCancel={closeModal} onEscKeypress={closeModal}>
      <div style={{ fontSize: 17, fontWeight: 700 }}>{t("suggestions.title")}</div>
      <div style={{ fontSize: 12.5, opacity: 0.7, margin: "4px 0 10px" }}>
        {t("suggestions.subtitle")}
      </div>
      <ToggleField
        label={t("settings.familyGames")}
        description={t("settings.familyGamesDesc")}
        checked={!!settings.familyGames}
        onChange={(v: boolean) => change({ familyGames: v })}
      />
      <ToggleField
        label={t("settings.storeGames")}
        description={t("settings.storeGamesDesc")}
        checked={!!settings.storeGames}
        onChange={(v: boolean) => change({ storeGames: v })}
      />
      <SliderField
        label={t("suggestions.minMatch")}
        description={t("suggestions.minMatchDesc")}
        value={Math.round(match * 100)}
        min={30}
        max={80}
        step={5}
        showValue
        valueSuffix="%"
        onChange={(v: number) => change({ minMatch: v })}
      />
      <SliderField
        label={t("suggestions.minReviews")}
        description={t("suggestions.minReviewsDesc")}
        value={reviews}
        min={0}
        max={95}
        step={5}
        showValue
        valueSuffix="%"
        onChange={(v: number) => change({ minReviews: v })}
      />
      {hidden > 0 && (
        <DialogButton style={{ marginTop: 14 }} onClick={unhidePicks}>
          {t("settings.homePickUnhide", { count: hidden })}
        </DialogButton>
      )}
    </ModalRoot>
  );
}
