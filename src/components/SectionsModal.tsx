import { useLayoutEffect, useRef, useState } from "react";
import { DialogButton, Focusable, ModalRoot } from "@decky/ui";
import { FaArrowDown, FaArrowUp } from "react-icons/fa";
import { DEFAULT_EXPANDED } from "../types";
import type { ExpandedToggles, PluginSettings } from "../types";
import { SECTION_KEYS, moveSection, sectionOrder } from "../sections";
import type { SectionKey } from "../sections";
import { useTranslation } from "../i18n";
import type { TranslationKey } from "../i18n";

export type SectionMode = "hidden" | "collapsed" | "expanded";

// Media is the store-style hero: shown or hidden, never a collapsed bar.
const expandable = (key: SectionKey): boolean => key !== "media";

export function sectionMode(s: PluginSettings, key: SectionKey): SectionMode {
  if (!s.sections[key]) return "hidden";
  if (!expandable(key)) return "expanded";
  return (s.expanded ?? DEFAULT_EXPANDED)[key as keyof ExpandedToggles] ? "expanded" : "collapsed";
}

export function withSectionMode(
  s: PluginSettings,
  key: SectionKey,
  mode: SectionMode,
): PluginSettings {
  const next: PluginSettings = { ...s, sections: { ...s.sections, [key]: mode !== "hidden" } };
  // Hiding a section keeps whether it starts expanded, for when it comes back.
  if (expandable(key) && mode !== "hidden") {
    next.expanded = { ...DEFAULT_EXPANDED, ...s.expanded, [key]: mode === "expanded" };
  }
  return next;
}

// One line for the panel: how many sections show, and how many open expanded.
export function sectionSummary(s: PluginSettings, t: (k: TranslationKey, vars?: Record<string, string | number>) => string): string {
  const shown = SECTION_KEYS.filter((k) => s.sections[k]).length;
  const open = SECTION_KEYS.filter((k) => expandable(k) && sectionMode(s, k) === "expanded").length;
  return t("sections.summary", { shown, total: SECTION_KEYS.length, open });
}

function choices(t: (k: TranslationKey) => string): { mode: SectionMode; label: string }[] {
  return [
    { mode: "hidden", label: t("sections.hidden") },
    { mode: "collapsed", label: t("sections.collapsed") },
    { mode: "expanded", label: t("sections.expanded") },
  ];
}

const ARROW_STYLE = { minWidth: 0, width: 34, height: 32, padding: 0, borderRadius: 16 };

export function SectionsModal({
  initial,
  onSave,
  closeModal,
}: {
  initial: PluginSettings;
  onSave: (next: PluginSettings) => void;
  closeModal?: () => void;
}) {
  const { t } = useTranslation();
  const [settings, setLocal] = useState<PluginSettings>(initial);
  const allChoices = choices(t);
  const order = sectionOrder(settings.sectionOrder);

  const save = (next: PluginSettings) => {
    setLocal(next);
    onSave(next);
  };

  // Moving a row re-inserts it in the page, which drops focus. Put it back on the
  // same arrow, or on the other one once the row has reached that end.
  const listRef = useRef<HTMLDivElement | null>(null);
  const moved = useRef<{ key: SectionKey; by: -1 | 1 } | null>(null);
  useLayoutEffect(() => {
    if (!moved.current) return;
    const { key, by } = moved.current;
    moved.current = null;
    const arrow = (dir: number) =>
      listRef.current?.querySelector<HTMLElement>(`[data-move="${key}:${dir}"]:not([disabled])`);
    (arrow(by) ?? arrow(-by))?.focus();
  });
  const move = (key: SectionKey, by: -1 | 1) => {
    moved.current = { key, by };
    save({ ...settings, sectionOrder: moveSection(order, key, by) });
  };

  return (
    <ModalRoot onCancel={closeModal} onEscKeypress={closeModal}>
      <div style={{ fontSize: 17, fontWeight: 700 }}>{t("sections.title")}</div>
      <div style={{ fontSize: 12.5, opacity: 0.7, margin: "4px 0 14px" }}>
        {t("sections.subtitle")}
      </div>
      <Focusable ref={listRef} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {order.map((key, at) => {
          const label = t(`sections.${key}` as TranslationKey);
          const current = sectionMode(settings, key);
          const rowChoices = expandable(key)
            ? allChoices
            : [allChoices[0], { mode: "expanded" as SectionMode, label: t("sections.shown") }];
          return (
            <Focusable
              key={key}
              // @ts-ignore Decky flow hint for gamepad navigation.
              flow-children="horizontal"
              style={{ display: "flex", alignItems: "center", gap: 6 }}
            >
              <div style={{ flex: 1, minWidth: 0, fontSize: 14 }}>{label}</div>
              {([-1, 1] as const).map((by) => (
                <DialogButton
                  key={by}
                  data-move={`${key}:${by}`}
                  aria-label={t(by < 0 ? "sections.moveUp" : "sections.moveDown", { section: label })}
                  disabled={by < 0 ? at === 0 : at === order.length - 1}
                  onClick={() => move(key, by)}
                  style={ARROW_STYLE}
                >
                  {by < 0 ? <FaArrowUp size={12} /> : <FaArrowDown size={12} />}
                </DialogButton>
              ))}
              {rowChoices.map((c, i) => (
                <DialogButton
                  key={c.mode}
                  onClick={() => save(withSectionMode(settings, key, c.mode))}
                  style={{
                    minWidth: 0,
                    // "Shown" spans the Collapsed and Expanded columns.
                    width: !expandable(key) && i === 1 ? 198 : 96,
                    height: 32,
                    padding: "0 8px",
                    fontSize: 12.5,
                    borderRadius: 16,
                    border: current === c.mode ? "2px solid #66c0f4" : "2px solid transparent",
                    opacity: current === c.mode ? 1 : 0.7,
                  }}
                >
                  {c.label}
                </DialogButton>
              ))}
            </Focusable>
          );
        })}
      </Focusable>
    </ModalRoot>
  );
}
