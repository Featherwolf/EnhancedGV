# Changelog

## v0.22.0

This release helps you pick something to play from the games you already own. Similar
games and the home screen suggestion are on from the start, and each can be turned off.

- **Similar games in your library.** A new section on the game page shows games
  you own that are like this one, with the tags they share and how long you've
  played them. Press A to open one. It's worked out on your device from the
  store tags Steam already keeps for your library, so your library isn't sent
  anywhere.
  - Matches come from the tags players give games on Steam, so a loosely related
    game can turn up now and then. The tags they share are always shown.
  - **Choose what gets suggested** in Quick Access sets how close a match must be
    and how good its reviews, here and on the home screen. Each game shows its match.
  - Turn on **Show games you don't own** there, and the closest and best-reviewed
    games from the Steam store join the row, marked "NOT OWNED".
  - To turn it off: Quick Access → EnhancedGV → Game page →
    **Choose and reorder sections** → set Similar games to Hidden.
- **A suggestion on the home screen.** The home row starts with a well-reviewed
  game you own but have never played. It says what it is and why: "Suggested
  because you're playing Hades II".
  - To turn it off: Quick Access → EnhancedGV → Suggestions →
    **Suggest a game on the home screen**. With it off, the plugin leaves Steam's
    home screen alone.
  - It follows what you've played lately and what you've played most, taking
    turns between them. Games that are installed, Deck Verified, or in Steam's own
    Play Next list come up a little sooner.
  - Every third one is picked at random from the games you've had for 6 months or
    more and never played: "Suggested: owned since March 2021, never played".
  - With **Show games you don't own** on, every third one is from the Steam store.
    Press A to see it there.
  - There's a new one each time Steam starts and every 6 hours, but never while
    you're using the home screen. Nothing repeats until everything that fits has
    had a turn. A game you start playing makes way for the next.
  - **Show another** in Quick Access moves on right away. **Don't suggest this game**
    keeps one out for good, and you can bring those back. Games you dismissed
    from Steam's Play Next stay out too.
  - The label stays on the game's art with CSS Loader themes that rearrange the
    home screen, such as Art Hero, and stands in for Steam's "New to library" badge.
- **Put sections in your order.** **Choose and reorder sections** in Quick Access
  now has arrows to move each section up or down, videos and screenshots included.
- **Made for a shared Deck.** Similar games and suggestions come from the library
  and play history of whoever is signed in to Steam. Each Steam user has their own
  section layout, suggestion and settings for both. The layout you have now is
  everyone's starting point. Language, updates and IGDB stay the same for the whole
  device.
- **Steam Family games stay out of both** unless you turn on
  **Include Steam Family games** under **Choose what gets suggested**.
- **Faster and lighter.** The store content is asked for the moment you open a
  game, rather than once its page has finished opening, so it shows up about half
  a second sooner in our tests.
  - Sections further down are built as you get near them, and the plugin no longer
    measures the page while Steam is still drawing it, which caused short freezes.
  - Game pages you've left no longer stay in memory.
  - The download is about a quarter of the size.
- **Every connection checks the server's certificate.** Two rare paths used to skip
  the check: **Test trailer connectivity** in Quick Access retried without it, and a
  device where Python couldn't set up its default security would have loaded store
  content unchecked. Neither sent your IGDB credentials or anything else private. A
  failed check now shows as an error. DeckyHub listed this as "Skips HTTPS checks".
- **Clearer text.** Menus, descriptions and error messages are shorter and use the same
  name for the same thing. The Portuguese now uses Steam's own terms.
- **Fixed:** rows of thumbnails, reviews and covers made Steam log an error each
  time a game page opened.
- **Fixed:** an emulated game could show one of its DLC packs instead, when IGDB's
  search left the game itself out (Super Smash Bros. Ultimate on the Switch). Games
  matched before are checked again the next time you open them. Matches you chose
  yourself stay as they are.
- **Fixed:** updating the plugin could freeze Decky, and every plugin with it, until
  Decky or the device was restarted.
- **Fixed:** after updating from Quick Access, the panel stayed on the old version
  and offered the same update again.

## v0.21.1

- **The store panel holds steady when another plugin rebuilds the game page.**
  Some plugins make Steam rebuild the whole game page every time it refreshes,
  which it does constantly while a game installs or launches. Quick User
  Switcher 1.0.0, the version in the Decky store, is one of them. The panel
  used to vanish with every rebuild and come back up to 2 seconds later, rebuilt
  from scratch. Now it goes straight back into the rebuilt page, so it stays
  put and a playing trailer keeps playing. The flicker in the rest of the page
  comes from that plugin, and its developer has fixed it in Quick User Switcher
  1.1.0.
- **Pressing down as a game page opens no longer skips the store panel.** A
  press made before the panel appeared took the cursor past it to the Activity
  tab, and when the panel landed that tab was pushed far off screen, so the
  next press jumped around. The panel now goes in as soon as the page takes
  input, and a press made just before or as it appears moves the cursor into
  it. Seen in desktop Big Picture, where Decky didn't tell the plugin that a
  game page had opened.
