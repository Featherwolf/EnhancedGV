# EnhancedGV

***Enhanced Game View**: find your next game in the library you already own.*

<a href="https://ko-fi.com/feather_wolf"><img alt="Support EnhancedGV on Ko-fi" src="https://img.shields.io/badge/Ko--fi-Support%20EnhancedGV-FF5E5B?logo=kofi&logoColor=white"></a>

![Steam's home screen, starting with Two Point Campus and the label: Suggested because you played Cities: Skylines](screenshots/05-home-suggestion.jpg)

You have hundreds of games and nothing to play. You scroll, read a few titles you
bought three sales ago, can't remember what they are, and scroll some more. By the
time something looks right, the evening is over.

EnhancedGV is a [Decky Loader](https://decky.xyz/) plugin for Steam Deck and
SteamOS that helps you get from *"what should I play?"* to playing:

- **Can't decide?** The home screen suggests one game you own but have never
  played, and says why: *"Suggested because you're playing Hades II"*. There's a
  new one each time Steam starts.
- **Forgot you even own it?** Every third suggestion is a random one that has been
  waiting for 6 months or more: *"Suggested: owned since March 2021, never played"*.
- **Forgot what a game is?** Its library page now has the trailer, screenshots,
  description and reviews from the Steam store. You don't have to leave your library
  or look it up on your phone.
- **Liked something and want more of it?** **Similar games** shows what else you own
  that's like it, with the tags they share. It can also show
  [games you don't own](#similar-games-and-how-they-are-matched).
- **Sharing your Deck?** Whoever picks it up can see what each game is before they
  press Play. Each Steam user gets suggestions from their own games and their own
  layout.

Suggestions are worked out on your device and your library isn't sent anywhere. There's
no account to make, and the **Play** button is never covered. All of this is on when you
install it, except games you don't own, and [each part can be turned off](#turning-things-off).

## Screenshots

| | |
|---|---|
| ![Slime Rancher 2's library page, with a short description, review score and Deck rating under the Install button](screenshots/01-game-detail-summary.jpg) | ![A DAVE THE DIVER trailer playing above a strip of screenshots](screenshots/02-media-gallery-trailer.jpg) |
| *What is this game? The short answer sits right below Play or Install.* | *Trailers play in place. A pauses, Y goes fullscreen, X mutes.* |
| ![Farming and life sims from the same library, listed on Stardew Valley's page](screenshots/06-similar-games.jpg) | ![Hollow Knight's review scores, filters and reviews](screenshots/04-reviews.jpg) |
| *Finished Stardew Valley? Here's what you own that's like it, and why.* | *Reviews: all-time, recent and in your language, with filters.* |
| ![The dialog that hides, collapses and reorders each section](screenshots/03-sections-overview.jpg) | ![The Suggestions switches in Quick Access](screenshots/07-quick-access.jpg) |
| *Hide any section, choose which start open, and put them in your order.* | *Suggestions in Quick Access: show another, or turn them off.* |

## Turning things off

Open the **Quick Access menu** (the **⋯** button) and choose **EnhancedGV**:

| To turn off | Do this |
|---|---|
| The suggestion on the home screen | **Suggestions** → switch off **Suggest a game on the home screen** |
| Just this one suggestion | **Suggestions** → **Show another**, or **Don't suggest this game** to keep it out for good |
| **Similar games**, or any other section | **Game page** → **Choose and reorder sections** → set it to **Hidden** |

**Suggestions → Choose what gets suggested** has the rest. There you can add Steam Family
games and [games you don't own](#similar-games-and-how-they-are-matched), which both start
off, and set how close and how well reviewed a game must be.

Changes apply right away, and only for the Steam user who is signed in.

## Similar games, and how they are matched

**Similar games** and the "because you played" suggestions come from the **tags players
give games on Steam**. Two games match when they share enough tags, and the tags at the
top of a game's list count for the most. **Similar games** always shows the shared tags, so
you can see why a game is there.

That makes it a nudge, not a verdict. Tags say what a game is made of, not how it
feels, so a loosely related game will turn up now and then: a cozy delivery game can
bring up a big racing game, because both are about driving around an open world. The
closest matches come first. If a suggestion on the home screen isn't for you, **Don't
suggest this game** keeps it out for good.

**Setting the bar.** **Suggestions → Choose what gets suggested** has two sliders:

- **Minimum match** (50% to start with): how much a game must have in common with the one
  it's suggested for. Raise it for fewer, closer games.
- **Minimum review score** (75% to start with): the share of positive reviews on Steam.
  **Similar games** always shows the games you own, whatever their score.

![The dialog with both switches and both sliders](screenshots/09-what-gets-suggested.jpg)

**Games you don't own.** Turn on **Show games you don't own** in the same place and the
closest and best-reviewed ones join the row, marked **NOT OWNED** and sorted with yours by
how close they are. Every third suggestion on the home screen is one of them too. Press A
on one to see it in the Steam store. They come from Steam's own "more like this" list, and
are matched the same way as the rest.

![Stardew Valley's similar games, with games from the library and games not owned in one row](screenshots/08-games-not-owned.jpg)

## What it adds to the library page

Below the header and the Play button, in the page's own scrolling area:

| Section | Contents |
|---|---|
| **Summary** | What the game is about, its review score and its Steam Deck compatibility |
| **Videos & screenshots** | Trailers that play in place, and screenshots. The D-pad browses, A plays or zooms, Y goes fullscreen, X mutes |
| **About this game** | The full store description, with its images and animated clips |
| **Similar games** | Games in your library like this one, with the tags they share and how long you've played them. Can also show games you don't own |
| **Features & details** | Genres, developer, publisher, release date, platforms, controller support, Metacritic, price, languages |
| **Steam Deck compatibility** | Verified, Playable or Unsupported, with the reviewer's notes |
| **Reviews** | Scores for all time, recent reviews, Steam Deck players and your language, filters (All, Positive, Negative, Steam Deck), and reviews to read in full |
| **Update history** | Recent patch notes and announcements |

Everything works with the gamepad, and store content follows your Steam client's
language.

It works on **non-Steam games** too, by matching them to a Steam store page
automatically. For emulated games with no Steam page at all, it can get details,
cover art and screenshots through
[Hasheous](#metadata-and-artwork-for-emulated--non-steam-games), with no account
needed. Your own free [IGDB credentials](#igdb-credentials-optional) are optional.

## How it works

- **Frontend** (`src/`, TypeScript/React via `@decky/api` + `@decky/ui`):
  on the game page it deliberately **does not patch Steam's render function or
  mutate its render output** — so it coexists cleanly with other library plugins.
  Instead it mounts
  one component in Decky's own tree (`addGlobalComponent`), finds the visible app
  page in the DOM, reads that page's app ID from its React fiber, and
  `createPortal`s `<StorePanel/>` into a host `<div>` placed just below the header
  and above the tab strip — re-providing the page's gamepad-focus node so the
  panel stays controller-navigable. The route patch is read-only. Every step is
  guarded, so a Steam client update degrades to "no panel" rather than crashing.
- **The home screen suggestion** is the one thing that changes what Steam draws: it
  wraps the component behind the home row and hands Steam the same list with the
  suggested game first (`src/homeCard.tsx`). Steam can't draw a game that isn't in the
  library, so for one of those the plugin draws the card and the picture behind it. If
  anything there fails, Steam's own row is shown. Which game to suggest is worked out from
  tags, play time, review scores and the date you got each game, all of which the Steam
  client already has.
- **Getting on screen fast**: opening a game starts the store fetch straight
  away, and a short retry burst injects the host the moment the
  page is laid out (a 2 s heartbeat then just covers tab switches and page
  rebuilds). Store details paint as soon as they land — reviews, update history
  and the Deck report fill in behind a shimmer — and the loading placeholder is
  a real gamepad focus stop, so a D-pad press made before the panel appears
  scrolls into the section instead of skipping past it.
- **Backend** (`main.py`, Python stdlib only): fetches from Steam's store/web
  APIs (bypassing the browser's CORS restrictions), **normalizes and
  allowlist-sanitizes** the HTML/JSON, converts news BBCODE → safe HTML, resolves
  non-Steam games to a store appid by title search, enriches non-Steam matches
  with IGDB artwork (through Hasheous' IGDB proxy with EnhancedGV's app key, or
  straight from IGDB's API when the user saved IGDB credentials; images from
  IGDB's public CDN in display sizes), and caches responses to disk
  (`DECKY_PLUGIN_RUNTIME_DIR`) with per-kind TTLs plus negative caching and
  in-flight de-duplication to stay well under Steam's rate limits. Expired
  entries are served **stale-while-revalidate** — the last known-good copy is
  returned immediately and refreshed in the background — so revisiting a game
  never puts you back on the loading placeholder.

Data sources (no API key required): store **appdetails**, reviews
(**ajaxappreviews**, what the store page itself uses), store **search** (`storesearch`, for
matching non-Steam games), news (**ISteamNews**), the Steam Deck
**compatibility report**, a store page's **tags** (for **Similar games**, when a
non-Steam game matches a Steam game you don't own), and, with **Show games you don't
own** on, the store's **more like this** page and the names, tags, covers and review
scores of the games on it — plus a read-only GitHub Releases check for update
notifications. Per-game matches are stored locally and never leave your device.

## Install on a Steam Deck / SteamOS device

You need [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader)
installed. The zip/dev flows below need Decky **Developer mode** enabled
(**Settings → Developer**).

### Easiest — the prebuilt release

Download **`EnhancedGV.zip`** from the [latest release](https://github.com/Featherwolf/EnhancedGV/releases/latest),
then in Decky choose **Developer → Install Plugin from ZIP** and pick the file.
Restart Steam, open any game in your library, and the store panel appears below
the Play button. From then on, updates install from the plugin's Quick Access
panel with one press (see [Updates](#updates)).

### Option A — copy the folder (dev)

Build first (see below), then copy this whole folder (so `dist/` exists) to the
Deck at:

```
~/homebrew/plugins/EnhancedGV/
```

so it contains at least `plugin.json`, `main.py`, `dist/index.js`, and
`package.json`. Then restart Steam / reload Decky. Example from a PC:

```bash
scp -r "EnhancedGV" deck@<deck-ip>:"/home/deck/homebrew/plugins/EnhancedGV"
```

### Option B — build your own ZIP

Build, then create a zip whose single top-level folder holds the plugin files
(`dist/`, `main.py`, `plugin.json`, `package.json`, `LICENSE`, `README.md`).
Name that folder exactly `EnhancedGV`: Decky keys a plugin's settings folder on
it, so a differently named one starts with empty settings and leaves any saved
IGDB credentials behind in the old folder.

```bash
# bash (Deck / Linux / macOS)
mkdir -p EnhancedGV && cp -r dist main.py plugin.json package.json LICENSE README.md EnhancedGV/
zip -r EnhancedGV.zip EnhancedGV
```

Then **Developer → Install Plugin from ZIP** and pick the file.

## Build

Requires Node 18+ and Python 3. `pnpm` is recommended (it's what Decky uses), but
`npm` works too.

```bash
pnpm install && pnpm build   # or: npm install && npm run build
```

This produces `dist/index.js`. `main.py`, `plugin.json` and `package.json` ship
as-is. (CI builds and attaches `EnhancedGV.zip` to every tagged release.)

## Setup & tips

Everything is controlled from the **Quick Access menu → EnhancedGV** panel. Open a
game first so the game-specific options appear.

### After installing

- **Game page → Choose and reorder sections** — set each section (About this game, Features
  & details, Steam Deck compatibility, Reviews, Update history, Similar games) to
  **Hidden**, **Collapsed** or **Expanded**, and Videos & screenshots to **Hidden** or
  **Shown**. The arrows move a section up or down.
- **Suggestions → Suggest a game on the home screen** (on by default) — starts the
  home row with a well-reviewed game you own but have never played, and says why. Most
  are like a game you've played lately or a lot. Every third one is picked at random from
  the games you've had for 6 months or more. There's a new one each time Steam starts and
  every 6 hours, but never while you're using the home screen. **Show another** moves on
  now, and **Don't suggest this game** keeps that game out.
- **Suggestions → Choose what gets suggested** — for the home screen and **Similar games**:
  - **Include Steam Family games** (off by default) adds games shared with you.
  - **Show games you don't own** (off by default) adds games from the Steam store.
  - **Minimum match** and **Minimum review score** keep out games that are less similar or
    have worse reviews.
  - **Bring back hidden suggestions** undoes every **Don't suggest this game**.
- **Shared device?** The section layout and suggestion settings are separate for each
  Steam user, and suggestions come only from the signed-in user's games. Language,
  updates and IGDB credentials are shared by the whole device.
- **Language** sets the language of EnhancedGV's own menus and labels. Store content
  follows your Steam client's language, and **Troubleshooting → Show diagnostics** shows
  which one was detected.
- **Troubleshooting → Clear cached store data** forces a fresh fetch if anything
  looks stale.

### Updates

When a new release is out, an **Update to vX** button appears at the top of
the panel. Press it, confirm in Decky's own dialog, and the plugin reloads; Steam
needs no restart. Your settings and saved IGDB credentials are kept.

- **Beta channel** also offers test builds of the next release. Betas are
  GitHub pre-releases tagged `vX.Y.Z-beta.N`, where N goes up with each one. The
  stable update check skips them, and they're retired when the `vX.Y.Z` release ships.
- **Install another version** lists every release from 0.20.0 on, stable and
  beta, so you can switch channels or go back to an earlier build.
- **Only this repository's releases are installed.** The plugin downloads the
  release's `EnhancedGV.zip` from GitHub, checks it against the SHA-256 checksum
  GitHub recorded when it was published, and checks that it is an EnhancedGV
  package of that version before Decky sees it. Decky checks the checksum again
  before installing.
- This needs Decky Loader 3.0 or later. With an older loader, or on a device
  that can't verify GitHub's certificate, the panel shows the manual steps
  instead. Versions before 0.21.0-beta.2 don't have the button, so update those
  by hand once.

### Matching non-Steam games

Non-Steam games (emulator shortcuts, Epic/GOG titles added to Steam, etc.) have no
Steam store page of their own, so EnhancedGV finds one for you. The first time you
open one, it searches the Steam store by the game's title and uses the best match
— no action needed — and remembers it so it only happens once.

To check or fix a match, open **Quick Access → EnhancedGV → This game** while
viewing the game:

- **Store page** shows which store page the content comes from, as
  `Title (Year)`, so you can confirm it's the right game.
- **System** (non-Steam games) shows which system EnhancedGV read from the
  shortcut, or *Not detected*. See below.
- **Wrong match?** Press **Change match**, type the correct **App ID** (or paste
  the game's `store.steampowered.com/app/…` URL, or `igdb:ID` / `hasheous:ID` for
  a game Steam doesn't sell), and press **Save match**. Your choice is sticky and
  never gets overwritten automatically.
- **Leave unmatched** removes the match and keeps the game unmatched. Use it to
  hide the store panel for one game.
- **Detect again** discards the current match and runs the title search again.

This works for regular Steam games too — you'll rarely need it, but you can point
any game at a different store page the same way.

### Metadata and artwork for emulated / non-Steam games

Games that have no Steam store page at all (SNES/PS1/etc. ROMs added as individual
shortcuts) fall back to **Hasheous**, a free community game database. Turn on
**Quick Access → EnhancedGV → Non-Steam games → Look up emulated games**. That is
the only setup: no account and no key. It's off by default because it sends the
name of each non-Steam game you open (and, for an emulated game, its system) to
hasheous.org, and a Switch game's name to perfectly-nintendo.com for its update
history. Each game needs its own Steam shortcut with a recognisable name, which
is what Steam ROM Manager makes.

One title is often on many systems, so EnhancedGV also works out which system
each emulated game is for, from its shortcut: the ROM's file type (`.nsp`,
`.sfc`, `.gba`…), the ROM folder EmuDeck, RetroDECK and ES-DE name after the
system (`roms/snes`), or the emulator (Ryujinx, Dolphin, a RetroArch core…).
Only listings on that system are accepted, so a Game Boy ROM gets the Game Boy
game rather than its Color remake, and a Switch game is never shown as a Game
Boy dump, a rom hack or a soundtrack. The shortcut's file paths never leave
the device; only the system's name is sent.

Hasheous matches the shortcut's title to a game, and that half needs no key.
Release builds also carry **EnhancedGV's own Hasheous application key**, which
unlocks Hasheous' IGDB proxy: matched games get IGDB's **cover art, screenshots,
genres, developers and release date**, with nothing to set up. A build without
the key (a local build or a fork) shows the *keyless baseline*: title,
description, genres, developer/publisher, platform and a logo.

> **About the key.** Like any key shipped inside an app, it can be read out of
> the plugin's files. It identifies EnhancedGV to Hasheous, not you, and is sent
> only to hasheous.org, in its own header, never logged and never followed
> across a redirect. It is not in this repository: CI writes it into release
> builds from a repository secret. Hasheous can rotate it at any time.

### IGDB credentials (optional)

Not needed in release builds, where EnhancedGV's Hasheous app answers first for
both artwork and finding games: with the game's system known, it searches IGDB
itself, which finds the modern console games Hasheous' ROM index lacks (Kirby
and the Forgotten Land, Metroid Dread). Your own credentials are only the
fallback. They're used when the app can't search (it searches one system at a
time, so a game whose system isn't detected), finds no exact title, fails, or
doesn't know the game. In a build without the app's key (a local build or a
fork) they're the only way to IGDB. Free and self-serve; about five minutes.
IGDB is owned by Twitch and uses Twitch developer accounts, so the signup
happens there.

*On a computer:*

1. **Create a Twitch account** at <https://twitch.tv> if you don't have one.
2. **Enable two-factor authentication** on it. The developer console refuses to
   register an application without it.
3. **Register an application** at <https://dev.twitch.tv/console/apps> → *Register
   Your Application*. Name it anything. Set **OAuth Redirect URL** to
   `http://localhost` (IGDB doesn't use it, but the form requires one) and set
   **Client Type** to **Confidential** — this is the setting that allows a client
   secret to be generated.
4. **Copy the Client ID**, then press **[New Secret]** and copy the **Client
   Secret**. The secret is shown once.

IGDB is free for non-commercial use and allows 4 requests per second, far above
anything this plugin does.

*Entering them on the Deck:*

1. **Quick Access → EnhancedGV → Non-Steam games** — make sure **Look up emulated
   games** is on.
2. Press **Use my own IGDB account**, paste the **Client ID** and **Client
   Secret**, then press **Save credentials**.
   The secret field is masked, and saving refreshes the panels of games you've
   already opened.
3. **Remove credentials** reverts to the keyless baseline at any time, and
   erases rather than merely forgets: both fields are deleted outright, the
   file's previous contents are overwritten before it is rewritten, the cached
   access token is overwritten and deleted, and IGDB data cached with them is
   dropped (Steam data stays cached). Do this *before* uninstalling if you want the secret off
   the device: Decky removes a plugin's own folder but keeps every plugin's
   settings folder, so the credentials outlive an uninstall (which is also why
   they survive updates).

The plugin exchanges the pair for an access token that lasts about 60 days,
caches it beside its settings, and refreshes it automatically. The secret is sent
only to `id.twitch.tv`, never placed in a URL, and never written to the log or
reported by the diagnostic.

*Checking that it worked:* open a retro game's page, then press **Test artwork
lookup** in the same panel. It reports each stage separately, so a failure tells you
which part broke:

| Row | ✖ means |
| --- | --- |
| Look up emulated games | That switch is off. |
| Credentials saved | One or both fields are empty, and the row names which. Shows as **IGDB access** instead when this build's Hasheous app key is in use. |
| Access token from Twitch | Twitch rejected the pair. Most often the Client Type wasn't **Confidential**, or the secret was regenerated after you saved it. |
| This game is linked to IGDB | Hasheous has no IGDB link for *this* title. Not fatal: the credentials are then tested against a known game, so the rows below still tell you if they work. |
| IGDB game fetched | `401`/`403` = access token or Client ID rejected (with the app key: Hasheous rejected it). `429` = over the rate limit. |
| Screenshots listed | Credentials work, but IGDB has no screenshots for that title. |
| Image address resolved | Screenshots exist but carried no image ID. Worth reporting. |

*Scope and limits:*

- **Steam games are untouched.** This only affects games matched to a non-Steam
  source; a game that genuinely exists on Steam always uses the Steam store page.
- **No trailers.** IGDB supplies YouTube IDs rather than playable video URLs, so the
  video gallery stays Steam-only.
- **Update history for Switch games only.** It comes from perfectly-nintendo.com's
  "all the updates" article for the game: the changes from its three newest
  releases, with a link to the full article. A game the site has no article for,
  and every other system, shows no update history.
- **Per-game shortcuts only.** A single emulator/frontend entry (one RetroDeck or
  ES-DE shortcut covering your whole library) has no per-game page to attach to.
- **Images are fetched in display sizes** (a cover is ~21 KB rather than ~2.7 MB),
  so the gallery doesn't stall on a handheld connection.
- **Credentials are stored locally** in the plugin's own settings file. The secret
  goes only to `id.twitch.tv`, in a form body rather than a URL, and is never
  logged or returned by **Test artwork lookup**.
- **They survive updates, reinstalls and uninstalling the plugin.** The pair and
  the cached access token live in `~/homebrew/settings/EnhancedGV/`, owner-only,
  which Decky never deletes — a plugin update removes only the plugin's own
  folder. That is deliberate: updating shouldn't log you out of IGDB. The flip
  side is that uninstalling does not erase them either, so **Remove credentials**
  (or deleting that folder) is the erase step. They are stored per device and
  shared by every Steam account on it. **Remove credentials** erases every copy
  the plugin can reach, but the overwrite it does on the way out is best effort:
  on a copy-on-write filesystem, or an SSD doing wear levelling, previously
  written blocks may survive it. Regenerating the secret in the Twitch developer
  console is the only revocation that does not depend on the storage layer — do
  that if the Deck changes hands.

## Notes & limits

- **Plays nicely with other plugins.** On the game page, EnhancedGV never patches Steam's
  render function or mutates its render output, so it doesn't corrupt the state of
  other library plugins (TabMaster, PlayTime, etc.). It only reads the page and
  injects from its own Decky-owned tree. The one exception is the home screen
  suggestion, which puts one more game in the list Steam's home row draws (see
  `src/homeCard.tsx`). Turned off, it touches nothing. If another plugin makes Steam
  rebuild the game page (Quick User Switcher 1.0.0 does on every refresh), the store
  panel goes straight back into the rebuilt page instead of blinking out.
- **Steam client fragility (test on-device).** The injection depends on Steam's
  closed-source UI tree, which changes between client updates. The panel anchors
  on the visible `AppDetailsContainer` and reads the game's `AppOverview` from its
  fiber, and bails out safely if the tree shape changes — if a future Steam update
  stops the panel appearing, `src/patchLibraryApp.tsx` is the place to adjust (a
  similar approach to ProtonDB Badges / HLTB for Deck).
- **Trailers play when possible.** The backend offers royalty-free VP9/WebM
  sources first (recent Steam clients dropped in-app H.264 decode) and streams the
  newest, manifest-only trailers via adaptive DASH (AV1). If a clip can't be
  decoded in the embedded browser, its poster frame is shown. Screenshots are
  always reliable.
- **Non-Steam games** are matched to a Steam store page by title automatically,
  and you can correct or clear the match from Quick Access (see
  [Matching non-Steam games](#matching-non-steam-games)).
  Games with no Steam counterpart stay cleanly unmatched.
- **Reviews and Deck compatibility** reflect the *Steam* version of a matched
  non-Steam game.
- **Rate limits.** The store endpoints are unofficial and throttle at roughly
  200 requests per 5 minutes per IP. Caching and de-duplication keep normal use far below
  that.
- **Privacy.** Requests go directly from your device to Steam's public store
  APIs for the game you're viewing, and update checks go to GitHub. What you own and
  play is only read on the device. Looking for games you don't own asks Steam's store
  about one game at a time: the one on the page, or one you play. The games you own are
  taken out afterwards, on the device. Only if you turn on **Look up emulated games** does
  a game's name go to hasheous.org (and to IGDB, if you add your own credentials, and to
  perfectly-nintendo.com for a Switch game's update history). No account is needed, and
  matches are stored locally.

## Troubleshooting — the panel doesn't appear

**On Steam's beta channel (from the 2026-11-19 beta):** Steam rebuilt its
interface with a different toolchain (Vite instead of Webpack), and the page
layout class EnhancedGV uses to find where its panel goes isn't available there.
The panel stays off rather than guessing a spot that could cover the Play
button, and Quick Access shows a notice at the top saying so. Steam's Stable
channel is unaffected; switch to it, and keep Decky Loader updated, until
EnhancedGV supports the new interface.

The store content is injected into Steam's app-details page, whose internal React
tree is closed-source and shifts between client builds. If nothing shows up, open
**Quick Access menu → EnhancedGV** after viewing a game. Under **Troubleshooting**,
**Status** says whether the backend answers; turn on **Show diagnostics** for the
full readout:

- **Backend** — `ok`, or `NOT RESPONDING` (Decky didn't start the Python backend;
  a full Steam restart usually fixes it).
- **Integration** — should read `portal` (the panel was injected into the visible
  page).
- **Nav bridge** — whether gamepad focus is bridged to the panel.
- **Fetch** / **Data (details/reviews/news/deck)** — whether the backend calls
  succeeded.

Further down the same readout are **appid**, **Panel state** (rendered, loading or
hidden), **Sanitizer** and more. The first failing row shows which step broke. Key events
are also mirrored to the Decky console log as `[EnhancedGV]` lines.

## Project layout

```
EnhancedGV/
├── plugin.json              # Decky manifest
├── package.json             # deps + build scripts
├── rollup.config.js         # re-exports @decky/rollup
├── tsconfig.json
├── main.py                  # Python backend: fetch + normalize + sanitize + cache + match
├── decky.pyi                # type stub for `import decky` (editor only)
├── dist/index.js            # built frontend bundle (after a build)
├── screenshots/             # README / store images
└── src/
    ├── index.tsx            # definePlugin: registers the route patch + QAM panel
    ├── refreshPanel.ts      # after an update, swaps the open panel for the new version's
    ├── patchLibraryApp.tsx  # app-page injection (Decky-owned portal, no render-fn patching)
    ├── navBridge.ts         # re-provides Steam's gamepad-focus context to the panel
    ├── earlyNav.ts          # replays a D-pad press made before the panel landed
    ├── sections.ts          # the game page's sections and their order
    ├── library.ts           # reads the library (tags, play time, covers) from the Steam client
    ├── similarCore.ts       # which games are alike, and which to suggest (plain functions)
    ├── homePick.ts          # the home screen's suggestion, and when it changes
    ├── homeCard.tsx         # puts it in Steam's home row (the one render change)
    ├── api.ts               # callable() bindings to main.py
    ├── identity.ts          # reads game identity (Steam vs non-Steam shortcut)
    ├── steamUser.ts         # which Steam account is signed in
    ├── matches.ts           # non-Steam match-change pub/sub
    ├── lang.ts              # Steam-language detection
    ├── dashPlayer.ts        # MSE DASH player for manifest-only trailers
    ├── diag.ts / focus.ts   # diagnostics + gamepad-focus helpers
    ├── types.ts             # shared TS types
    ├── hooks/               # useAppData, useResolvedGame, useSimilar
    └── components/          # StorePanel, MediaGallery, section components, QAM settings, modals
```

## Support EnhancedGV

EnhancedGV is free, open source and built in spare time. If it's useful to you, you can help:

- **[Support it on Ko-fi](https://ko-fi.com/feather_wolf).** Every coffee goes towards more fixes, features and updates.
- **Star the repo**, so other Steam Deck players can find it.
- **Report bugs and ideas** under [Issues](https://github.com/Featherwolf/EnhancedGV/issues).

<a href="https://ko-fi.com/feather_wolf"><img alt="Support EnhancedGV on Ko-fi" src="https://img.shields.io/badge/Ko--fi-Buy%20me%20a%20coffee-FF5E5B?logo=kofi&logoColor=white&style=for-the-badge"></a>

## License

BSD-3-Clause. Not affiliated with Valve. "Steam" and "Steam Deck" are trademarks
of Valve Corporation.
