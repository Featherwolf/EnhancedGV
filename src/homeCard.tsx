// The home screen's suggestion card (on unless the user turns it off).
//
// Steam's home row draws a plain list of app ids. With the card on, the pick's id
// goes first in that list, so Steam draws it like any other game (art, backdrop,
// focus, Play/Install). So that it doesn't pass for a recent game, the row's own
// label slot says it is a suggestion and why, and the row's "Recent Games" heading
// reads "Suggested for you" while the card has focus.
//
// This is the ONE place EnhancedGV changes what Steam renders, so it is fenced:
//
//   * with the card turned off, nothing is looked for or touched;
//   * the row is recognised by the shape of its props, not by class names, and
//     if that shape isn't there Steam's home is left alone;
//   * Steam's elements are copied, never mutated, and any error falls back to
//     exactly what Steam returned;
//   * the game page, where other plugins patch too, is not involved.
import {
  cloneElement, Component, useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState,
} from "react";
import type { CSSProperties, ReactElement, ReactNode } from "react";
import { Focusable } from "@decky/ui";
import { currentPick, cyclePick, homePickOn, onPickChange } from "./homePick";
import { rowWithPick } from "./similarCore";
import type { Pick, Suggestion } from "./similarCore";
import { monthYear, useTranslation } from "./i18n";
import { openStorePage } from "./nav";

type AnyObj = any;

const ORIGINAL = "__enhancedgvOriginal";
const MAX_TRIES = 5;
// How long after the last move someone still counts as using the home screen.
const BUSY_MS = 60_000;

// Steam's component that builds the row, once found and wrapped.
let owner: AnyObj = null;
let tries = 0;
let movedAt = 0;
// The app focused in the row, and who redraws when that changes.
let focused = 0;
const focusListeners = new Set<() => void>();

const isRow = (p: AnyObj): boolean =>
  Array.isArray(p?.games) && "onItemFocus" in p && "showFeaturedItem" in p && !("name" in p);
const isBackdrop = (p: AnyObj): boolean => Array.isArray(p?.games) && "refOnItemFocus" in p;

// Titles without their trademark signs, which only take room here.
const why = (t: ReturnType<typeof useTranslation>["t"], pick: Suggestion): string =>
  pick.because
    ? t(pick.playing ? "home.becausePlaying" : "home.because", {
        name: pick.because.name.replace(/[™®©]/g, ""),
      })
    : t("home.waiting", { since: monthYear(pick.since) });

// How far down its slot the suggestion's art starts: 0 as Steam draws it, but a CSS
// Loader theme can put the title above the art (Art Hero does). Steam's card comes
// right after the banner, and the art is the first thing in it. Layout offsets, so
// a theme's scaling and the tilt of a focused card don't count.
function artTop(banner: HTMLElement): number {
  const slot = banner.offsetParent;
  const card = banner.nextElementSibling as HTMLElement | null;
  const art = card?.firstElementChild as HTMLElement | null | undefined;
  if (!card || !slot) return 0;
  if (art?.offsetParent === slot) return art.offsetTop;
  if (card.offsetParent !== slot) return 0;
  return card.offsetTop + (art?.offsetParent === card ? art.offsetTop : 0);
}

const BANNER_TOP = -2; // from the top of the art, like Steam's "New to library" badge
// The suggestion is often new to the library, and so has that badge in the same
// place, where it lifts with the focused card and shows above the banner. In the
// art, only badges have an id (for screen readers, which still read it) on a box
// around a plain text. This covers just the card after the banner, so it ends when
// the banner goes.
const HIDE_BADGE =
  '[data-enhancedgv="home-reason"] + * > :first-child [id]:has(> div:only-child):not(:has(> * > *)) { display: none }';
// Puts the banner that is showing where the art is now.
let placeBanner: (() => void) | null = null;

