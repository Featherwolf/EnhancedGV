import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { Focusable } from "@decky/ui";
import { useAppData } from "../hooks/useAppData";
import { useResolvedGame } from "../hooks/useResolvedGame";
import { useSimilar } from "../hooks/useSimilar";
import { steamAppidOf, providerLabel } from "../providers";
import { CENTER_ON_FOCUS, FOCUS_SCROLL_MARGIN, focusFirstStop } from "../focus";
import {
  setDiag,
  markStoreRender,
  reportPanelRect,
  markPanelMount,
  markPanelUnmount,
} from "../diag";
import { CollapsibleSection } from "./CollapsibleSection";
import { MediaHero } from "./MediaGallery";
import { SkeletonPanel, SectionLoading } from "./SkeletonPanel";
import { DEFAULT_EXPANDED } from "../types";
import { sectionOrder } from "../sections";
import { DescriptionSection } from "./DescriptionSection";
import { FeaturesSection } from "./FeaturesSection";
import { ReviewsSection } from "./ReviewsSection";
import { NewsSection } from "./NewsSection";
import { SimilarSection } from "./SimilarSection";
import { DeckCompatBadge, DeckCompatDetails, categoryLabel } from "./DeckCompatBadge";
import { useTranslation } from "../i18n";

interface Props {
  appid: number;
  __panelMarker?: string;
  // Which injection slot this instance lives in ("primary" scroll-flow panel vs
  // "fallback" below-tabs panel) — drives the per-slot mount health counters.
  slot?: string;
  // When injected as a replacement for native content (e.g. the Game Info tab),
  // this is rendered while loading or if store data is unavailable, so the slot
  // is never blank.
  fallback?: ReactNode;
}

interface Section {
  id: string;
  title: string;
  subtitle?: string;
  defaultOpen?: boolean;
  node: ReactNode;
}

// Solid, clearly-bounded card. The panel sits at the top of the tab content, and
// an on-device round proved a translucent box with a faint banner reads as empty
// space from a couch — the card must be unmistakably "a thing" in EVERY state.
const CONTAINER_STYLE: CSSProperties = {
  margin: "10px 0 24px",
  padding: "12px 16px",
  borderRadius: 8,
  background: "#10161d",
  border: "1px solid rgba(255,255,255,0.14)",
  boxShadow: "0 2px 10px rgba(0,0,0,0.4)",
};

const HEADER_STYLE: CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  gap: 10,
  marginBottom: 8,
};

// Everything the panel shows BEFORE its content exists (skeleton, "not matched
// yet", "store unavailable") lives inside this, and it is a real focus stop.
// Otherwise the D-pad walks straight from the Play button to the tab strip while
// the panel is still loading — the section is skipped instead of scrolled
// through — and the user never comes back to it once content lands.
function PlaceholderStop({
  onFocusChange,
  children,
}: {
  onFocusChange?: (focused: boolean) => void;
  children: ReactNode;
}) {
  const [focused, setFocused] = useState(false);
  const set = (v: boolean) => {
    setFocused(v);
    onFocusChange?.(v);
  };
  return (
    <Focusable
      {...CENTER_ON_FOCUS}
      // A no-op activate is what makes Valve's nav treat this as a landing spot
      // rather than a pass-through container (same trick as ShortDescCard).
      onActivate={() => {}}
      onFocus={() => set(true)}
      onBlur={() => set(false)}
      style={{
        ...FOCUS_SCROLL_MARGIN,
        borderRadius: 6,
        padding: 2,
        outline: focused ? "2px solid #1a9fff" : "2px solid transparent",
        outlineOffset: 2,
      }}
    >
      {children}
    </Focusable>
  );
}

function StatusBanner({ tone, text }: { tone: "info" | "warn"; text: string }) {
  return (
    <div
      style={{
        margin: "8px 12px",
        padding: "8px 12px",
        borderRadius: 6,
        fontSize: 13,
        background: tone === "warn" ? "rgba(193,91,88,0.35)" : "rgba(102,192,244,0.25)",
        borderLeft: `3px solid ${tone === "warn" ? "#c15b58" : "#66c0f4"}`,
      }}
    >
      {text}
    </div>
  );
}

