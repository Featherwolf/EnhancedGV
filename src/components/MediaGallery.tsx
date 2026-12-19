import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { Focusable, DialogButton, GamepadButton } from "@decky/ui";
import type { GamepadEvent } from "@decky/ui";
import { FaPlay, FaVolumeMute } from "react-icons/fa";
import { setVideoNote } from "../diag";
import { FOCUS_SCROLL_MARGIN, CENTER_ON_FOCUS } from "../focus";
import { playDashInto } from "../dashPlayer";
import type { Movie, Screenshot } from "../types";
import { useTranslation } from "../i18n";

interface Props {
  movies: Movie[];
  screenshots: Screenshot[];
}

type Item =
  | { kind: "movie"; id: string; movie: Movie; thumb: string; label: string }
  | { kind: "shot"; id: string; shot: Screenshot; thumb: string; label?: string };

const SHOT_DWELL_MS = 5000; // like the store page: screenshots dwell then advance


// Size relative to the VIEWPORT so the hero scales across resolutions (Deck
// 800p, 1080p handhelds, 4K TV) instead of being a fixed pixel block tuned for
// one screen. clamp keeps it sane at the extremes; contain (not cover) so
// trailers letterbox instead of cropping, and it stays short enough that
// "About this game" is visible below it.
const HERO_MEDIA_STYLE: CSSProperties = {
  width: "100%",
  aspectRatio: "16 / 9",
  maxHeight: "clamp(190px, 34vh, 620px)",
  objectFit: "contain",
  display: "block",
  background: "#000",
};

// "Fullscreen" is an in-page layer filling Big Picture's screen, never the
// browser's own fullscreen (Element.requestFullscreen). Leaving that took Big
// Picture's window out of fullscreen too, on Windows and on Linux desktops
// alike, and it stayed a normal window until Steam restarted (#16). Where the
// browser has the Popover API, the layer is drawn in the top layer, as the
// native fullscreen element was, so nothing on Steam's page can clip it or
// draw over it; otherwise it is a fixed layer above the page. The explicit
// size, margin, border and colours replace a popover's default small, centred
// box.
const FULLSCREEN_LAYER_STYLE: CSSProperties = {
  position: "fixed",
  inset: 0,
  width: "100%",
  height: "100%",
  margin: 0,
  padding: 0,
  border: "none",
  overflow: "hidden",
  zIndex: 10000,
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  background: "#000",
  color: "#fff",
};