function Reason() {
  const { t } = useTranslation();
  const pick = currentPick();
  const ref = useRef<HTMLDivElement | null>(null);
  const id = pick?.game.id;
  useLayoutEffect(() => {
    const el = ref.current;
    const win = el?.ownerDocument.defaultView as (Window & typeof globalThis) | null | undefined;
    if (!el || !win) return;
    const place = () => {
      el.style.top = `${artTop(el) + BANNER_TOP}px`;
    };
    placeBanner = place;
    // It reports once as soon as the card is laid out, before anything is drawn, then
    // whenever the card changes size. A theme that only moves things is picked up by
    // homeCardTick.
    const sizes = new win.ResizeObserver(place);
    sizes.observe(el.nextElementSibling ?? el);
    return () => {
      sizes.disconnect();
      if (placeBanner === place) placeBanner = null;
    };
  }, [id]);
  if (!pick) return null;
  return (
    <div
      ref={ref}
      data-enhancedgv="home-reason"
      style={{
        // On the art's top edge, where Steam puts its "New to library" badge. In
        // the flow it pushed the card down; above the card, the row cuts it off.
        position: "absolute",
        top: BANNER_TOP,
        // Centred on the art: Steam's card is that plus a 12px gap on its right.
        left: "calc(50% - 6px)",
        transform: "translateX(-50%)",
        zIndex: 10,
        // As wide as the text, up to the art less a margin, and never so wide that a
        // wrapped title sits in a mostly empty bar. (Without a width of its own it
        // would wrap at half the card, all the room there is right of `left`.)
        width: "max-content",
        maxWidth: "min(380px, calc(100% - 24px))",
        boxSizing: "border-box",
        padding: "3px 10px",
        background: "#1a9fff",
        boxShadow: "0 2px 6px rgba(0,0,0,0.5)",
      }}
    >
      <div
        style={{
          // Long titles wrap rather than lose their end. The card is wide when it
          // leads the row, but a narrow portrait one behind a running game.
          display: "-webkit-box",
          WebkitBoxOrient: "vertical",
          WebkitLineClamp: 5,
          overflow: "hidden",
          overflowWrap: "anywhere",
          textWrap: "balance",
          textAlign: "center",
          color: "#fff",
          fontSize: 13,
          fontWeight: 700,
          lineHeight: "17px",
        } as CSSProperties}
      >
        {why(t, pick)}
      </div>
      <style>{HIDE_BADGE}</style>
    </div>
  );
}

const inStore = (pick: Suggestion | null): pick is Pick => !!(pick?.because && pick.store);

// What the cards beside ours are built of, read off the page: with the same classes,
// Steam's styles and any theme's treat ours alike.
interface Look {
  card?: string;
  artHeight?: string;
  label?: string;
  labelBox?: string;
  message?: string;
  name?: string;
  status?: string;
}
function lookNearby(ours: HTMLElement): Look {
  const item = ours.closest("[data-id]");
  for (const other of Array.from(item?.parentElement?.children ?? [])) {
    if (other === item) continue;
    const card = other.firstElementChild?.lastElementChild;
    const label = card?.lastElementChild;
    const message = label?.firstElementChild?.firstElementChild;
    if (!card || !message?.firstElementChild) continue;
    return {
      card: card.className.replace(/\bgpfocus\w*/g, ""),
      artHeight: (card.firstElementChild as HTMLElement | null)?.style.height,
      label: label?.className,
      labelBox: label?.firstElementChild?.className,
      message: message.className,
      name: message.firstElementChild.className,
      status: message.lastElementChild?.className,
    };
  }
  return {};
}

