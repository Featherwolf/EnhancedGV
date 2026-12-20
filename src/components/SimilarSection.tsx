import { useEffect, useState } from "react";
import { DialogButton, Focusable, Navigation } from "@decky/ui";
import { CENTER_ON_FOCUS, FOCUS_SCROLL_MARGIN } from "../focus";
import { storeSimilar } from "../hooks/useSimilar";
import { useTranslation } from "../i18n";
import { coverUrls, tagName } from "../library";
import { openStorePage } from "../nav";
import type { Limits, Match } from "../similarCore";
import { SectionLoading } from "./SkeletonPanel";

const WIDTH = "clamp(96px, 13vh, 176px)";
const HEIGHT = `calc(${WIDTH} * 1.5)`;

// A game's cover, moving on to the next place it may be when one is missing, and to
// the game's name when none has it.
function Cover({ match: { game, store } }: { match: Match }) {
  const [urls] = useState(() => (store ? [store.cover].filter(Boolean) : coverUrls(game.id)));
  const [at, setAt] = useState(0);
  const src = urls[at];
  if (!src) {
    return <div style={{ padding: 8, fontSize: 12, whiteSpace: "normal" }}>{game.name}</div>;
  }
  return (
    <img
      src={src}
      alt={game.name}
      loading="lazy"
      decoding="async"
      onError={() => setAt(at + 1)}
      style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
    />
  );
}

// A row of covers; the line under it says why the focused one is there.
function Row({ matches }: { matches: Match[] }) {
  const { t } = useTranslation();
  const [focused, setFocused] = useState(0);
  const m = matches[Math.min(focused, matches.length - 1)];
  const shared = m.shared.map(tagName).filter(Boolean).slice(0, 4).join(", ");
  const hours = Math.round(m.game.minutes / 60);
  const played = m.store
    ? `${t("similar.reviews", { percent: m.game.reviewPct })} · ${t("similar.notOwned")}`
    : !m.game.minutes
      ? t("similar.neverPlayed")
      : hours
        ? t("similar.hours", { hours })
        : t("similar.underHour");
  return (
    <div>
      <Focusable
        // @ts-ignore Decky flow hint for horizontal gamepad navigation.
        flow-children="row"
        style={{ display: "flex", gap: 10, overflowX: "auto", padding: "3px 3px 8px" }}
      >
        {matches.map((match, i) => (
          <DialogButton
            key={match.game.id}
            {...CENTER_ON_FOCUS}
            onClick={() =>
              match.store
                ? openStorePage(match.game.id)
                : Navigation.Navigate(`/library/app/${match.game.id}`)
            }
            onGamepadFocus={() => setFocused(i)}
            style={{
              ...FOCUS_SCROLL_MARGIN,
              position: "relative",
              width: WIDTH,
              minWidth: WIDTH,
              maxWidth: WIDTH,
              height: HEIGHT,
              padding: 0,
              borderRadius: 6,
              overflow: "hidden",
              flexShrink: 0,
              border: i === focused ? "2px solid #66c0f4" : "2px solid transparent",
            }}
          >
            <Cover match={match} />
            {match.store && (
              <div
                style={{
                  position: "absolute",
                  insetInline: 0,
                  bottom: 0,
                  padding: "3px 4px",
                  background: "rgba(14,20,27,0.88)",
                  color: "#66c0f4",
                  fontSize: 10.5,
                  fontWeight: 700,
                  lineHeight: "13px",
                  textAlign: "center",
                  whiteSpace: "normal",
                }}
              >
                {t("similar.storeBadge")}
              </div>
            )}
          </DialogButton>
        ))}
      </Focusable>
      <div style={{ fontSize: 14, fontWeight: 600 }}>{m.game.name}</div>
      <div style={{ fontSize: 12.5, opacity: 0.7, marginTop: 2 }}>
        {[
          t("similar.match", { percent: Math.round(m.score * 100) }),
          shared && t("similar.shares", { tags: shared }),
          played,
        ].filter(Boolean).join(" · ")}
      </div>
    </div>
  );
}

/**
 * Games like this one, closest first: the library's and, with `store`, ones the user
 * doesn't own. Those are asked for once the section is near the screen, and the row
 * waits for them, so it never rearranges itself under the cursor.
 */
export function SimilarSection({
  matches,
  store,
}: {
  matches: Match[];
  store: { appid: number; steamId: number; family: boolean; limits: Limits } | null;
}) {
  const { t } = useTranslation();
  const [more, setMore] = useState<Match[] | null>(null);
  const { appid, steamId, family } = store ?? {};
  const { match, reviews } = store?.limits ?? { match: 0, reviews: 0 };
  useEffect(() => {
    setMore(null);
    if (!appid || !steamId) return;
    let alive = true;
    void storeSimilar(appid, steamId, !!family, { match, reviews }).then((found) => {
      if (alive) setMore(found);
    });
    return () => {
      alive = false;
    };
  }, [appid, steamId, family, match, reviews]);
  if (store && !more) {
    return (
      <div style={{ minHeight: `calc(${HEIGHT} + 55px)` }}>
        <SectionLoading lines={2} />
      </div>
    );
  }
  const all = [...matches, ...(more ?? [])].sort((a, b) => b.score - a.score);
  if (!all.length) return <div style={{ fontSize: 12.5, opacity: 0.7 }}>{t("similar.none")}</div>;
  return <Row matches={all} />;
}