// Store-blue "what's this game about" card. Made a FOCUS STOP (onActivate +
// CENTER_ON_FOCUS) so the D-pad lands on it and scrolls it into view — as a
// plain div it was skipped between the hero and the sections and could never be
// centered/read on a gamepad.
function ShortDescCard({ text }: { text: string }) {
  const { t } = useTranslation();
  const [focused, setFocused] = useState(false);
  return (
    <Focusable
      {...CENTER_ON_FOCUS}
      onActivate={() => {}}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      style={{
        ...FOCUS_SCROLL_MARGIN,
        margin: "2px 0 12px",
        padding: "10px 14px",
        borderLeft: "3px solid #66c0f4",
        borderRadius: "0 6px 6px 0",
        background: focused
          ? "linear-gradient(90deg, rgba(102,192,244,0.22), rgba(102,192,244,0.05))"
          : "linear-gradient(90deg, rgba(102,192,244,0.12), rgba(102,192,244,0.02))",
        boxShadow: focused ? "inset 0 0 0 1px #66c0f4" : "inset 0 0 0 1px transparent",
        outline: "none",
      }}
    >
      <div
        style={{
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: 1.4,
          textTransform: "uppercase",
          color: "#66c0f4",
          marginBottom: 4,
        }}
      >
        {t("store.whatsThisAbout")}
      </div>
      <div style={{ fontSize: 14.5, lineHeight: 1.55 }}>{text}</div>
    </Focusable>
  );
}