// The card of a game the user doesn't own. Steam draws cards from the library, so for
// this one it leaves the slot empty but for our label; the card goes there too.
function StoreCard({ pick, wide }: { pick: Pick; wide: boolean }) {
  const { t } = useTranslation();
  const ref = useRef<HTMLDivElement | null>(null);
  const [look, setLook] = useState<Look>({});
  const [at, setAt] = useState(0);
  useLayoutEffect(() => {
    if (ref.current) setLook(lookNearby(ref.current));
  }, [wide]);
  const { cover = "", header = "" } = pick.store ?? {};
  const src = (wide ? [header, cover] : [cover, header]).filter(Boolean)[at];
  return (
    // Two, as in Steam's: the outer one is styled while focus is inside it, and the
    // inner one is what takes it, so that Steam's frame goes around the art.
    <Focusable
      ref={ref}
      data-enhancedgv="home-store-card"
      className={look.card}
      // Steam's card has a 12px gap on its right.
      style={{ width: "calc(100% - 12px)", height: "100%", position: look.card ? undefined : "relative" }}
    >
      <Focusable
        onActivate={() => openStorePage(pick.game.id)}
        onOKActionDescription={t("home.openStore")}
        style={{ height: look.artHeight || "calc(100% - 52px)", background: "#16202d" }}
      >
        {src ? (
          <img
            src={src}
            alt=""
            onError={() => setAt(at + 1)}
            style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
          />
        ) : (
          <div style={{ padding: 16, fontSize: 18, fontWeight: 700 }}>{pick.game.name}</div>
        )}
      </Focusable>
      <div className={look.label}>
        <div className={look.labelBox}>
          <div className={look.message}>
            <div className={look.name}>{pick.game.name}</div>
            <div className={look.status}>{t("similar.notOwned")}</div>
          </div>
        </div>
      </div>
    </Focusable>
  );
}

// The same for the picture behind the row: laid over Steam's, built of the same classes.
function StoreBackdrop({ hero }: { hero: string }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [look, setLook] = useState<string[]>([]);
  useLayoutEffect(() => {
    const steams = ref.current?.previousElementSibling;
    const holder = steams?.firstElementChild?.firstElementChild;
    const parts = [steams, holder?.parentElement, holder, holder?.querySelector("img")];
    setLook(parts.map((e) => e?.className ?? ""));
  }, []);
  return (
    <div ref={ref} data-enhancedgv="home-store-backdrop" className={look[0]}>
      {look[3] && hero && (
        <div className={look[1]}>
          <div className={look[2]}>
            <img className={look[3]} src={hero} alt="" />
          </div>
        </div>
      )}
    </div>
  );
}

// Steam's backdrop. It shows the focused game, which it looks up in the library, so it
// isn't told about one that isn't there.
function WithBackdrop({ el }: { el: ReactElement<AnyObj> }) {
  const [, redraw] = useReducer((x: number) => x + 1, 0);
  useEffect(() => {
    const off = onPickChange(redraw);
    focusListeners.add(redraw);
    return () => {
      off();
      focusListeners.delete(redraw);
    };
  }, []);
  const steams = useRef<((appid: number) => void) | undefined>(undefined);
  const outer = el.props.refOnItemFocus;
  useEffect(() => {
    if (!outer) return;
    outer.current = (appid: number) => {
      const now = currentPick();
      if (!(inStore(now) && now.game.id === appid)) steams.current?.(appid);
    };
  }, [outer]);
  const pick = currentPick();
  const id = pick?.game.id;
  const sold = inStore(pick);
  const games = useMemo(
    () => (id && !sold ? rowWithPick(el.props.games, id) : el.props.games),
    [el.props.games, id, sold],
  );
  return (
    <>
      {cloneElement(el, { games, refOnItemFocus: steams })}
      {inStore(pick) && focused === id && <StoreBackdrop key={id} hero={pick.store?.hero ?? ""} />}
    </>
  );
}

// Should anything of ours fail while it renders, Steam's own element takes its place.
class Fence extends Component<{ el: ReactElement; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(e: unknown) {
    console.warn("[EnhancedGV] home card:", e);
  }
  render() {
    return this.state.failed ? this.props.el : this.props.children;
  }
}