- **A shorter version list.** Install another version now shows the installed
  version, the one before it, and the newest stable and beta. The rest are
  behind Show more versions.

## v0.21.0

- **Artwork for non-Steam games, with no setup.** Games matched through
  Hasheous now get IGDB's cover art, screenshots, genres, developers and
  release dates through EnhancedGV's own Hasheous app. IGDB credentials are now
  optional, and only a fallback: the app answers first.
- **Updates from Quick Access.** When a new version is out, press **Update**
  in Quick Access and confirm in Decky's dialog. The plugin reloads without a
  Steam restart. **Install another version** offers every release from 0.20.0
  on, stable or beta. Each download is checked against the checksum GitHub
  recorded for it before Decky installs anything. Needs Decky Loader 3.0 or
  later.
- **A tidier Quick Access panel.** It's much shorter. Section choices and older
  versions open in their own dialogs. The match editor and IGDB account fold
  away until you need them. Diagnostics sit behind one switch.
- **Portuguese (Brazil) interface.** EnhancedGV's own menus and labels now come
  in Brazilian Portuguese too. They follow your Steam language, or you can pick
  one under **Language** in Quick Access. Store content still follows Steam.
  Contributed by @btd1337.
- **Update history for Switch games.** Non-Steam Switch games now show the
  changes from their three newest releases, from perfectly-nintendo.com, with a
  link to the full article. Contributed by @btd1337.
- **Emulated games matched on the right system.** EnhancedGV now reads which
  system a non-Steam game is for from its shortcut (the ROM's file type, its
  ROM folder or the emulator) and only accepts IGDB and Hasheous listings on
  that system. A Game Boy ROM gets the Game Boy game, not its Color remake, and
  a Switch game is no longer matched to a Game Boy dump, a rom hack or a
  soundtrack. Automatic matches made before are checked again once; ones you
  set yourself are left alone. Quick Access → This game shows the system.