export function StorePanel({ appid, slot = "primary", fallback }: Props) {
  const { t } = useTranslation();
  markStoreRender(); // synchronous render probe (see diag.ts)
  // Resolve the (possibly non-Steam) game to the store appid to fetch. For a
  // Steam game this is the appid itself; for a non-Steam shortcut it's the
  // matched store appid (or null while resolving / if unidentified).
  const resolved = useResolvedGame(appid);
  const fetchRef = resolved.ref;
  const { data, settings, loading, error } = useAppData(fetchRef);
  // Steam appid backing this panel (for the reviews chip-filter fetch only) — null
  // for a non-Steam provider, whose reviews section is {ok:false} and never fetches.
  const steamAppid = steamAppidOf(fetchRef);
  const similar = useSimilar(appid, fetchRef, settings.sections.similar, !!settings.familyGames);
  const rootRef = useRef<HTMLDivElement | null>(null);

  // True while the panel has no store content yet (resolving / loading /
  // unmatched / unavailable) and is therefore showing its placeholder stop.
  const hasContent = !!(data && data.appdetails?.ok);
  // Mirrors the three early-return branches below exactly.
  const showsPlaceholder = resolved.status === "resolving" || loading || !hasContent;
  // When content replaces the placeholder the user is standing on, the focused
  // node disappears — Valve's nav would drop the cursor out of the panel and
  // scroll the page back up. Hand focus to the panel's first real stop instead.
  const placeholderFocused = useRef(false);
  const wasPlaceholder = useRef(showsPlaceholder);
  useEffect(() => {
    if (wasPlaceholder.current && !showsPlaceholder && placeholderFocused.current) {
      placeholderFocused.current = false;
      const raf = requestAnimationFrame(() => focusFirstStop(rootRef.current));
      wasPlaceholder.current = showsPlaceholder;
      return () => cancelAnimationFrame(raf);
    }
    wasPlaceholder.current = showsPlaceholder;
    return;
  }, [showsPlaceholder]);

  // Mount health: lets the patcher detect "injection succeeded once but the
  // committed tree lost the panel" and re-arm the fallback ladder. Keyed by
  // slot+appid (each StorePanel instance element is keyed `slot:appid`, so
  // these are fixed for the instance's lifetime).
  useEffect(() => {
    markPanelMount(slot, appid);
    return () => markPanelUnmount(slot, appid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Layout probe: measure where our node actually landed (0-height vs off-screen
  // vs covered vs hidden). Several delayed re-measures because the page-enter /
  // tab transition can keep the subtree display:none well past the first frame —
  // and if data never arrives there is no later re-render to try again from.
  useLayoutEffect(() => {
    const measure = () => reportPanelRect(rootRef.current);
    measure();
    const timers: ReturnType<typeof setTimeout>[] = [];
    const raf = requestAnimationFrame(() => {
      measure();
      for (const ms of [400, 1200, 3000]) timers.push(setTimeout(measure, ms));
    });
    return () => {
      cancelAnimationFrame(raf);
      timers.forEach(clearTimeout);
    };
  });

  // Report the data/render outcome to the Quick Access diagnostics readout so a
  // backend/network failure is visible on-device without reading logs.
  useEffect(() => {
    if (resolved.status === "resolving") {
      setDiag({ panelState: "loading", panelError: null });
      return;
    }
    if (resolved.status === "unmatched") {
      setDiag({ panelState: "hidden", panelError: resolved.reason ?? "not identified" });
      return;
    }
    const hidden = !!(error || !data || !data.appdetails?.ok);
    setDiag({
      panelState: loading ? "loading" : hidden ? "hidden" : "rendered",
      panelError:
        error ??
        (data && !data.appdetails?.ok
          ? (data.appdetails as { error?: string })?.error ?? "appdetails not ok"
          : null),
      dataOk: data
        ? {
            appdetails: !!data.appdetails?.ok,
            reviews: !!data.reviews?.ok,
            news: !!data.news?.ok,
            deck: !!data.deck?.ok,
          }
        : null,
    });
  }, [appid, resolved.status, resolved.reason, loading, error, data]);

  // Same visible card chrome for the loading / unavailable states as for the
  // loaded panel, so the panel is unmistakably present the moment it mounts.
  const chromeHeader = (
    <div style={HEADER_STYLE}>
      <div style={{ fontSize: 17, fontWeight: 700 }}>{t("store.title")}</div>
      <div style={{ fontSize: 12, opacity: 0.5 }}>EnhancedGV</div>
    </div>
  );

  if (resolved.status === "resolving" || loading) {
    // Animated store-shaped skeleton (user preference: fill the space with a
    // placeholder rather than popping in). It approximates the loaded layout so
    // content replaces it in place. Also covers the brief "matching a non-Steam
    // game by title" window.
    return (
      <Focusable ref={rootRef} style={CONTAINER_STYLE}>
        {chromeHeader}
        <PlaceholderStop onFocusChange={(f) => (placeholderFocused.current = f)}>
          <SkeletonPanel sections={settings.sections} order={sectionOrder(settings.sectionOrder)} />
        </PlaceholderStop>
        {fallback}
      </Focusable>
    );
  }

  // "Clear (leave blank)" in Quick Access: the user asked for no panel on this
  // game, so show none rather than the "isn't matched yet" banner.
  if (resolved.status === "unmatched" && resolved.reason === "cleared") return null;

  if (resolved.status === "unmatched") {
    // A non-Steam game with no Steam store match (auto-search missed, or it's not
    // on Steam). Managed entirely from the QAM — no in-page matcher.
    return (
      <Focusable ref={rootRef} style={CONTAINER_STYLE}>
        {chromeHeader}
        <PlaceholderStop onFocusChange={(f) => (placeholderFocused.current = f)}>
          <StatusBanner
            tone="info"
            text={t("store.notMatchedYet")}
          />
        </PlaceholderStop>
        {fallback}
      </Focusable>
    );
  }

  if (!hasContent) {
    // Store data unavailable (non-Steam shortcut / region-locked / fetch error).
    // Show the native content as a fallback, but make it clear EnhancedGV IS
    // active and why there's no store content, rather than looking unchanged.
    const why =
      (data && !data.appdetails?.ok
        ? (data.appdetails as { error?: string })?.error
        : error) || t("store.noStoreData");
    return (
      <Focusable ref={rootRef} style={CONTAINER_STYLE}>
        {chromeHeader}
        <PlaceholderStop onFocusChange={(f) => (placeholderFocused.current = f)}>
          <StatusBanner tone="warn" text={t("store.unavailable", { why })} />
        </PlaceholderStop>
        {fallback}
      </Focusable>
    );
  }

  const d = data.appdetails;
  const sec = settings.sections;
  // First paint: store details are real, the rest is still in flight. Those
  // sections show a shimmer rather than their empty state, and their subtitle
  // (review count, news count, Deck rating) fills in when the data lands.
  const pending = !!data.partial;
  // get_all failed after the store details painted: these sections never
  // arrived, which is not the same as the game having none. (The cause is in
  // Quick Access → Advanced.)
  const failed = error ? (
    <div style={{ opacity: 0.6, fontSize: 13 }}>{t("store.sectionFailed")}</div>
  ) : null;
  // Non-Steam content is worth attributing: the panel otherwise looks like a
  // Steam store page, and which database supplied it changes what to expect
  // (no reviews, no Deck rating, and artwork only when IGDB enrichment ran).
  const provider = fetchRef?.provider ?? "steam";
  // "+ IGDB" is for artwork IGDB added to another source's listing; a game
  // matched straight to IGDB is just "via IGDB".
  const sourceNote =
    provider === "steam"
      ? ""
      : d.igdb_enriched && provider !== "igdb"
      ? t("store.viaProviderIgdb", { provider: providerLabel(provider) })
      : t("store.viaProvider", { provider: providerLabel(provider) });
  const expanded = { ...DEFAULT_EXPANDED, ...settings.expanded };
  const reviewSummary = data.reviews?.ok ? data.reviews.summary.desc : "";

  // Build the enabled sections. Media is NOT a collapsible section — it renders
  // big and front-and-center as the store-style hero right under the header.
  // Which sections start expanded is a user setting.
  const sections: Section[] = [];
  if (sec.about)
    sections.push({
      id: "about",
      title: t("store.sectionAbout"),
      defaultOpen: expanded.about,
      node: (
        <DescriptionSection aboutHtml={d.about_html} short={d.short_description} />
      ),
    });
  if (sec.features)
    sections.push({
      id: "features",
      title: t("store.sectionFeatures"),
      defaultOpen: expanded.features,
      node: <FeaturesSection d={d} />,
    });
  if (sec.deck)
    sections.push({
      id: "deck",
      title: t("store.sectionDeck"),
      subtitle: data.deck?.ok
        ? categoryLabel(data.deck.category ?? 0, t, data.deck.label)
        : pending
          ? "…"
          : undefined,
      defaultOpen: expanded.deck,
      node: pending ? <SectionLoading lines={2} /> : failed ?? <DeckCompatDetails deck={data.deck} />,
    });
  if (sec.reviews)
    sections.push({
      id: "reviews",
      title: t("store.sectionReviews"),
      subtitle: data.reviews?.ok
        ? data.reviews.summary.total_reviews.toLocaleString()
        : pending
          ? "…"
          : undefined,
      defaultOpen: expanded.reviews,
      node: pending ? (
        <SectionLoading lines={4} />
      ) : failed ? (
        failed
      ) : (
        <ReviewsSection
          reviews={data.reviews}
          appid={steamAppid ?? appid}
          settings={settings}
        />
      ),
    });
  if (sec.news)
    sections.push({
      id: "news",
      title: t("store.sectionNews"),
      subtitle: data.news?.ok ? `${data.news.items.length}` : pending ? "…" : undefined,
      defaultOpen: expanded.news,
      node: pending ? <SectionLoading lines={3} /> : failed ?? <NewsSection news={data.news} />,
    });
  // Left out when the library has nothing alike, rather than an empty section.
  if (sec.similar && similar?.length)
    sections.push({
      id: "similar",
      title: t("store.sectionSimilar"),
      subtitle: `${similar.length}`,
      defaultOpen: expanded.similar,
      node: <SimilarSection matches={similar} />,
    });

  const header = (
    <div style={HEADER_STYLE}>
      <div style={{ fontSize: 17, fontWeight: 700 }}>{t("store.title")}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        {reviewSummary && (
          <span style={{ fontSize: 12.5, opacity: 0.85 }}>{reviewSummary}</span>
        )}
        {sourceNote && (
          <span style={{ fontSize: 12, opacity: 0.6 }}>{sourceNote}</span>
        )}
        {data.deck?.ok && <DeckCompatBadge deck={data.deck} />}
      </div>
    </div>
  );

  // Store-blue accent card so the game summary reads as a deliberate feature,
  // not stray text (user request: stylish, "what's this game about" header).
  const shortDesc = d.short_description ? (
    <ShortDescCard text={d.short_description} />
  ) : null;

  // Defensive on purpose: this is injected into Steam's own UI, so a
  // provider payload missing a list must render an empty section, not take
  // the whole client down with it.
  const hasMedia = (d.movies?.length ?? 0) > 0 || (d.screenshots?.length ?? 0) > 0;

  // The hero keeps its own look wherever the user puts it.
  const media = !sec.media ? null : hasMedia ? (
    <div key="media" style={{ margin: "2px 0 10px" }}>
      <MediaHero movies={d.movies} screenshots={d.screenshots} />
    </div>
  ) : d.header_image ? (
    // No trailers/screenshots (e.g. a non-Steam / Hasheous card) — show the
    // header art/logo so the card isn't imageless.
    <div key="media" style={{ margin: "2px 0 10px", textAlign: "center" }}>
      <img
        src={d.header_image}
        alt={d.name}
        style={{
          maxWidth: "100%",
          maxHeight: "clamp(120px, 22vh, 320px)",
          objectFit: "contain",
          borderRadius: 6,
        }}
      />
    </div>
  ) : null;

  return (
    <Focusable ref={rootRef} style={CONTAINER_STYLE}>
      {header}
      {shortDesc}
      {sectionOrder(settings.sectionOrder).map((key) => {
        if (key === "media") return media;
        const s = sections.find((x) => x.id === key);
        return (
          s && (
            <CollapsibleSection
              key={s.id}
              title={s.title}
              subtitle={s.subtitle}
              defaultOpen={s.defaultOpen}
            >
              {s.node}
            </CollapsibleSection>
          )
        );
      })}
    </Focusable>
  );
}