// Steam's element `el`, the row, with the pick first.
function WithPick({ el }: { el: ReactElement<AnyObj> }) {
  const { t } = useTranslation();
  const [, redraw] = useReducer((x: number) => x + 1, 0);
  // Home is opening: if it's time for another suggestion, have it before drawing.
  useState(() => cyclePick(false));
  useEffect(() => onPickChange(redraw), []);
  const tell = el.props.onItemFocus;
  const onItemFocus = useCallback(
    (appid: number, ...rest: unknown[]) => {
      focused = appid;
      focusListeners.forEach((l) => l());
      return tell?.(appid, ...rest);
    },
    [tell],
  );
  const pick = currentPick();
  const id = pick?.game.id;
  // When the suggestion changes under the cursor, Steam keeps the focused card and
  // swaps the game in it, so nothing says the focused game is another one: the old
  // backdrop and heading would stay.
  const before = useRef(id);
  useEffect(() => {
    const was = before.current;
    before.current = id;
    if (id && was && was !== id && focused === was) onItemFocus(id);
  }, [id, onItemFocus]);
  const games = useMemo(
    () => (id ? rowWithPick(el.props.games, id) : el.props.games),
    [el.props.games, id],
  );
  const props = { ...el.props, games, onItemFocus };
  const Type = el.type as AnyObj;
  // The row's component only passes its props on to Steam's carousel, which has
  // the label slot. Called in place to reach that; anything else is left as is.
  if (typeof Type !== "function" || Type.prototype?.isReactComponent) {
    // No label slot, so nowhere to draw a game Steam can't.
    return inStore(pick) ? cloneElement(el, { onItemFocus }) : cloneElement(el, props);
  }
  const carousel = Type(props);
  if (!pick || !carousel?.props || carousel.props.fnGetLabel) {
    return inStore(pick) && carousel?.props?.games ? cloneElement(carousel, { games: el.props.games }) : carousel;
  }
  const spoken = why(t, pick);
  const wide = games[0] === id && !!el.props.showFeaturedItem;
  const label = inStore(pick) ? (
    <>
      <Reason />
      <StoreCard key={id} pick={pick} wide={wide} />
    </>
  ) : (
    <Reason />
  );
  return cloneElement(carousel, {
    fnGetLabel: (appid: number) =>
      appid === id
        ? { label, strLabelText: inStore(pick) ? `${pick.game.name}. ${spoken}` : spoken }
        : { label: undefined, strLabelText: "" },
  });
}

// The row's heading, "Recent Games" in the client's language: the first thing in
// it is an element holding that text.
const isHeading = (el: AnyObj): boolean =>
  Array.isArray(el?.props?.children) && typeof el.props.children[0]?.props?.children === "string";

function Heading({ el }: { el: ReactElement<AnyObj> }) {
  const { t } = useTranslation();
  const [, redraw] = useReducer((x: number) => x + 1, 0);
  useEffect(() => {
    const off = onPickChange(redraw);
    focusListeners.add(redraw);
    return () => {
      off();
      focusListeners.delete(redraw);
    };
  }, []);
  const id = currentPick()?.game.id;
  if (!id || id !== focused) return el;
  const [text, ...rest] = el.props.children;
  return cloneElement(el, undefined, cloneElement(text, undefined, t("home.heading")), ...rest);
}

// A copy of what Steam's row component returned, with the row and its backdrop
// handed to WithPick; `el` itself when neither is inside.
function adopt(el: AnyObj, depth = 0): AnyObj {
  if (!el?.props || depth > 5) return el;
  const fenced = (key: string, ours: ReactElement) => (
    <Fence key={key} el={el}>{ours}</Fence>
  );
  if (isRow(el.props)) return fenced("enhancedgv-row", <WithPick el={el} />);
  if (isBackdrop(el.props)) return fenced("enhancedgv-backdrop", <WithBackdrop el={el} />);
  const kids = el.props.children;
  const before = Array.isArray(kids) ? kids : [kids];
  const hasRow = before.some((k: AnyObj) => isRow(k?.props));
  const after = before.map((k: AnyObj) =>
    hasRow && isHeading(k)
      ? <Fence key="enhancedgv-heading" el={k}><Heading el={k} /></Fence>
      : adopt(k, depth + 1),
  );
  return after.some((k, i) => k !== before[i]) ? cloneElement(el, undefined, ...after) : el;
}