- **Switch games found without an IGDB account.** With the system known,
  EnhancedGV's Hasheous app searches IGDB itself, so games Hasheous' ROM index
  lacks (Kirby and the Forgotten Land, Metroid Dread) are found with no setup.
  A saved IGDB account is now only the fallback, for finding games and for
  their artwork. An edition or add-on found instead of the game itself (Super
  Smash Bros. Ultimate's Special Edition box) leads to the game.
- **Steam's newest beta.** Steam rebuilt its interface in its latest beta, and
  EnhancedGV can't yet find where to place its panel there. Instead of quietly
  showing nothing, Quick Access now says so. Steam's Stable channel is
  unaffected.
- **Fullscreen trailers no longer break Big Picture.** On Windows and Linux
  desktops, leaving a fullscreen trailer or screenshot used to drop Big Picture
  into a normal window until Steam was restarted. Fullscreen media now fills
  Big Picture's screen without touching its window, on every system, the Steam
  Deck included. Y or B leaves fullscreen, and so does Esc.
- **Smaller fixes.** Very long paragraphs in update history scroll with the
  D-pad; Quick Access no longer asks GitHub for updates every time it opens;
  games matched straight to IGDB load with one request instead of two.

## v0.20.0

- **Steam Deck players' score.** The reviews section adds the score from
  people who played mostly on a Steam Deck, which can differ a lot from the
  overall one (No Man's Sky: 94% on Deck, 85% overall). A new **Steam Deck**
  filter shows just their reviews.
- **More on each review:** when it was posted, how many people found it
  helpful, and the reviewer's hours on Deck.
- **Recent Reviews match the store page.** The 30-day score now comes from
  Steam, so a single review is no longer called "Overwhelmingly Positive".
  Scores show the positive share, and All lists the newest reviews like the
  other filters.
- **Update history reads properly.** Paragraphs, lists and images in Steam's
  current patch notes show as written, labels like "[PC]" are no longer
  deleted, long notes scroll with the D-pad, and press articles no longer
  fill the list.
- **Saving or removing IGDB credentials keeps your Steam data.** Both used to
  reload every game from Steam at once. Remove still erases everything fetched
  with the credentials, and now says so if that fails.
- **"Store content unavailable" no longer sticks** after a brief Steam
  hiccup: opening the game again a minute later retries.
- **Non-Steam games with Japanese, Chinese, Korean, Cyrillic or Greek titles**
  no longer get another game's store page. If one already has, use
  **Re-detect** in Quick Access.
- **Clear (leave blank)** now hides the panel, as intended.
- **Smaller fixes.** A slow connection says a section couldn't load instead
  of "No reviews"; a Steam session left running picks up new update notes;
  game descriptions show quotes instead of `&quot;`; Steam Deck notes read as
  sentences and mark which checks passed; muting no longer restarts a paused
  trailer; screenshots load lighter.
- **Hardening.** Update and video links can't be pointed at another site with
  a crafted address, and malformed store text can no longer stall the plugin.

## v0.19.3

> **Hotfix.** The reviews section disappeared from every game, review score
> included. Update and it comes back. Nothing on your end was wrong, and no
> settings are lost.

- **Reviews load again.** Steam stopped answering at the address the plugin
  fetched reviews from, sending every request to the store's front page
  instead, so there was nothing to show. The plugin now uses the same source
  Steam's own store page uses, which returns the same information: the score,
  the counts, and the reviews themselves.
- **Clearer error when Steam moves something.** If Steam answers with a web
  page instead of data, the diagnostics now say so rather than showing a
  cryptic parsing error.

## v0.19.2

> **Hotfix.** Store content stopped loading for many Steam games, showing
> "no store data (success=false)". Update and it comes back within a couple of
> minutes. Nothing on your end was wrong, and no settings are lost.

- **Store content loads again.** Steam's store has been labelling many of its
  replies with a different app's number, often one of the game's DLC, while the
  details inside still describe the right game. The plugin looked the reply up
  under the game's own number, found nothing, and called the game unavailable.
  It now checks which game the details describe instead of trusting the label.
  It has nothing to do with which DLC you own.
- **Clearer error when Steam sends nothing back.** An empty reply now says so
  instead of reporting `success=false`.

## v0.19.1

> **Hotfix.** If you set up IGDB credentials on 0.19.0, changing any other
> setting afterwards silently forgot your Client ID. Update, then paste the
> Client ID in once more — leave the Secret field empty, the saved one is kept.

- **Saving another setting no longer forgets your IGDB Client ID.** The panel
  was writing back the empty id it had loaded with, which dropped IGDB to the
  keyless baseline and hid the **Remove credentials** button. An empty id now
  means "leave it alone", exactly as an empty secret already did.
- **Remove credentials now erases rather than blanks.** Both fields are deleted
  outright, the old settings contents and the cached access token are
  overwritten before removal, and store data cached while IGDB was in use is
  dropped. The overwrite is best effort — on an SSD doing wear levelling the old
  blocks can survive it — so regenerating the secret at dev.twitch.tv is still
  the only complete revocation. The button now also appears whenever *either*
  half is stored, so a device left holding a secret with no id can clear it.
- **Credentials survive updates, reinstalls and uninstalling the plugin.** They
  live in Decky's settings folder, which a plugin update never touches, so
  updating doesn't log you out of IGDB. Uninstalling doesn't erase them either:
  press **Remove credentials** first if you want the secret off the device.

## v0.19.0

- **Metadata for emulated / non-Steam games (experimental, off by default).** When
  a non-Steam game has no Steam store page, EnhancedGV can now pull a description,
  details and artwork from **Hasheous** — a free, keyless community game database.
  Turn it on in Quick Access → EnhancedGV → *Non-Steam games (experimental)*.
  - It only kicks in for games that have their own entry in your Steam library
    (e.g. ROMs added as individual shortcuts via Steam ROM Manager). A single
    emulator/frontend shortcut (one ES-DE/RetroDeck entry for your whole library)
    has no per-game page to attach to.
  - Steam always wins when a game genuinely exists on Steam (you get the full store
    page); Hasheous is only used as a fallback for titles Steam doesn't have.
  - Reviews, Steam Deck compatibility and update history are Steam-only, so those
    sections simply don't appear for a non-Steam game.
  - This is the keyless baseline (title, description, genres, developer/publisher,
    platform, logo). No account, no key, nothing to sign up for.
- **Optional artwork upgrade for those games (free IGDB credentials).** Add IGDB
  credentials in the same panel and those games also get proper **cover art,
  screenshots, genres and developers** — so the media gallery works for a SNES ROM
  the same way it does for a Steam game. Setup is below; it takes a few minutes and
  costs nothing.
  - Entirely optional; with no credentials you get the keyless baseline unchanged.
  - **IGDB is queried directly** rather than through Hasheous' metadata proxy. That
    proxy needs a client API key issued per registered application, and only
    Hasheous admins can create one — three exist service-wide. IGDB's own API is
    free and self-serve, so anyone can turn this on.
  - One expanded request per game returns the cover, screenshots, genres and
    companies together.
  - The access token is minted from your credentials, cached for its ~60-day life
    and refreshed automatically. The secret travels in a form body, never a URL,
    is stored on the device only, and is never logged or shown by the diagnostic.
  - Images load in display sizes rather than originals (a cover is ~21 KB instead
    of ~2.7 MB), so the gallery doesn't stall on a handheld connection.
  - The panel header notes where non-Steam content came from ("via Hasheous + IGDB").
- **Better matching, and a manual override for when it still gets it wrong.**
  Hasheous indexes ROM *dumps* rather than releases, which works well for retro
  ROMs and badly for modern console games — Breath of the Wild appears only as a
  Wii U entry with no ROM attached, and a search for Metroid Dread returned Game
  Boy Color and amiibo entries that outranked the real game. Three changes:
  - Wrong-platform entries no longer win. Candidates with no ROM are skipped (they
    could never resolve anyway), rom hacks, bootlegs, soundtracks and amiibo
    entries rank last, and the game's own platform is preferred when known.
  - **With IGDB credentials set, IGDB is asked first** (after Steam), and Hasheous
    only as a backstop. IGDB indexes games, so it answers with the actual release.
    Without credentials IGDB cannot answer at all, so Hasheous is used alone.
  - **You can point any game at any listing yourself**, using the field that was
    already there: Quick Access → EnhancedGV → *Store data source*. A bare number
    or Steam URL still means Steam, exactly as before; type `igdb:1103` or
    `hasheous:6292` to use another source and press **Save ID**. IGDB ids are on
    the game's igdb.com page, and an `igdb.com/games/…` link works too. The choice
    sticks and is never re-detected. **Clear (leave blank)** still hides the panel
    for a game, and **Re-detect automatically** still starts over.
- **Beta channel is back.** Quick Access → EnhancedGV → Updates → *Beta channel
  (test builds)*. Betas are published as GitHub pre-releases instead of private
  drafts, so the toggle can actually see them; stable users are never offered one.
  Each beta cut is numbered (`0.19.0-beta.1`, `.2`, …) and installs under that
  version, so you're offered the next cut and, when it ships, the finished release
  — previously the updater treated a beta and its release as the same version and
  left beta testers stranded.
- **Store content survives a flaky connection.** If a background refresh of cached
  store data fails (offline, rate-limited), the last good copy is kept instead of
  being replaced by the error.
- **The panel appears far sooner on a game page.** It used to wait for a
  once-every-2-seconds re-sync to notice the page had finished laying out, so on
  most page loads it arrived a beat or two after everything else. It now retries
  in a tight burst as soon as Steam renders the page and stops the moment it has
  landed.
- **Store content is fetched the instant the page opens**, in parallel with the
  page transition and the panel's own setup, instead of only after the panel has
  mounted. Plugin settings are read once at startup so they are never on that
  path either.
- **Content appears in two stages instead of all at once.** The description,
  trailers, screenshots and details now paint as soon as they arrive rather than
  waiting for reviews, update history and the Deck report; those sections show a
  small shimmer and fill in a moment later.
- **Revisiting a game is instant.** Cached store data past its refresh window is
  now shown immediately and refreshed in the background, so a game you've opened
  before never sends you back to the loading placeholder.
- **Pressing down before the panel appears no longer skips it.** The placeholder
  is a real selection stop, so the D-pad/stick scrolls into the section instead
  of jumping straight to the tab strip — and if the press lands in the split
  second before the panel is in place, it is replayed into the panel once it is,
  so you end up where the press would have taken you.
- **Focus is no longer lost when content replaces the placeholder** you were
  sitting on — the selection moves to the panel's first item instead of dropping
  out of the panel and scrolling the page back to the top.

### Setting up IGDB artwork (optional, free)

IGDB is owned by Twitch and uses Twitch developer accounts, so setup happens there:

1. Create a **Twitch account** at <https://twitch.tv> if you don't have one.
2. **Enable two-factor authentication** on it. The developer console refuses to
   register an application without it, and this is the step people miss.
3. Go to <https://dev.twitch.tv/console/apps> and press **Register Your
   Application**. Name it anything.
4. Set **OAuth Redirect URL** to `http://localhost`. IGDB never uses it, but the
   form demands a value.
5. Set **Client Type** to **Confidential**. This is the setting that allows a
   secret to exist. Get it wrong and step 7 fails with "Twitch rejected the
   client id/secret pair".
6. Copy the **Client ID**.
7. Press **New Secret** and copy the **Client Secret**. It is shown once.
8. On the Deck, paste both into the EnhancedGV panel and press **Save credentials**.

Free for non-commercial use, limited to 4 requests per second — far above anything
this plugin does. Saving clears cached data so games you already opened refetch
with artwork. **Remove credentials** goes back to the keyless baseline at any time.

If artwork doesn't appear, open a game's page and press **Test artwork lookup**. It
reports each stage separately, so a failure names itself rather than showing an
empty gallery:

| Stage | A ✖ here means |
| --- | --- |
| Non-Steam sources enabled | The toggle is off. |
| Credentials present | One of the two fields is empty. |
| Access token from Twitch | Twitch rejected the pair — usually Client Type was not **Confidential**, or the secret was regenerated after you saved it. |
| This game maps to IGDB | No IGDB link was found for *this* title. Not fatal: the credentials are then tested against a known game, so the rows below still tell you if they work. Set the id by hand with `igdb:…` in *Store data source*. |
| IGDB game fetched | `401`/`403` = token or client id rejected. `429` = over the rate limit. |
| Screenshots listed | Credentials work; IGDB simply has no screenshots for that title. |
| Image address resolved | Screenshots exist but carried no image id. Please report this one. |

**Known limits.** Steam games are untouched by all of the above. No trailers for
non-Steam games, because IGDB supplies YouTube ids rather than playable URLs. A
single emulator or frontend shortcut covering your whole library has no per-game
page to attach to.

### Security

A multi-lens audit ran over the plugin once it started collecting credentials:
65 candidate issues, each reviewed by three independent verifiers. Seventeen were
confirmed and all are fixed in this release.

Three of them were **not** new — they were also present in v0.18.0 and earlier:
the news injection, the URL filter blind spot, and the freeze.

- **The IGDB client secret is no longer readable by other plugins.** `get_settings`
  is an unauthenticated RPC that any code in the Steam UI can call, and it was
  returning the secret in cleartext. It now reports only whether one is stored.
- **The file holding it is no longer world-readable.** It was written `0644` in a
  `0755` directory, next to a token file that was correctly `0600`.
- **Credentials no longer follow redirects.** A redirect from IGDB would have
  re-sent the bearer token and client id to any host, over plain HTTP.
- **Certificate verification is no longer dropped automatically.** On a
  certificate error the plugin used to silently retry unverified, which handed an
  on-path attacker control of every Steam, Hasheous and GitHub response.
- **Update links are pinned to GitHub over https.** A forged release response
  could otherwise choose where the "download the update" link sent you.
- **The trailer diagnostic only speaks https**, so an upstream response cannot
  point it at local files or the local network.
- **Steam news can no longer inject script into the panel.** A link or image URL
  in an announcement could break out of the HTML attribute it was placed in. News
  content now also goes through the same allowlist filter everything else uses.
- **The URL filter no longer has an encoding blind spot.** A single HTML entity
  could hide a `javascript:` scheme from it.
- **A game description can no longer freeze the plugin.** A pathological run of
  whitespace made the on-device HTML parser take tens of seconds; it is now
  linear, and oversized fields are truncated.
- **Plain-text descriptions are rendered as text**, not as HTML.
- **Links open only if they are ordinary web links.** `steam://` and `file://`
  targets from a store or news response are ignored rather than handed to the
  Steam client.
- **Trailer URLs must be Steam's own CDN**, so a tampered store response cannot
  point the player at another host, and a malformed manifest can no longer
  exhaust memory.
- **Matching a non-Steam game is bounded**, so one page open cannot turn into
  thousands of lookups.

## v0.18.0

- **Fixes the remaining crash in co-installed plugins (SDH-PlayTime).** Even after
  EnhancedGV stopped patching Steam's render function, it still re-synced its panel
  from inside Steam's render — inserting/removing its host element and updating state
  while React was mid-render of the shared app-page. That threw DOM errors that
  surfaced through **PlayTime** (which renders on the same page), making its crash
  look like PlayTime's fault. All of that work is now deferred until after Steam
  finishes rendering, so nothing touches the shared page mid-render.
- **Smoother scrolling through long sections.** Holding the D-pad through a long
  section (e.g. "About this game") no longer freezes the view and then jumps to the
  next section — the page now follows the cursor as it moves.
- **Fixes the selection highlight disappearing** on the Play button (and other
  native controls) after scrolling down into the store panel and back up. The
  injected panel was re-syncing itself every 2 seconds and re-registering its
  controls on Steam's shared gamepad-focus tree even when nothing had changed —
  disturbing Steam's focus bookkeeping. It now only re-syncs when something
  actually changed.
- **Fullscreen media navigation is visible now.** While a trailer or screenshot
  is fullscreen, a hint bar shows the controls (◀ ▶ browse, A play/pause,
  X mute, B exit) and the title/position overlay is larger — no more navigating
  blind.
- **Fullscreen locks the selection to the media.** The D-pad can no longer move
  the (invisible) selection onto page elements hidden behind the fullscreen
  view; left/right browse the carousel, B exits.

## v0.17.0

- **Plays nicely with other plugins.** EnhancedGV no longer patches Steam's app-page
  render function or touches its render output. Earlier builds turned the page's
  child element into an array, which crashed **SDH-PlayTime** (it reads that same
  render output) and destabilised **TabMaster** with extra re-render pressure. The
  panel is now injected entirely from EnhancedGV's own component in Decky's tree:
  it finds the visible app page in the DOM, reads that page's app ID from its React
  fiber, and portals the panel in — re-providing the page's gamepad-focus node so
  it stays controller-navigable. No shared Steam React internals are patched.
- **Sharper scaling across displays.** Trailers, screenshots, thumbnails and
  description images now size relative to the screen (Steam Deck 800p, 1080p
  handhelds, 4K TV) instead of a fixed pixel size tuned for a single display.
- **The "What's this game about?" summary is now selectable.** It's a D-pad focus
  stop, so it scrolls into view and can be read on a gamepad — previously the
  cursor skipped over it between the media and the sections.
- **Update panel** now clearly shows the new version, a download/install call to
  action, and an **Open the release page** button.
- **View patch notes (this version)** button in QAM → Updates opens the current
  version's changelog in a popup (CHANGELOG is now bundled with the plugin).

## v0.16.1

- **Fixes special characters** (ampersands, quotes, apostrophes) showing as raw
  codes like `&amp;` / `&#39;` / `&quot;` in About / Features / Update history.
  The HTML sanitizer that runs on the Deck was double-escaping entities that
  Steam had already encoded; it now decodes them first, so `Rock &amp; Roll`
  reads as *Rock & Roll* everywhere. (Angle brackets stay neutralized — no
  security change.)
- **Trailer connectivity test now works for matched non-Steam games.** It was
  probing the non-Steam shortcut's id (no store data); it now uses the matched
  Steam store appid, so it reports the real trailers.
- **Separate Clear and Re-detect** in QAM → Store data source: **Clear (leave
  blank)** erases the match and keeps the game unmatched (won't auto-match again),
  while **Re-detect automatically** re-runs the title search.

## v0.16.0

- **Non-Steam games now get store content too.** When you open a non-Steam game
  (an emulator shortcut, an Epic/GOG title added to Steam, etc.), the plugin
  searches the Steam store by the game's title and auto-matches the best result,
  behind the scenes. The match is remembered so it's only looked up once.
- **Every game's Steam App ID is shown and editable** in Quick Access →
  EnhancedGV → **Store data source**, alongside the matched **Title (Year)** so
  you can confirm the right store page loaded. If a match is wrong, type the
  correct App ID (or paste a `store.steampowered.com/app/…` URL) and save — your
  choice is sticky and never overwritten automatically. **Clear / re-detect**
  wipes it and re-runs auto-matching.
- Matches are stored locally (`matches.json`) and survive updates. A non-Steam
  game with no Steam counterpart stays cleanly "not identified" instead of
  erroring.

## v0.15.0

- **Follows your Steam language.** Store content (description, reviews, news) now
  loads in the language your Steam client is set to, instead of always English.
  The language and store region are detected from Steam's `LocalizationManager`
  (falling back to the client locale) and mapped to the store API using Steam's
  own language table, so e.g. a French client gets French descriptions and a
  Brazilian client gets Brazilian Portuguese. Detection is fully automatic; QAM →
  Status shows a **Store language** row so the detected value is visible.

## v0.14.0

- **Animated graphics and videos now show in the description.** Steam embeds
  autoplaying muted `<video>` clips in "About this game" — for some games (e.g.
  *Thank Goodness You're Here!*) the *entire* description is these clips, so the
  old sanitizer (which dropped every `<video>`) left the section blank, which read
  as "invisible text." `<video>`/`<source>` are now allowed through (safely — no
  event handlers or script URLs), kicked into playing, and paused when scrolled
  off-screen to save battery.
- **Description images now render even without AVIF support.** Steam serves images
  as AVIF, which the Deck client may not decode. Each `<img>` is now a `<picture>`
  offering the AVIF plus an automatic PNG/JPG fallback (the CDN's original), so
  images appear on any client — AVIF-capable ones still get the smaller file.
- **Reviews are now selectable and expandable.** Each review in the list is a
  D-pad focus stop; press **A** to open the full review in a popup you can scroll.
  The list keeps its 5-line preview.
- Set the LICENSE/package author to the `Featherwolf` pseudonym for consistency.

## v0.13.5

- **Actually restores description formatting on the device.** The real cause was
  found: the Decky/SteamOS Python runtime does not provide `html.parser`, so the
  sanitizer was silently falling back to a path that stripped *every* tag, turning
  each store description into a wall of plain text — the v0.13.4 style fix lived in
  the html.parser path that never ran on the handheld. The sanitizer no longer
  depends on `html.parser`: an allowlist tokenizer preserves formatting (line
  breaks, images, lists, safe inline styles) on any runtime. It runs the same
  URL/style/attribute filtering as before and was verified against real store HTML
  and a battery of XSS/overlay payloads (event handlers, `javascript:`/`data:`
  URLs, entity- and tab-obfuscated scripts, `url()`/`position:fixed` overlays) —
  all neutralized, formatting intact.
- Added a **Sanitizer** row to QAM → Advanced diagnostics (engine, whether
  html.parser is present, a live tag self-test, and the Python version) so the
  active path is verifiable on-device instead of guessed.

## v0.13.4

- **Restores description formatting** (images, centering, sizing) that the
  security sanitizer had been stripping. The sanitizer now keeps a safe subset of
  inline styles (text-align, spacing, sizing) and image width/height attributes,
  while still blocking anything executable or tracking-related (event handlers,
  javascript:/data: URLs, url()/position overlays). Cached data refreshes on load.

## v0.13.3

- **Actually fixes the two v0.13.2 issues** (both were real bugs, found by
  analysis):
  - *Streaming trailers*: the cache version wasn't bumped when the stream URL
    field was added, so cached games never received it and streaming could never
    start. Bumped — cached data auto-refreshes on load, no manual clear needed.
  - *Details scrolling*: the content blocks lacked an activation handler, so
    Steam's navigation didn't treat them as focus stops and the D-pad skipped
    right past them. Fixed — the D-pad now steps through About/Features and the
    page scrolls to follow.

## v0.13.2

- **Details scroll on the game page with the D-pad** — no more needing the QAM
  store view. About and Features are now focusable content blocks: press down and
  focus steps through them while the page scrolls to follow (the same mechanism
  the rest of the panel uses). This replaces the fixed-height box, which couldn't
  scroll here because Steam's navigation claimed the D-pad press to move focus and
  right-stick scrolling isn't available in this region.
- **Streaming trailers more robust**: the AV1 stream player now tolerates Steam's
  long-form codec strings (some clients only accept the short form) and reports
  the exact reason in the Video diagnostic if a stream can't play. If a
  manifest-only trailer (e.g. Denshattack's Launch Trailer) still shows a poster,
  press *Clear cached store data* once so the backend re-fetches the stream URL.

## v0.13.1

- **Fixes the backend failing to start in v0.13.0** ("Backend: NOT RESPONDING").
  v0.13.0's new HTML sanitizer imported html.parser at module load; if that ever
  fails on Decky's Python, the whole backend died and every feature hung. The
  import and sanitizer are now fully guarded — the backend always starts, falling
  back to a plain-text description strip if html.parser is unavailable.
- Faster failure surfacing: settings call times out in 6s (was 45s) so a genuinely
  dead backend shows an error quickly instead of an endless placeholder.

## v0.13.0

- **Built-in trailer streaming**: Steam's newest trailers ship only as streaming
  manifests (no downloadable files) — these now play via a lightweight built-in
  AV1 streamer instead of showing just a poster.
- **Security hardening**: replaced the HTML sanitizer with an allowlist parser,
  closing XSS bypasses in game descriptions/news (event handlers, javascript:/
  data: URLs, svg/iframe payloads).
- **Settings persistence fixed**: "Expanded by default" choices are no longer
  reset on Steam restart, and rapid toggles can't be reverted by a slow save.
- **Battery/stability**: diagnostics stop polling when the plugin menu is closed;
  a background trailer can no longer keep decoding invisibly; the carousel
  recovers after a fullscreen trailer ends; review filters can't stick on
  "Loading"; per-game caches are capped; disabling/reloading the plugin fully
  tears down its on-screen panels and timers.

## v0.12.2

- **Fixed About/Features being cut off with no way in** (v0.12.1 regression:
  the scroll box never registered as a focus stop). The box is now reliably
  focusable — **D-pad scrolls the text, A expands/collapses the whole section
  in place** as a guaranteed fallback, with a hint line showing the controls.
- Known limitation identified: some of the very newest trailers (e.g.
  Denshattack's Launch Trailer) exist only as streaming manifests on Steam's
  CDN — no direct video files at all. They show their poster for now; proper
  playback for these needs a streaming player, under consideration.

## v0.12.1

- **Gamepad-scrollable section bodies**: About and Features & details now live in
  their own scroll boxes — focus one with the D-pad and UP/DOWN scroll the text
  itself; at the top/bottom edge the same press moves focus onward. Long
  descriptions are fully readable with the D-pad alone (this replaces the old
  "Read more" clamp). A subtle bottom fade hints when there's more to scroll.

## v0.12.0

- **Self-updater removed** (user decision): with it goes the `_root` privilege —
  the backend runs unprivileged again, the most conservative security posture.
  The *Updates* section still checks GitHub and shows release notes; installing
  a new version is via Decky → Developer → Install Plugin from ZIP.

## v0.11.9

- **Center-on-focus landing**: the hero, thumbnails, Read more/Show less, section
  headers, chips and update-history entries now take direct control of their
  focus landing via Steam's own scroll-handler hook — focused items are centered
  in the viewport, which structurally cannot leave them clipped at an edge.
- **Removed the pointless "Recent" review chip** (the list is already the ~30
  most recent reviews).
- **Privileged-updater hardening**: the update download now requires verified
  TLS and only accepts this repo's release URLs — tightening the `_root`
  surface to the minimum.

## v0.11.8

- **Trailers fixed via VP9-first sources**: the on-device connectivity test
  proved the network fetches trailers at full speed while the player rejects
  every mp4 with `NotSupportedError` — pointing at a Steam client update
  dropping H.264 decode. Steam's CDN hosts royalty-free **VP9 WebM** variants of
  every modern trailer (and plain WebM for classics); the source ladder now
  prefers those, with mp4 kept as fallback. New **Codecs** row in the plugin
  panel shows exactly what this client can decode (h264/vp9/av1).

## v0.11.7

- **In-plugin updates actually work now**: the update failed with "Decky's folder
  is not writable" because plugin backends run unprivileged by default. The
  plugin now declares Decky's `_root` flag so the updater can write the plugin
  folder. Requires ONE more install via zip (flags apply at install); after
  that, the Update button is fully functional. Also removed the `debug` flag.

## v0.11.6

- **Trailer connectivity self-test**: new button in the plugin panel — fetches
  the first chunk of the current game's trailer candidates *from the device
  itself* and reports status/size/speed per URL. One press now distinguishes
  "the CDN is refusing/throttling this device" from "a playback problem in the
  player," which is the open question behind the recurring video failures.

## v0.11.5

- **Bigger, universal focus-landing buffer**: 140px top / 180px bottom on every
  focusable element in the panel — including the Features Metacritic link and
  Update-history entries that previously had none — so navigated items always
  land fully visible with comfortable breathing room.
- **Video resilience**: manually selecting a trailer (thumbnail or ◄ ► on the
  player) retries it even if it previously failed — transient network hiccups no
  longer condemn a trailer for the whole visit. *Note:* if videos broke for you
  after the v0.11.3 update hang, that hang could leave a partially-updated
  install — do one clean install of this release via Decky → Install Plugin from
  ZIP, restart Steam, and press *Clear cached store data* once.

## v0.11.4

- **Fixed the in-plugin updater hanging on "Updating…"**: replacing the plugin's
  own files could make Decky reload the backend mid-call, so the button never got
  its answer. The updater now downloads and stages everything first, replies
  immediately, then swaps the files in a background step (with automatic rollback
  if the swap fails). Added a write-permission preflight with a clear message if
  Decky protects the plugins folder, and a hard frontend timeout so the button
  can never stick.

## v0.11.3

- **Focus-scroll landing buffer**: focused items now stop with breathing room
  (72px top / 120px bottom) instead of landing flush at the screen edge or under
  the bottom button legend when navigating up/down through the panel.
- **Version reporting**: `plugin.json` now carries the version too, kept in sync
  with `package.json`, so every Decky surface reports the same number.

## v0.11.2

- **Exact review scores from Steam's own data**: Recent Reviews now come from the
  store page's review-histogram endpoint (precise 30-day up/down totals, one
  request — no more sampling). Added the store-style language row too:
  "*English* Reviews: Very Positive (N)" using the language-filtered summary.

## v0.11.1

- **Expanded-by-default toggles**: new *Expanded by default* section in the plugin
  panel — choose which sections (About, Features, Steam Deck, Reviews, Update
  history) start open on the game page.
- **Game summary styling**: the short description is now a store-blue accent card
  with a "What's this game about?" header.
- **Older games' trailers**: widened the video source ladder with the legacy CDN
  webm variants (verified live for classic titles) and support for legacy API
  shapes. If an older game still shows "preview unavailable", press *Clear cached
  store data* once — pre-fix source lists may be cached for up to a day.

## v0.11.0

- **Reviews**: Recent Reviews score is now computed from the actual last 30 days of
  reviews (the previous number mistakenly repeated the all-time totals). New filter
  chips on the Reviews section — **All / Recent / Positive / Negative** — always
  sorted most recent first.
- **Media**: the carousel never auto-advances past a playing trailer — videos move
  on only when they finish. Focus-highlight animations removed (they read as judder
  while scrolling).
- **Updates from within Decky**: new *Updates* section in the plugin panel —
  installed version, check-for-updates, one-tap update to the latest release
  (restart Steam to apply), with release notes shown inline.
- **Cleaner plugin panel**: diagnostics slimmed to a short Status block; the full
  debug readout now lives behind an *Advanced diagnostics* toggle.

## v0.10.x

- **Gamepad nav bridge**: the store panel joins Steam's focus tree at its true
  position — D-pad flows header → panel → tabs with native focus scrolling
  (product of reverse-engineering Valve's FocusNavNode system).
- Fixed the focus trap at the media hero (Valve handler convention: unhandled
  directions must return `false`).
- Fixed trailers never playing: Steam's API stopped shipping progressive video
  URLs; they are now derived from the movie ID against the live CDN, driven by a
  deterministic single-`src` source ladder.

## v0.9.x

- Store-style media hero: big 16:9 autoplaying muted trailers, D-pad browsing,
  A play/pause · X mute · Y fullscreen · B exit.
- Animated skeleton placeholder while store data loads.
- Fully controller-navigable **Open store view** modal from the plugin panel.
- Reviews: All-time + Recent score rows; review texts in the user's language.
- About this game defaults to fully expanded.

## Earlier

- The long road: store data backend (SSL fixes for SteamOS), panel injection
  surviving Steam's tab machinery and plugin conflicts, three-tier self-healing
  delivery (courier portal + Decky-global backup), full diagnostics readout.