// Big store-style hero: shows the current item large, autoplays trailers muted,
// and carousels through everything (video: on ended; screenshot: after a dwell).
// Thumbnails select directly; inline controls handle mute and fullscreen — no
// popup players.
export function MediaHero({ movies, screenshots }: Props) {
  const { t } = useTranslation();
  const items = useMemo<Item[]>(
    () => [
      ...(movies ?? []).map<Item>((m) => ({
        kind: "movie",
        id: `mov-${m.id}`,
        movie: m,
        thumb: m.thumb,
        label: m.name,
      })),
      ...(screenshots ?? []).map<Item>((s) => ({
        kind: "shot",
        id: `ss-${s.id}`,
        shot: s,
        thumb: s.thumb,
      })),
    ],
    [movies, screenshots]
  );

  const [idx, setIdx] = useState(0);
  // Movies whose progressive sources failed (Steam derives them; some 404) fall
  // back to their poster image + dwell timer, keeping the carousel moving.
  const [videoFailed, setVideoFailed] = useState<Record<string, boolean>>({});
  // Manual source ladder: a single `src` set directly is deterministic in CEF —
  // <source>-children resource selection raced our play() kicks (AbortError,
  // ready stuck at 1 on-device even though the CDN serves 206 ranges fine).
  const [srcIdx, setSrcIdx] = useState(0);
  const [muted, setMuted] = useState(true);
  // The autoplay effect reads this instead of depending on `muted`: toggling
  // mute with X re-ran it, and its play() restarted a trailer paused with A.
  const mutedRef = useRef(muted);
  mutedRef.current = muted;
  const [fullscreen, setFullscreen] = useState(false);
  const [heroFocused, setHeroFocused] = useState(false);
  // Steam keeps left-behind pages mounted but hidden, and the user scrolls the
  // hero off-screen; either way the video must stop downloading/decoding.
  const [visible, setVisible] = useState(true);
  const stripRef = useRef<HTMLDivElement | null>(null);
  const stripMoved = useRef(false);
  const rootDivRef = useRef<HTMLDivElement | null>(null);
  const heroBoxRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const count = items.length;
  const advance = useCallback(() => {
    if (count > 0) setIdx((i) => (i + 1) % count);
  }, [count]);
  const [playing, setPlaying] = useState(true);

  // Carousel recovery for "trailer ended while fullscreen": we intentionally
  // don't auto-advance in fullscreen, but the deferred advance must fire on
  // exit or the whole carousel freezes on the final frame.
  const endedWhileFsRef = useRef(false);
  const onVideoEnded = useCallback(() => {
    if (count <= 1) return; // single item loops via the loop attribute
    if (fullscreen) endedWhileFsRef.current = true;
    else advance();
  }, [count, fullscreen, advance]);
  useEffect(() => {
    if (!fullscreen && endedWhileFsRef.current) {
      endedWhileFsRef.current = false;
      if (count > 1) advance();
    }
  }, [fullscreen, count, advance]);

  // EXPLICIT user selection gives a previously-failed trailer a fresh chance
  // (transient network hiccups shouldn't condemn an item for the whole visit);
  // auto-advance paths do NOT retry, so a dead trailer can't churn the network
  // on every carousel lap.
  const selectManually = useCallback(
    (i: number) => {
      const target = items[i];
      if (target && target.kind === "movie") {
        setVideoFailed((f) => {
          if (!f[target.id]) return f;
          const n = { ...f };
          delete n[target.id];
          return n;
        });
      }
      setIdx(i);
    },
    [items]
  );

  const cur = items[Math.min(idx, Math.max(count - 1, 0))];
  const curIsPlayableVideo = cur?.kind === "movie" && !videoFailed[cur.id];

  // Streaming mode (per item): Steam's newest trailers are manifest-only —
  // when the progressive ladder exhausts (or never existed), play the DASH
  // manifest via the built-in MSE streamer instead of failing to poster.
  const [streamFor, setStreamFor] = useState<Record<string, boolean>>({});
  const streamHandleRef = useRef<{ stop(): void } | null>(null);
  const curDash = cur?.kind === "movie" ? cur.movie.dash : null;
  const curStreaming = !!(cur && streamFor[cur.id] && curDash && !videoFailed[cur.id]);

  const markCurFailed = useCallback(() => {
    const id = cur?.id;
    if (!id) return;
    setVideoFailed((f) => (f[id] ? f : { ...f, [id]: true }));
  }, [cur?.id]);

  const escalate = useCallback(() => {
    // Ladder exhausted: stream if we have a manifest, otherwise poster.
    const id = cur?.id;
    if (!id) return;
    if (curDash) {
      setStreamFor((s) => (s[id] ? s : { ...s, [id]: true }));
    } else {
      markCurFailed();
    }
  }, [cur?.id, curDash, markCurFailed]);

  // Restart the source ladder whenever the carousel moves to another item; a
  // trailer with no progressive sources at all goes straight to streaming.
  useEffect(() => {
    setSrcIdx(0);
    if (
      cur?.kind === "movie" &&
      cur.movie.sources.length === 0 &&
      cur.movie.dash &&
      !videoFailed[cur.id]
    ) {
      setStreamFor((s) => (s[cur.id] ? s : { ...s, [cur.id]: true }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cur?.id]);

  const curSources = cur?.kind === "movie" ? cur.movie.sources : [];
  const curSrc = curSources[srcIdx];
  const onVideoError = useCallback(() => {
    if (curStreaming) {
      setVideoNote(`stream element error (${cur?.id})`);
      markCurFailed();
      return;
    }
    const v = videoRef.current;
    const next = srcIdx + 1;
    if (next < curSources.length) {
      setVideoNote(
        `source ${srcIdx} failed (err=${v?.error?.code ?? "-"}), trying ${next}/${curSources.length}`
      );
      setSrcIdx(next);
    } else {
      setVideoNote(`all ${curSources.length} sources failed (${cur?.id}); escalating`);
      escalate();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [srcIdx, curSources.length, cur?.id, curStreaming, escalate, markCurFailed]);

  // Drive the MSE streamer for the current item while visible.
  useEffect(() => {
    if (!curStreaming || !visible || !curDash) return;
    const v = videoRef.current;
    if (!v) return;
    let cancelled = false;
    playDashInto(v, curDash)
      .then((h) => {
        if (cancelled) h.stop();
        else streamHandleRef.current = h;
      })
      .catch((e) => {
        if (!cancelled) {
          setVideoNote(`stream setup failed: ${String(e)}`);
          markCurFailed();
        }
      });
    return () => {
      cancelled = true;
      streamHandleRef.current?.stop();
      streamHandleRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [curStreaming, curDash, visible, cur?.id]);

  // The trailer plays only while the hero is on screen. The browser says when that
  // changes: measuring it here made Steam lay out the whole page on the spot, just
  // as the panel went in and every 2 seconds after. Off screen has to last a moment,
  // so a page rebuild that takes the panel out and puts it back doesn't stop it.
  // Fullscreen (out of the page's flow) always counts as visible, unless the page
  // itself was left: then fullscreen ends, so it doesn't come back with the page or
  // keep taking Esc from Steam meanwhile.
  useEffect(() => {
    const el = rootDivRef.current;
    const win = el?.ownerDocument.defaultView as (Window & typeof globalThis) | null | undefined;
    if (!el || !win) return;
    if (fullscreen) {
      setVisible(true);
      const iv = setInterval(() => {
        if (el.offsetParent == null) setFullscreen(false);
      }, 1000);
      return () => clearInterval(iv);
    }
    let leaving: ReturnType<typeof setTimeout> | undefined;
    const io = new win.IntersectionObserver((entries) => {
      clearTimeout(leaving);
      if (entries[entries.length - 1].isIntersecting) setVisible(true);
      else leaving = setTimeout(() => setVisible(false), 500);
    });
    io.observe(el);
    return () => {
      clearTimeout(leaving);
      io.disconnect();
    };
  }, [fullscreen]);

  // Autoplay hardening: CEF/React ordering can leave a muted autoplay video
  // paused; kick it explicitly whenever the current video (re)mounts, and
  // report exactly why playback fails (policy vs source) to the QAM.
  // AbortError is BENIGN (a newer load interrupted the play() — observed
  // on-device as net=2/ready=0, i.e. still downloading): retry, don't fail.
  useEffect(() => {
    if (!curIsPlayableVideo || !visible) return;
    const v = videoRef.current;
    if (!v) return;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let disposed = false;
    const kick = (attempt: number) => {
      // Never touch a detached/replaced element (unmount or carousel move mid-
      // retry would otherwise resurrect a background-decoding <video>).
      if (disposed || videoRef.current !== v || !v.isConnected) return;
      v.muted = mutedRef.current;
      (v as HTMLVideoElement & { defaultMuted?: boolean }).defaultMuted = mutedRef.current;
      const p = v.play();
      if (p && typeof p.then === "function") {
        p.then(() => {
          if (!disposed) setVideoNote(`playing (${cur?.id})`);
        }).catch((e: unknown) => {
          if (disposed) return;
          const name = (e as { name?: string })?.name ?? String(e);
          setVideoNote(
            `play() rejected: ${name} (net=${v.networkState} ready=${v.readyState}, try ${attempt})`
          );
          if (attempt < 4) retry = setTimeout(() => kick(attempt + 1), 1500);
        });
      }
    };
    kick(1);
    return () => {
      disposed = true;
      if (retry) clearTimeout(retry);
    };
  }, [cur?.id, srcIdx, curIsPlayableVideo, visible]);

  // Dwell/advance is for STILLS only (screenshots + failed videos). A playing
  // video is NEVER advanced past by a timer — it moves on solely via 'ended'
  // (user requirement); dead sources are handled by the stall backstop.
  useEffect(() => {
    if (!cur || count < 2 || !visible || fullscreen) return;
    if (curIsPlayableVideo) return;
    const t = setTimeout(advance, SHOT_DWELL_MS);
    return () => clearTimeout(t);
  }, [cur, count, curIsPlayableVideo, advance, visible, fullscreen]);

  // Stall backstop: demote genuinely dead sources to poster + dwell — but be
  // PATIENT with slow ones. On-device the max-quality trailers buffered so
  // slowly over WiFi that a 10s readyState check condemned every video
  // (net=2 means the browser is still actively downloading — never fail that
  // before the long deadline).
  useEffect(() => {
    if (!curIsPlayableVideo || !visible) return;
    const fail = (v: HTMLVideoElement | null, at: string) => {
      setVideoNote(
        v
          ? `stalled@${at}: net=${v.networkState} ready=${v.readyState} err=${v.error?.code ?? "-"} (${cur?.id})`
          : `stalled@${at}: no element (${cur?.id})`
      );
      markCurFailed();
    };
    const t1 = setTimeout(() => {
      const v = videoRef.current;
      if (!v) return fail(v, "12s");
      if (v.readyState >= 2) return; // has data — fine
      if (v.networkState !== 2) fail(v, "12s"); // idle/no-source and no data = dead
    }, 12_000);
    const t2 = setTimeout(() => {
      const v = videoRef.current;
      if (!v || v.readyState < 2) fail(v ?? null, "40s"); // even loading has limits
    }, 40_000);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, [cur?.id, srcIdx, curIsPlayableVideo, visible, markCurFailed]);

  // The layer has no browser-provided Esc exit, so give it one. It listens
  // first (capture, on the window) and keeps that Esc from Steam, so the key
  // can't also be taken as Back and leave the game page.
  useEffect(() => {
    if (!fullscreen) return;
    const win = heroBoxRef.current?.ownerDocument?.defaultView;
    if (!win) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      setFullscreen(false);
    };
    win.addEventListener("keydown", onKey, true);
    return () => win.removeEventListener("keydown", onKey, true);
  }, [fullscreen]);

  // Top layer for the fullscreen layer, where the Popover API exists. The
  // attribute is present only while fullscreen, because a popover that isn't
  // showing is display: none. A layout effect, so the switch lands in the same
  // frame as the fullscreen styles.
  useLayoutEffect(() => {
    const box = heroBoxRef.current;
    if (!fullscreen || !box || typeof box.showPopover !== "function") return;
    box.setAttribute("popover", "manual");
    try {
      box.showPopover();
    } catch {
      box.removeAttribute("popover"); // stays the fixed layer
      return;
    }
    return () => {
      try {
        box.hidePopover();
      } catch {
        // Already hidden, e.g. taken off the page.
      }
      box.removeAttribute("popover");
    };
  }, [fullscreen]);

  // Keep the selected thumbnail centered — scrolling ONLY the strip
  // horizontally (scrollIntoView would yank the page's vertical scroll).
  useEffect(() => {
    // Nothing to move while the first is still selected, and finding that out would
    // cost a layout of the whole page just as the panel goes in.
    if (idx !== 0) stripMoved.current = true;
    if (!visible || !stripMoved.current) return;
    const strip = stripRef.current;
    const el = strip?.children?.[idx] as HTMLElement | undefined;
    // The user is browsing the strip with the D-pad: auto-advance must not
    // slide it away from the thumbnail they're on.
    if (strip?.contains(strip.ownerDocument.activeElement)) return;
    if (strip && el && typeof strip.scrollTo === "function") {
      strip.scrollTo({
        left: el.offsetLeft - (strip.clientWidth - el.offsetWidth) / 2,
        behavior: "smooth",
      });
    }
  }, [idx, visible]);

  if (count === 0) {
    return <div style={{ opacity: 0.6, fontSize: 13 }}>{t("media.none")}</div>;
  }

  const toggleFullscreen = () => setFullscreen((f) => !f);
  // B only ever leaves, so it can't undo an Esc that Steam also reads as B.
  const leaveFullscreen = () => setFullscreen(false);

  // Store-page interaction model: A = play/pause on a video, fullscreen on an
  // image; X = mute; Y = fullscreen; D-pad left/right browses media in place.
  const onHeroActivate = () => {
    if (curIsPlayableVideo) {
      const v = videoRef.current;
      if (!v) return;
      if (v.paused) {
        const p = v.play();
        if (p && typeof p.catch === "function") p.catch(() => {});
      } else {
        v.pause();
      }
    } else {
      toggleFullscreen();
    }
  };

  // Valve's handler wrapper (library/20893.js C()) consumes the event unless
  // the callback returns EXACTLY false — returning undefined for UP/DOWN here
  // swallowed them and focus-trapped the hero (observed on-device). Handled
  // directions return true; everything else MUST return false to propagate.
  const onHeroDirection = (evt: GamepadEvent): boolean => {
    const b = evt?.detail?.button;
    if (b === GamepadButton.DIR_LEFT) {
      selectManually((idx - 1 + count) % count);
      return true;
    }
    if (b === GamepadButton.DIR_RIGHT) {
      selectManually((idx + 1) % count);
      return true;
    }
    // Fullscreen: CONSUME up/down so focus can't wander onto page elements that
    // are invisible behind the fullscreen surface (the selection then moves in
    // the dark with no feedback). Left/right browse; B/Y exit.
    if (fullscreen && (b === GamepadButton.DIR_UP || b === GamepadButton.DIR_DOWN)) {
      return true;
    }
    return false;
  };

  return (
    <div ref={rootDivRef} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <Focusable
        {...CENTER_ON_FOCUS}
        onActivate={onHeroActivate}
        onOKButton={onHeroActivate}
        onOKActionDescription={
          curIsPlayableVideo ? (playing ? t("media.pause") : t("media.play")) : t("media.fullscreen")
        }
        onSecondaryButton={curIsPlayableVideo ? () => setMuted((m) => !m) : undefined}
        onSecondaryActionDescription={
          curIsPlayableVideo ? (muted ? t("media.unmute") : t("media.mute")) : undefined
        }
        onOptionsButton={toggleFullscreen}
        onOptionsActionDescription={fullscreen ? t("media.exitFullscreen") : t("media.fullscreen")}
        onCancelButton={fullscreen ? leaveFullscreen : undefined}
        onCancelActionDescription={fullscreen ? t("media.exitFullscreen") : undefined}
        onGamepadDirection={onHeroDirection}
        onGamepadFocus={() => setHeroFocused(true)}
        onGamepadBlur={() => setHeroFocused(false)}
        onFocus={() => setHeroFocused(true)}
        onBlur={() => setHeroFocused(false)}
        style={{
          ...FOCUS_SCROLL_MARGIN,
          position: "relative",
          borderRadius: 8,
          overflow: "hidden",
          // No transition: animated outlines repaint during focus-driven page
          // scrolling and read as judder from the couch.
          outline: heroFocused ? "2px solid #1a9fff" : "2px solid transparent",
          outlineOffset: -2,
        }}
      >
        <div ref={heroBoxRef} style={fullscreen ? FULLSCREEN_LAYER_STYLE : { background: "#000" }}>
          {visible && curIsPlayableVideo && cur.kind === "movie" && (curSrc || curStreaming) ? (
            <video
              key={`${cur.id}:${curStreaming ? "stream" : srcIdx}`}
              ref={videoRef}
              src={curStreaming ? undefined : curSrc}
              preload="auto"
              autoPlay
              muted={muted}
              playsInline
              loop={count === 1}
              poster={cur.thumb}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={onVideoEnded}
              onError={onVideoError}
              style={fullscreen ? { ...HERO_MEDIA_STYLE, maxHeight: "100vh", height: "100%" } : HERO_MEDIA_STYLE}
            />
          ) : (
            <img
              key={cur?.id}
              src={cur?.kind === "shot" ? cur.shot.full : cur?.thumb}
              // The inline hero is about 490 px wide on the Deck's screen, so
              // the 600 px thumbnail (already loaded by the strip) is enough;
              // the 1920 px original is fetched only when the screen needs it
              // (fullscreen, or a docked high-resolution display).
              srcSet={
                cur?.kind === "shot" && cur.shot.thumb && cur.shot.full
                  ? `${cur.shot.thumb} 600w, ${cur.shot.full} 1920w`
                  : undefined
              }
              sizes={fullscreen ? "100vw" : "61vh"}
              style={fullscreen ? { ...HERO_MEDIA_STYLE, maxHeight: "100vh", height: "100%" } : HERO_MEDIA_STYLE}
            />
          )}
          {/* Fullscreen covers Steam's bottom button legend, so show our own
              hint bar up top while fullscreen — otherwise navigation is blind. */}
          {fullscreen && (
            <div
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                right: 0,
                display: "flex",
                justifyContent: "flex-end",
                gap: 18,
                padding: "12px 20px",
                fontSize: 15,
                background: "linear-gradient(rgba(0,0,0,0.65), transparent)",
                pointerEvents: "none",
              }}
            >
              <span>◀ ▶ {t("media.browse")}</span>
              {curIsPlayableVideo && <span>A {t("media.playPause")}</span>}
              {curIsPlayableVideo && <span>X {muted ? t("media.unmute") : t("media.mute")}</span>}
              <span>B {t("media.exit")}</span>
            </div>
          )}
          {/* Store-style overlay: title, position, mute state. Larger while
              fullscreen so the current item and position are readable from the
              couch; button hints otherwise live in Steam's own bottom legend. */}
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              bottom: 0,
              display: "flex",
              alignItems: "center",
              gap: 8,
              padding: fullscreen ? "16px 20px" : "6px 10px",
              fontSize: fullscreen ? 17 : 12,
              background: "linear-gradient(transparent, rgba(0,0,0,0.75))",
              pointerEvents: "none",
            }}
          >
            <span
              style={{
                flex: 1,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {cur?.label ?? ""}
              {cur?.kind === "movie" && videoFailed[cur.id] && (
                <span style={{ opacity: 0.7 }}>{t("media.previewUnavailable")}</span>
              )}
            </span>
            {curIsPlayableVideo && muted && (
              <FaVolumeMute size={fullscreen ? 16 : 12} style={{ opacity: 0.8 }} />
            )}
            {curIsPlayableVideo && !playing && (
              <FaPlay size={fullscreen ? 15 : 11} style={{ opacity: 0.8 }} />
            )}
            <span style={{ opacity: 0.85, flexShrink: 0 }}>
              {fullscreen ? `◀ ${idx + 1} / ${count} ▶` : `${idx + 1} / ${count}`}
            </span>
          </div>
        </div>
      </Focusable>

      <Focusable
        // @ts-ignore Decky flow hint for horizontal gamepad navigation.
        flow-children="row"
        style={{
          display: "flex",
          gap: 8,
          overflowX: "auto",
          padding: "2px 2px 6px",
        }}
        ref={stripRef as AnyRef}
      >
        {items.map((it, i) => (
          <Thumb
            key={it.id}
            src={it.thumb}
            label={it.kind === "movie" ? it.label : undefined}
            isVideo={it.kind === "movie"}
            selected={i === idx}
            onActivate={() => selectManually(i)}
          />
        ))}
      </Focusable>
    </div>
  );
}

type AnyRef = any;

function Thumb({
  src,
  label,
  isVideo,
  selected,
  onActivate,
}: {
  src: string;
  label?: string;
  isVideo?: boolean;
  selected?: boolean;
  onActivate: () => void;
}) {
  return (
    <DialogButton
      {...CENTER_ON_FOCUS}
      onClick={onActivate}
      onOKButton={onActivate}
      style={{
        ...FOCUS_SCROLL_MARGIN,
        // Viewport-relative so thumbnails scale with the display like the hero.
        // Width is set EXPLICITLY (16:9 of the height) — DialogButton flex-grows
        // and ignores aspect-ratio, which stretched the thumbs; pinning
        // width == minWidth == maxWidth keeps a fixed, scaled 16:9 tile.
        width: "clamp(103px, 14.2vh, 192px)",
        minWidth: "clamp(103px, 14.2vh, 192px)",
        maxWidth: "clamp(103px, 14.2vh, 192px)",
        height: "clamp(58px, 8vh, 108px)",
        padding: 0,
        borderRadius: 6,
        overflow: "hidden",
        position: "relative",
        flexShrink: 0,
        border: selected ? "2px solid #66c0f4" : "2px solid transparent",
        opacity: selected ? 1 : 0.75,
      }}
    >
      <img
        src={src}
        loading="lazy"
        decoding="async"
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />
      {isVideo && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: "rgba(0,0,0,0.25)",
          }}
        >
          <FaPlay size={16} style={{ filter: "drop-shadow(0 1px 2px #000)" }} />
        </div>
      )}
      {label && (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 0,
            padding: "2px 6px",
            fontSize: 10,
            // Force white text + dark scrim + shadow so the label stays legible
            // in EVERY state — DialogButton flips inherited text to a dark colour
            // when the thumbnail is selected, which made it unreadable.
            color: "#ffffff",
            background: "linear-gradient(transparent, rgba(0,0,0,0.85))",
            textShadow: "0 1px 2px rgba(0,0,0,0.9)",
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
          }}
        >
          {label}
        </div>
      )}
    </DialogButton>
  );
}
