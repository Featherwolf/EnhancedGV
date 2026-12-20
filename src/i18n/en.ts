// English dictionary — also the hardcoded fallback for any key missing from
// another language (see translate() in index.ts). Keep this file the source
// of truth for which keys exist: TranslationKey is derived from it, so a
// typo here is a compile error everywhere it's used.
export const en = {
  "common.loading": "Loading…",

  // Settings: this game / match editor
  "settings.thisGame": "This game",
  "settings.openStoreView": "Open store view",
  "settings.shortcutLabel": "Shortcut",
  "settings.systemLabel": "System",
  "settings.systemUnknown": "Not detected",
  "settings.storePageLabel": "Store page",
  "settings.setByYou": " · set by you",
  "settings.viaProvider": " · via {provider}",
  "settings.notMatched": "Not matched",
  "settings.done": "Done",
  "settings.changeMatch": "Change match",
  "settings.matchToLabel": "Match to",
  "settings.matchToDesc":
    "A Steam app ID or store link, or igdb:ID / hasheous:ID for a game Steam doesn't sell.",
  "settings.saveMatch": "Save match",
  "settings.detectAgain": "Detect again",
  "settings.leaveUnmatched": "Leave unmatched",
  "settings.lookingUp": "Looking up…",
  "settings.lookupFailed": "The lookup failed.",
  "settings.matchedTo": "Matched to {name} ({year})",
  "settings.matchedToVia": "Matched to {name} ({year}) · via {provider}",
  "settings.leftUnmatchedMsg":
    "Left unmatched: this game shows no store panel. To bring it back, enter an ID or press \"Detect again\".",
  "settings.detecting": "Detecting…",

  // Settings: non-Steam artwork / IGDB credentials
  "settings.credentialsSaved": "Credentials saved.",
  "settings.couldNotSave": "Couldn't save: {error}",
  "settings.couldNotEraseCredentials": "Couldn't erase the credentials: {error}",
  "settings.credentialsErased":
    "Erased from this device: the ID, the secret and the saved access token. To cancel the secret everywhere, create a new one at dev.twitch.tv.",
  "settings.couldNotClear": "Couldn't erase the credentials: {error}",
  "settings.sourceYourIgdb": "Your IGDB account",
  "settings.sourceHasheousApp": "EnhancedGV's Hasheous app",
  "settings.sourceHasheousAppThenYours": "EnhancedGV's Hasheous app, then your IGDB account",
  "settings.sourceHasheous": "Hasheous (description and logo)",
  "settings.artworkFrom": "Artwork from",
  "settings.testing": "Testing…",
  "settings.testArtworkLookup": "Test artwork lookup",
  "settings.hideIgdbAccount": "Hide IGDB account",
  "settings.igdbAccountSaved": "IGDB account (saved)",
  "settings.useOwnIgdbAccount": "Use my own IGDB account",
  "settings.igdbHintSaved":
    "Your credentials are kept when you update, reinstall or even uninstall the plugin. To erase them, press \"Remove credentials\" before you uninstall.",
  "settings.igdbHintAppKey":
    "Optional. EnhancedGV's Hasheous app already looks games up on IGDB. Your own account is only used when that finds nothing or fails. Credentials are free at dev.twitch.tv. The README has the steps.",
  "settings.igdbHintNone":
    "Optional. Your own IGDB account adds cover art and screenshots. Without it you get Hasheous' description and logo. Credentials are free at dev.twitch.tv. The README has the steps.",
  "settings.igdbClientId": "IGDB Client ID",
  "settings.igdbClientSecret": "IGDB Client Secret",
  "settings.igdbClientSecretDesc": "Stored on this device and sent only to id.twitch.tv.",
  "settings.saveCredentials": "Save credentials",
  "settings.removeCredentials": "Remove credentials",

  // Settings: video test / layout warning
  "settings.openGamePageFirst": "Open a game's page first.",
  "settings.videoTestFailed": "The test failed: {error}",
  "settings.layoutMissingWarning":
    "EnhancedGV can't find a place for its panel in this version of Steam. Steam's newest beta changed how its interface is built. Update Decky Loader, or use Steam's Stable channel until EnhancedGV is updated.",

  // Settings: update banner
  "settings.updateAvailable": "Update available: v{version}",
  "settings.downloading": "Downloading…",
  "settings.updateToVersion": "Update to v{version}",
  "settings.downloadInstructions":
    "Download EnhancedGV.zip from the release page, then choose Decky → Developer → Install Plugin from ZIP.",
  "settings.openReleasePage": "Open the release page",
  "settings.whatsNew": "What's new",

  // Settings: game page / non-Steam games
  "settings.chooseSections": "Choose and reorder sections",
  "settings.gamePage": "Game page",
  "settings.suggestions": "Suggestions",
  "settings.homePick": "Suggest a game on the home screen",
  "settings.homePickDesc":
    "Starts the home row with a game you've never played, and says why. You get a new one each time Steam starts and every 6 hours.",
  "settings.homePickNow": "Now: {name}, because you played {because}",
  "settings.homePickNowPlaying": "Now: {name}, because you're playing {because}",
  "settings.homePickNowWaiting": "Now: {name}, owned since {since}, never played",
  "settings.homePickNone":
    "Nothing to suggest yet. Suggestions are well-reviewed games you've never played. They're like a game you've spent time with, or you've had them for 6 months.",
  "settings.homePickAnother": "Show another",
  "settings.homePickHide": "Don't suggest this game",
  "settings.homePickUnhide": "Bring back hidden suggestions ({count})",
  "settings.familyGames": "Include Steam Family games",
  "settings.familyGamesDesc": "Adds games shared with you.",
  "settings.storeGames": "Show games you don't own",
  "settings.storeGamesDesc":
    "Adds the closest and best-reviewed games from the Steam store. On the home screen, every third suggestion is one of them.",
  "suggestions.choose": "Choose what gets suggested",
  "suggestions.title": "What gets suggested",
  "suggestions.subtitle":
    "These settings apply to game pages and the home screen. Most home screen suggestions are like a game you've played lately or a lot. Every third one is a random game you've had for 6 months or more.",
  "suggestions.yours": "Your games",
  "suggestions.family": "Steam Family",
  "suggestions.store": "Steam store",
  "suggestions.limits": "at least {match}% match and {reviews}% positive reviews",
  "suggestions.hidden": "{count} hidden",
  "suggestions.minMatch": "Minimum match",
  "suggestions.minMatchDesc":
    "How much a game must have in common with the one it's suggested for. Higher means fewer, closer games.",
  "suggestions.minReviews": "Minimum review score",
  "suggestions.minReviewsDesc":
    "The share of positive reviews on Steam. Games you own always show on game pages, whatever their score.",
  "settings.nonSteamGames": "Non-Steam games",
  "settings.lookupEmulatedGames": "Look up emulated games",
  "settings.lookupEmulatedGamesDesc":
    "Gets details, cover art and screenshots from Hasheous for games Steam doesn't sell, such as ROMs added with Steam ROM Manager. Sends each game's name and system to hasheous.org. Switch game names also go to perfectly-nintendo.com, for the update history.",

  // Settings: updates section
  "settings.updates": "Updates",
  "settings.installed": "Installed",
  "settings.latestWithBetas": "Latest, with betas",
  "settings.latest": "Latest",
  "settings.upToDate": " · up to date",
  "settings.updateCheck": "Update check",
  "settings.checkFailed": "failed",
  "settings.checkForUpdates": "Check for updates",
  "settings.betaChannel": "Beta channel",
  "settings.betaChannelDesc": "Also offers test builds of the next release.",
  "settings.installAnotherVersion": "Install another version",
  "settings.openReleasesPage": "Open the releases page",
  "settings.patchNotesForVersion": "Patch notes for this version",

  // Settings: language
  "settings.language": "Language",
  "settings.languageDesc": "Menus and labels in EnhancedGV. Store content follows your Steam language.",
  "settings.languageAuto": "Automatic (same as Steam)",

  // Settings: troubleshooting
  "settings.troubleshooting": "Troubleshooting",
  "settings.status": "Status",
  "settings.backendOkWithError": "Backend OK · the last game page had an error",
  "settings.backendOk": "Backend OK",
  "settings.lastError": "Last error",
  "settings.clearCacheButton": "Clear cached store data",
  "settings.clearedFiles": "Cached files cleared: {n}",
  "settings.clearFailed": "Couldn't clear the cache.",
  "settings.showDiagnostics": "Show diagnostics",
  "settings.diagBackend": "Backend",
  "settings.diagIntegration": "Integration",
  "settings.diagNavBridge": "Nav bridge",
  "settings.diagVideo": "Video",
  "settings.diagCodecs": "Codecs",
  "settings.diagStoreLanguage": "Store language",
  "settings.diagFetch": "Fetch",
  "settings.diagData": "Data (details/reviews/news/deck)",
  "settings.diagSanitizer": "Sanitizer",
  "settings.diagLayoutClass": "Layout class",
  "settings.diagRenderFunc": "renderFunc",
  "settings.diagAppid": "appid",
  "settings.diagNote": "Note",
  "settings.diagPanelRenders": "Panel renders",
  "settings.diagPanelState": "Panel state",
  "settings.diagRoute": "Route / attach / miss",
  "settings.diagMounts": "Mounts (in/out)",
  "settings.diagAges": "Ages",
  "settings.diagNavBridgeFull": "Nav bridge (full)",
  "settings.diagLastMiss": "Last miss",
  "settings.diagPanelBox": "Panel box (w×h @top)",
  "settings.backendNotResponding": "NOT RESPONDING. Restart Steam.",
  "settings.backendError": "Backend error: {error}",
  "settings.testTrailerConnectivity": "Test trailer connectivity",

  // Sections modal
  "sections.media": "Videos & screenshots",
  "sections.about": "About this game",
  "sections.features": "Features & details",
  "sections.deck": "Steam Deck compatibility",
  "sections.reviews": "Reviews",
  "sections.news": "Update history",
  "sections.similar": "Similar games",
  "sections.hidden": "Hidden",
  "sections.collapsed": "Collapsed",
  "sections.expanded": "Expanded",
  "sections.shown": "Shown",
  "sections.title": "Game page sections",
  "sections.subtitle":
    "Choose which sections show on a game's page, their order, and which start expanded. Changes apply right away.",
  "sections.summary": "{shown} of {total} shown · {open} expanded",
  "sections.moveUp": "Move {section} up",
  "sections.moveDown": "Move {section} down",

  // Version picker modal
  "versionPicker.unavailable": "Unavailable",
  "versionPicker.reinstall": "Reinstall",
  "versionPicker.update": "Update",
  "versionPicker.downgrade": "Downgrade",
  "versionPicker.title": "Install a version",
  "versionPicker.subtitle":
    "Installed: v{current}. Stable versions are finished. Betas are test builds of the next release. Decky asks you to confirm, and your settings are kept.",
  "versionPicker.couldntLoad": "Couldn't load the list of versions.",
  "versionPicker.noReleases": "No installable versions found.",
  "versionPicker.installedSuffix": " · installed",
  "versionPicker.beta": "Beta",
  "versionPicker.stable": "Stable",
  "versionPicker.updatesByHand": " · must be updated by hand",
  "versionPicker.showMore": "Show more versions ({count})",
  "versionPicker.showFewer": "Show fewer versions",

  "update.installNotStarted": "The install didn't start.",

  // Patch notes modal
  "patchNotes.title": "EnhancedGV {ver} patch notes",
  "patchNotes.couldntLoad": "Couldn't load the patch notes.",
  "patchNotes.none": "This version has no patch notes.",

  // Store panel (game page)
  "store.title": "Store",
  "store.notMatchedYet":
    "This game isn't matched to a store page yet. To pick one, open Quick Access → EnhancedGV → This game → Change match.",
  "store.unavailable": "Store content unavailable: {why}",
  "store.sectionFailed": "Couldn't load this section. Try again in a minute.",
  "store.viaProvider": "via {provider}",
  "store.viaProviderIgdb": "via {provider} + IGDB",
  "store.whatsThisAbout": "What's this game about?",
  "store.sectionAbout": "About this game",
  "store.sectionFeatures": "Features & details",
  "store.sectionDeck": "Steam Deck compatibility",
  "store.sectionReviews": "Reviews",
  "store.sectionNews": "Update history",
  "store.sectionSimilar": "Similar games in your library",
  "store.noStoreData": "no store data",

  // Similar games section, and the home screen suggestion
  "similar.match": "{percent}% match",
  "similar.reviews": "{percent}% positive",
  "similar.shares": "Shares {tags}",
  "similar.notOwned": "not owned",
  "similar.storeBadge": "NOT OWNED",
  "similar.none":
    "No game meets your minimum match and review score, or the Steam store didn't answer.",
  "similar.neverPlayed": "never played",
  "similar.hours": "{hours} h played",
  "similar.underHour": "under an hour played",
  "home.because": "Suggested because you played {name}",
  "home.becausePlaying": "Suggested because you're playing {name}",
  "home.waiting": "Suggested: owned since {since}, never played",
  "home.heading": "Suggested for you",
  "home.openStore": "View in store",

  // Description section
  "description.none": "No description available.",

  // Features section
  "features.developer": "Developer",
  "features.publisher": "Publisher",
  "features.released": "Released",
  "features.comingSoon": "{date} (coming soon)",
  "features.platforms": "Platforms",
  "features.controller": "Controller",
  "features.fullSupport": "Full support",
  "features.partialSupport": "Partial support",
  "features.achievements": "Achievements",
  "features.metacritic": "Metacritic",
  "features.price": "Price",
  "features.priceDiscount": "{price} (-{discount}%)",
  "features.languages": "Languages",

  // Steam Deck compatibility
  "deck.label": "Deck: {label}",
  "deck.none": "No Steam Deck compatibility report.",
  "deck.cat.0": "Unknown",
  "deck.cat.1": "Unsupported",
  "deck.cat.2": "Playable",
  "deck.cat.3": "Verified",

  // Reviews
  "reviews.recommended": "Recommended",
  "reviews.notRecommended": "Not recommended",
  "reviews.hoursPlayed": "{hours} h played",
  "reviews.onDeck": "🎮 on Deck",
  "reviews.onDeckHours": "🎮 {hours} h on Deck",
  "reviews.earlyAccess": "Early Access",
  "reviews.noText": "This review has no text.",
  "reviews.helpfulOne": "1 person found this helpful",
  "reviews.helpfulMany": "{n} people found this helpful",
  "reviews.readFullAction": "Read full review",
  "reviews.readFullHint": "▸ Press A to read the full review",
  "reviews.noScore": "No score",
  "reviews.all": "All reviews:",
  "reviews.recent": "Recent reviews:",
  "reviews.deckPlayers": "Steam Deck players:",
  "reviews.langReviews": "{lang} reviews:",
  "reviews.summaryLine": "{pos} positive / {neg} negative",
  "reviews.chipAll": "All",
  "reviews.chipPositive": "Positive",
  "reviews.chipNegative": "Negative",
  "reviews.chipDeck": "Steam Deck",
  "reviews.loading": "Loading reviews…",
  "reviews.emptyFilter": "No reviews for this filter.",
  "reviews.none": "No reviews available.",

  // Steam store-API language codes (reviews.lang / the "{lang} Reviews:" row)
  // — the code itself ("brazilian", "schinese", …) is an internal API slug,
  // not fit to show as-is. Matches lang.ts's STORE_LANGS exactly.
  "lang.english": "English",
  "lang.german": "German",
  "lang.french": "French",
  "lang.italian": "Italian",
  "lang.koreana": "Korean",
  "lang.latam": "Spanish (Latin America)",
  "lang.spanish": "Spanish",
  "lang.schinese": "Chinese (Simplified)",
  "lang.tchinese": "Chinese (Traditional)",
  "lang.russian": "Russian",
  "lang.thai": "Thai",
  "lang.japanese": "Japanese",
  "lang.brazilian": "Portuguese (Brazil)",
  "lang.portuguese": "Portuguese",
  "lang.polish": "Polish",
  "lang.danish": "Danish",
  "lang.dutch": "Dutch",
  "lang.finnish": "Finnish",
  "lang.norwegian": "Norwegian",
  "lang.swedish": "Swedish",
  "lang.hungarian": "Hungarian",
  "lang.czech": "Czech",
  "lang.romanian": "Romanian",
  "lang.turkish": "Turkish",
  "lang.arabic": "Arabic",
  "lang.bulgarian": "Bulgarian",
  "lang.greek": "Greek",
  "lang.ukrainian": "Ukrainian",
  "lang.vietnamese": "Vietnamese",
  "lang.indonesian": "Indonesian",

  // Update history (news)
  "news.none": "No recent updates.",
  "news.viewOnline": "View online",
  "news.stillLoading": "The update history is still loading. Open this game again in a minute.",
  "news.readFullArticle": "Read the full article on {site}",

  // Media gallery (button glyphs A/B/X and arrows are literal gamepad
  // hardware, kept as-is in every language — only the words are translated)
  "media.none": "No media available.",
  "media.pause": "Pause",
  "media.play": "Play",
  "media.fullscreen": "Fullscreen",
  "media.unmute": "Unmute",
  "media.mute": "Mute",
  "media.exitFullscreen": "Exit fullscreen",
  "media.browse": "Browse",
  "media.playPause": "Play/Pause",
  "media.exit": "Exit",
  "media.previewUnavailable": " · preview unavailable",

  // Non-Steam data source labels
  "provider.hasheous": "Hasheous",
  "provider.igdb": "IGDB",
  "provider.steam": "Steam",
} as const;

export type TranslationKey = keyof typeof en;
