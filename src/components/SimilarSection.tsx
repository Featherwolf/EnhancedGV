import { useState } from "react";
import { DialogButton, Focusable, Navigation } from "@decky/ui";
import { CENTER_ON_FOCUS, FOCUS_SCROLL_MARGIN } from "../focus";
import { useTranslation } from "../i18n";
import { coverUrls, tagName } from "../library";
import type { LibGame, Match } from "../similarCore";

const WIDTH = "clamp(96px, 13vh, 176px)";

// The library cover, moving on to the next place it may be when one is missing,
// and to the game's name when none has it.
function Cover({ game }: { game: LibGame }) {
  const [urls] = useState(() => coverUrls(game.id));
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

/** A row of library covers; the line under it says why the focused one is there. */
export function SimilarSection({ matches }: { matches: Match[] }) {
  const { t } = useTranslation();
  const [focused, setFocused] = useState(0);
  const m = matches[Math.min(focused, matches.length - 1)];
  const shared = m.shared.map(tagName).filter(Boolean).slice(0, 4).join(", ");
  const hours = Math.round(m.game.minutes / 60);
  const played = !m.game.minutes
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
        {matches.map(({ game }, i) => (
          <DialogButton
            key={game.id}
            {...CENTER_ON_FOCUS}
            onClick={() => Navigation.Navigate(`/library/app/${game.id}`)}
            onGamepadFocus={() => setFocused(i)}
            style={{
              ...FOCUS_SCROLL_MARGIN,
              width: WIDTH,
              minWidth: WIDTH,
              maxWidth: WIDTH,
              height: `calc(${WIDTH} * 1.5)`,
              padding: 0,
              borderRadius: 6,
              overflow: "hidden",
              flexShrink: 0,
              border: i === focused ? "2px solid #66c0f4" : "2px solid transparent",
            }}
          >
            <Cover game={game} />
          </DialogButton>
        ))}
      </Focusable>
      <div style={{ fontSize: 14, fontWeight: 600 }}>{m.game.name}</div>
      <div style={{ fontSize: 12.5, opacity: 0.7, marginTop: 2 }}>
        {shared ? `${t("similar.shares", { tags: shared })} · ${played}` : played}
      </div>
    </div>
  );
}