const fiberOf = (el: AnyObj): AnyObj => {
  const key = el && Object.keys(el).find((k) => k.startsWith("__reactFiber$"));
  return key ? el[key] : null;
};

// The fiber of the row: up from the focused element (home focuses the row when it
// opens), else a bounded search of the whole page.
function findRow(doc: Document, search: boolean): AnyObj {
  for (let f = fiberOf(doc.activeElement), i = 0; f && i < 200; f = f.return, i++) {
    if (isRow(f.memoizedProps)) return f;
  }
  if (!search) return null;
  let root = fiberOf(Array.from(doc.querySelectorAll("div")).find((d) => fiberOf(d)));
  while (root?.return) root = root.return;
  const stack = root ? [root] : [];
  for (let seen = 0; stack.length && seen < 20_000; seen++) {
    const f = stack.pop();
    if (isRow(f.memoizedProps)) return f;
    if (f.sibling) stack.push(f.sibling);
    if (f.child) stack.push(f.child);
  }
  return null;
}

const onHome = (): boolean => /\/library\/home/.test(window.location.pathname);

/** Focus moved somewhere in Steam's UI. */
export function homeCardMoved(doc: Document): void {
  movedAt = Date.now();
  tryHomeCard(doc, false);
}

/** Every couple of seconds, right after a frame: move the suggestion along unless
 *  home is in use, and keep its banner on the art. */
export function homeCardTick(doc: Document): void {
  placeBanner?.();
  cyclePick(onHome() && Date.now() - movedAt < BUSY_MS);
  tryHomeCard(doc, true);
}

// Wrap Steam's home row if the card is on, home is showing and it isn't wrapped
// yet. Cheap when there is nothing to do.
function tryHomeCard(doc: Document, search: boolean): void {
  if (owner || !homePickOn() || !onHome()) return;
  if (search && ++tries > MAX_TRIES) return;
  try {
    let f = findRow(doc, search);
    // Up to the memo() component that renders the row.
    while (f && typeof f.elementType?.type !== "function") f = f.return;
    if (!f) return;
    owner = f.elementType;
    const original = owner[ORIGINAL] ?? owner.type;
    const wrapped = function (this: unknown, ...args: unknown[]) {
      const out = original.apply(this, args);
      try {
        return owner ? adopt(out) : out;
      } catch (e) {
        console.warn("[EnhancedGV] home card:", e);
        return out;
      }
    };
    owner[ORIGINAL] = original;
    owner.type = wrapped;
    // Future visits use `owner.type`. This one is already on screen: point it at
    // the wrapper too, then have it redraw by setting its first state (the last
    // focused app id, only ever compared loosely) to an equal value.
    f.type = wrapped;
    if (f.alternate) f.alternate.type = wrapped;
    const first = f.memoizedState;
    const value = first?.memoizedState;
    if (value === undefined || typeof value === "number") {
      first?.queue?.dispatch?.(value === undefined ? null : String(value));
    }
    console.log("[EnhancedGV] home card: row found");
  } catch (e) {
    console.warn("[EnhancedGV] home card:", e);
  }
}

/** The card was just turned on or off: look for the row again if needed. */
export function retryHomeCard(): void {
  tries = 0;
}

/** Plugin unload: Steam's own component goes back. */
export function stopHomeCard(): void {
  if (owner?.[ORIGINAL]) {
    owner.type = owner[ORIGINAL];
    delete owner[ORIGINAL];
  }
  owner = null;
}
