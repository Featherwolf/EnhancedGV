"""EnhancedGV (Enhanced Game View) — Decky plugin backend.

Fetches store-page content for an appid from Steam's (mostly undocumented) store
and web APIs, normalizes/sanitizes it, caches it to disk, and hands clean data to
the frontend. Doing the messy work here keeps the React layer small and resilient
to Steam's shifting JSON shapes.

Only stdlib is used (urllib) so there is nothing to vendor under py_modules/ and no
native-extension / musl-vs-glibc risk on the Deck.
"""

import os
import re
import sys
import ssl
import json
import time
import datetime
import html
import asyncio
import functools
import hashlib
import io
import signal
import zipfile
import unicodedata
import urllib.parse
import urllib.request
import urllib.error

import decky

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
CACHE_DIR = decky.DECKY_PLUGIN_RUNTIME_DIR
SETTINGS_DIR = decky.DECKY_PLUGIN_SETTINGS_DIR
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
# Per-game store-appid matches (device-local). Lives in SETTINGS_DIR (NOT the
# cache dir) so it survives updates and is never wiped by _purge_stale_cache.
MATCHES_FILE = os.path.join(SETTINGS_DIR, "matches.json")
# What each Steam user has been suggested on the home screen, and turned down.
# The frontend's own storage won't do: Steam goes back to an old copy of it when it
# restarts, so every start began with the same suggestion.
HOME_PICKS_FILE = os.path.join(SETTINGS_DIR, "home_picks.json")
# IGDB app access token cache (derived state, not a preference).
IGDB_TOKEN_FILE = os.path.join(SETTINGS_DIR, "igdb_token.json")
# All of these live in SETTINGS_DIR (~/homebrew/settings/<plugin folder>) and NOT
# in CACHE_DIR, and that is what makes a saved IGDB credential survive an
# update, a reinstall and an uninstall: Decky's uninstall path deletes only
# ~/homebrew/plugins/<folder> and edits four of its own bookkeeping lists — it
# never touches the settings tree, and every load simply re-creates the
# directory. CACHE_DIR is the opposite: _purge_stale_cache empties it whenever
# CACHE_VERSION changes. Never move a credential, a token or a user's match
# choices into CACHE_DIR. scripts/check_credentials_survive.py fails the build
# if this drifts.

# Steam's user-review endpoint. The long-documented /appreviews/<appid> was, by
# 2026-11-07, answering every request with a 302 to the store front page, so
# both review calls failed to parse and the reviews section vanished. The store's
# own review section loads from /ajaxappreviews/<appid>, which accepts the same
# parameters and returns the same JSON (success, query_summary, reviews), so
# that is what this uses. Both review requests build their URLs from here.
STEAM_REVIEWS_URL = "https://store.steampowered.com/ajaxappreviews/{appid}?"

# Bump when fetch/cache behavior changes so an update auto-clears stale cache
# (e.g. old negative-cached SSL failures) instead of serving it after a fix.
CACHE_VERSION = "0.15.0-lang"

# Time-to-live per data kind, in seconds.
TTL = {"appdetails": 86400, "deck": 86400, "reviews": 3600, "reviews_sum": 3600,
       "reviews_recent": 3600, "news_posts": 3600,
       # Non-Steam / emulated metadata is essentially static — cache it a week.
       "hasheous": 604800, "igdb": 604800,
       # A Switch game's update history from perfectly-nintendo.com. Updates
       # are rare events, so this is cached like deck/appdetails rather than
       # refetched often.
       "switch_news": 86400,
       # A store page's tags, for Similar games on a non-Steam match.
       "tags": 604800,
       # What the store lists as similar to a game ("Show games you don't own").
       "store_similar": 604800}
# Negative results (fetch failed / success=false) are cached only briefly so a
# transient network/SSL failure doesn't linger after it's resolved.
NEGATIVE_TTL = 120
# Per-kind override of the above. switch_news's negative case is reached a lot
# more often than a plain network blip: perfectly-nintendo.com genuinely has no
# article for plenty of titles, and that's a stable fact, not a glitch — the
# 120s default was only ever a stopgap for testing the matching logic itself.
# An hour avoids re-hitting the site (and its intermittent TLS flakiness —
# see PN_RETRY_ATTEMPTS) on every revisit within
# a session, while still recovering well within the same day if a fetch
# failure, rather than a genuine miss, was the actual cause.
NEGATIVE_TTL_OVERRIDE = {"switch_news": 3600}
# How long past its TTL a cached entry may still be SERVED while a refresh runs
# in the background (stale-while-revalidate). Revisiting a game after the TTL
# expired used to mean sitting on the loading placeholder through a full set of
# store round-trips; now the last known content paints immediately and the fresh
# copy replaces it on the next visit. Only positive results go stale-warm.
STALE_GRACE = 7 * 86400

REQUEST_TIMEOUT = 15
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; SteamDeck) DeckyStorePanel/0.1"

DECK_LABELS = {0: "Unknown", 1: "Unsupported", 2: "Playable", 3: "Verified"}

# Steam's own answer that an app has no store data (delisted, region-locked, a
# tool). The one appdetails failure that a retry won't fix; see get_all.
NO_STORE_PAGE = ("Steam shows no store page for this game. "
                 "It may be delisted or not sold in your country.")

# Deck report notes in plain words, keyed by the token Steam sends (minus the
# leading "#" it added, which is why the old table never matched anything).
# Tokens not listed fall back to the token name split into words.
DECK_LOC_TOKENS = {
    "SteamDeckVerified_TestResult_DefaultControllerConfigFullyFunctional":
        "All functionality is accessible when using the default controller configuration",
    "SteamDeckVerified_TestResult_ControllerGlyphsMatchDeckDevice":
        "This game shows Steam Deck controller icons",
    "SteamDeckVerified_TestResult_ControllerGlyphsDoNotMatchDeckDevice":
        "This game sometimes shows mouse, keyboard, or non-Steam-Deck controller icons",
    "SteamDeckVerified_TestResult_InterfaceTextIsLegible":
        "In-game interface text is legible on Steam Deck",
    "SteamDeckVerified_TestResult_InterfaceTextIsNotLegible":
        "Some in-game text is small and may be difficult to read",
    "SteamDeckVerified_TestResult_DefaultConfigurationIsPerformant":
        "This game's default graphics configuration performs well on Steam Deck",
    "SteamDeckVerified_TestResult_TextInputDoesNotAutomaticallyInvokesKeyboard":
        "Entering some text requires manually invoking the on-screen keyboard",
    "SteamDeckVerified_TestResult_ExternalControllersNotSupportedPrimaryPlayer":
        "This game does not default to external Bluetooth/USB controllers on Deck, "
        "and may require manually switching the active controller via the Quick Access Menu",
}

# Steam news BBCODE image placeholders map to the clan CDN. The placeholder is
# followed by a leading "/" in the content, so no trailing slash here.
CLAN_IMAGE_BASE = "https://clan.akamai.steamstatic.com/images"

# --- Hasheous: metadata for non-Steam / emulated games ----------------------- #
# Public community instance. The matching pipeline needs no key and no ROM file:
#   MCP hasheous_search_games (clean title match, returns reference ROM hashes)
#   -> Lookup/ByHash (bridges to the stable Hasheous game/DataObject id)
#   -> DataObjects/Game/{id} (name, AIDescription, Logo, Tags, publisher, IGDB id)
# Off until the user turns on non-Steam lookups, since it sends the game's name.
# --- IGDB artwork ------------------------------------------------------------ #
# Hasheous proxies IGDB at /MetadataProxy/IGDB/*, behind a client key issued to
# a REGISTERED APPLICATION (only Hasheous admins can create one). EnhancedGV has
# its own: CI writes it into release builds, and _hasheous_app_key reads it, so
# every user of a release build gets covers and screenshots with no setup.
#
# A user's own IGDB credentials, when saved, are used instead and talk to IGDB
# DIRECTLY; they also add IGDB's title search. IGDB's own API is free and
# genuinely self-serve: a Twitch account with 2FA,
# an application registered in the Twitch Developer Portal (Client Type
# "Confidential"), and a generated Client Secret. Verified against the live
# services:
#   * POST https://id.twitch.tv/oauth2/token (form-encoded client_id /
#     client_secret / grant_type=client_credentials) answers
#     {"status":400,"message":"invalid client"} for bad credentials — the
#     standard OAuth2 client-credentials grant. Form body, not query string, so
#     the secret never lands in a URL or a proxy log.
#   * POST https://api.igdb.com/v4/<endpoint> requires BOTH a `Client-ID` header
#     and `Authorization: Bearer <app access token>`; without them it answers
#     401 with a tips payload naming exactly those two headers.
#   * Rate limit is 4 requests/second, 8 concurrent (documented).
#
# Hasheous is still what MATCHES a ROM to a game, keylessly, and its record
# carries the IGDB id — so the expensive half of this feature needs no key at
# all, and IGDB only supplies artwork on top.
#
# Field expansion (`fields cover.image_id,genres.name;`) means ONE request per
# game instead of the proxy's one-request-per-image-id fan-out.
#
# Images stay on IGDB's public CDN, which is keyless and serves sized
# renditions. Measured on one cover: t_thumb 3 KB / t_cover_big 21 KB /
# t_screenshot_med 40 KB / t_1080p 163 KB, versus 2.7 MB for the original. On a
# Deck over wifi, with a strip of a dozen shots, that difference is the feature.
IGDB_API = "https://api.igdb.com/v4"
IGDB_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
IGDB_IMG_CDN = "https://images.igdb.com/igdb/image/upload"
IGDB_SIZE_COVER = "t_cover_big"
IGDB_SIZE_THUMB = "t_screenshot_med"
IGDB_SIZE_FULL = "t_1080p"
# How many screenshots/artworks to carry into the gallery.
IGDB_MAX_SHOTS = 12
# One expanded query covers everything the panel needs.
IGDB_GAME_FIELDS = (
    "fields name,summary,url,"
    "first_release_date,"          # -> release_date, for Features & details
    "platforms.name,"              # -> categories chip, ditto
    "cover.image_id,"
    "screenshots.image_id,"
    "artworks.image_id,"
    "genres.name,"
    "involved_companies.developer,"
    "involved_companies.publisher,"
    "involved_companies.company.name;"
)

HASHEOUS_BASE = "https://hasheous.org/api/v1"
HASHEOUS_IMAGE = HASHEOUS_BASE + "/Images/"  # + {image_hash}
# sha1("") — Hasheous stores this as a placeholder/empty Logo; never use it.
_HASHEOUS_EMPTY_IMG = "DA39A3EE5E6B4B0D3255BFEF95601890AFD80709"

# EnhancedGV's own Hasheous application key. It unlocks Hasheous' IGDB proxy,
# so non-Steam games get IGDB's cover art, screenshots and genres without the
# user setting up IGDB credentials. It is never in git: release builds get it
# from a repository secret, which CI writes into this file inside the package.
# Like any key shipped in an app it can be read out of the zip by anyone who
# looks; it identifies the app, not a user, and Hasheous can rotate it. It is
# sent only to hasheous.org, in the X-Client-API-Key header, and never logged.
HASHEOUS_KEY_FILE = os.path.join(decky.DECKY_PLUGIN_DIR, "hasheous_client_key")
HASHEOUS_PROXY_IGDB = HASHEOUS_BASE + "/MetadataProxy/IGDB"
_HASHEOUS_KEY_RE = re.compile(r"^[A-Za-z0-9._~+/=-]{8,512}$")
# The proxy expands one level only, so companies come back as bare ids and
# each name costs a request; a few at most (developers first).
HASHEOUS_IGDB_EXPAND = "cover,screenshots,artworks,genres,platforms,involved_companies"
HASHEOUS_MAX_COMPANIES = 4


# --------------------------------------------------------------------------- #
# Low-level HTTP + cache (all sync; run inside an executor from async methods)
# --------------------------------------------------------------------------- #
# The Decky-bundled Python on SteamOS often lacks a usable CA bundle, so HTTPS
# verification fails ("CERTIFICATE_VERIFY_FAILED: unable to get local issuer").
# Build a context from a system CA bundle if we can find one, else Python's
# default. Every request verifies certificates, with no unverified fallback: an
# attacker who can make the certificate check fail is exactly the attacker who
# then gets to choose the HTML the sanitizer sees, the URLs the panel opens, the
# release JSON the updater trusts and where credentials go. A device with no
# usable CA bundle gets certificate errors, not unverified content.
# scripts/check_tls_verified.py holds this.
_CA_CANDIDATES = [
    "/etc/ssl/certs/ca-certificates.crt",   # SteamOS / Debian / Arch
    "/etc/pki/tls/certs/ca-bundle.crt",     # Fedora / RHEL
    "/etc/ssl/cert.pem",                    # some minimal distros
]


def _build_ssl_context() -> ssl.SSLContext:
    for path in _CA_CANDIDATES:
        try:
            if os.path.exists(path):
                return ssl.create_default_context(cafile=path)
        except Exception:
            pass
    try:
        return ssl.create_default_context()
    except Exception:
        # Fail closed: a context that verifies but trusts no CA, so every HTTPS
        # request fails its certificate check instead of loading unverified.
        return ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


_SSL_CTX = _build_ssl_context()

# Ceiling on any JSON body we will buffer. The store and provider payloads are
# tens of KB; anything near this is a hostile or broken upstream.
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
# Ceiling on one HTML field handed to the sanitizer.
MAX_SANITIZE_BYTES = 512 * 1024
# Caps on the Hasheous hash-lookup walk: one panel open must not become an
# unbounded request series driven by whatever that search returned.
HASHEOUS_MAX_GAMES = 8
HASHEOUS_MAX_ROMS = 8
HASHEOUS_MAX_LOOKUPS = 24
# Platform-filtered Hasheous searches tried before the unfiltered one, when the
# shortcut's system is known.
HASHEOUS_MAX_FILTERS = 2
# IGDB searches through Hasheous' proxy per game: one per IGDB platform of the
# shortcut's system (mGBA's three, NES's two), never more than this.
HASHEOUS_IGDB_MAX_SEARCHES = 3

# Bumped whenever automatic matching improves. An AUTO match stamped with an
# older generation is re-detected on next open, so a tester who was matched to
# the wrong thing by a previous build does not have to hunt down every game and
# press Re-detect by hand. MANUAL and CLEARED records are never touched — those
# are decisions, not guesses.
MATCH_GENERATION = 4   # 4: a game IGDB's search leaves out is found through its add-ons


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse to follow redirects on credential-bearing requests.

    urllib's default opener rebuilds a redirected request keeping every header
    except Content-Length/Content-Type — so Authorization and Client-ID follow
    the Location to ANY host, http:// included. A compromised api.igdb.com could
    therefore turn one 302 into credential exfiltration in the clear.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_IGDB_OPENER = urllib.request.build_opener(
    _NoRedirect, urllib.request.HTTPSHandler(context=_SSL_CTX))


def _ssl_verifies(ctx: ssl.SSLContext = None) -> bool:
    """Whether a context actually validates certificates.

    _build_ssl_context never builds an unverified context any more; credential
    and update paths still check, so a future one cannot quietly reach them.
    `type(ctx).__name__` (what the startup log used to print) cannot tell the
    two apart; verify_mode/check_hostname can.
    """
    ctx = _SSL_CTX if ctx is None else ctx
    try:
        return bool(ctx.verify_mode != ssl.CERT_NONE and ctx.check_hostname)
    except Exception:
        return False


def _http_get_json(url: str, headers: dict = None) -> dict:
    hdrs = {"User-Agent": USER_AGENT}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT, context=_SSL_CTX) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1).decode("utf-8", "replace")
        final = urllib.parse.urlsplit(resp.geturl())
    if len(raw.encode("utf-8", "ignore")) > MAX_RESPONSE_BYTES:
        raise ValueError("response exceeds the size limit")
    if not raw.strip():
        # What throttling usually looks like: a 200 with nothing in it. Not a
        # moved endpoint, so don't let the message below say so.
        raise ValueError(f"{urllib.parse.urlsplit(url).netloc} sent an empty reply, "
                         f"often a sign of too many requests")
    try:
        return json.loads(raw)
    except ValueError:
        # A retired endpoint tends to redirect to an ordinary web page (Steam's
        # /appreviews/ did), and json.loads then reports only "Expecting value:
        # line 1 column 1". Say what actually happened, so the diagnostics point
        # at the cause. Shared by Steam, Hasheous and GitHub calls, so name the
        # host that answered. Scheme, host and path only: never a query string.
        asked = urllib.parse.urlsplit(url)
        moved = f" (redirected to {final.scheme}://{final.netloc}{final.path})" \
            if (final.netloc, final.path) != (asked.netloc, asked.path) else ""
        raise ValueError(f"{asked.netloc} sent a web page instead of data{moved}; "
                         f"the endpoint may have moved") from None


def _http_get_text(url: str, hosts) -> str:
    """An HTML page (perfectly-nintendo.com's search and article pages)
    rather than a JSON API. Only ever fetched from, and redirected within,
    https on `hosts` (see _pinned_url)."""
    if not _pinned_url(url, hosts):
        raise ValueError(f"refusing to fetch {urllib.parse.urlsplit(url).netloc or url!r}: "
                         f"not a pinned host")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _pinned_opener(hosts).open(req, timeout=REQUEST_TIMEOUT) as resp:
        if not _pinned_url(resp.geturl(), hosts):
            raise ValueError("the page ended somewhere other than its pinned site")
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("response exceeds the size limit")
    return raw.decode("utf-8", "replace")


def _http_post_json(url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json",
                 "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT, context=_SSL_CTX) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1).decode("utf-8", "replace")
    if len(raw.encode("utf-8", "ignore")) > MAX_RESPONSE_BYTES:
        raise ValueError("response exceeds the size limit")
    return json.loads(raw)


def _appdetails_envelope(raw, appid):
    """Pick this app's envelope out of an appdetails response.

    The reply is a map keyed by appid, and the code used to assume the key was
    the appid it asked for. Since at least 2026-09-24 Steam has been labelling
    many replies with a different appid while the data inside still describes
    the requested game: 275850 comes back under "3380990", one of its DLC. In a
    sample of 120 games, 67 were labelled this way. Every game that lists DLC was
    among them, usually under its last-listed DLC, and so were 12 of the 65 that
    list none. Trusting the key made all of them report
    "no store data (success=false)" when Steam had answered correctly.

    So the data decides, in this order:
      1. the envelope whose data.steam_appid is the requested appid;
      2. the envelope under the requested key, which is how redirected appids
         work (100 answers with Condition Zero's data, steam_appid 80) and is
         what v0.19.1 always did;
      3. a lone envelope with no data, so that a genuine failure is reported
         as one.
    An envelope whose data names some other app is never taken by 1 or 3, and
    the content match runs first so a stray entry under the requested key
    cannot win over the entry that actually describes the game.

    Not handled: a redirected appid whose reply is also mislabelled. It has not
    been seen, and accepting it would mean guessing which game the data is for.
    """
    if not isinstance(raw, dict):
        return None
    entries = [v for v in raw.values() if isinstance(v, dict)]
    for env in entries:
        data = env.get("data")
        if isinstance(data, dict) and str(data.get("steam_appid", "")) == str(appid):
            return env
    direct = raw.get(str(appid))
    if isinstance(direct, dict):
        return direct
    if len(entries) == 1 and not isinstance(entries[0].get("data"), dict):
        return entries[0]
    return None


def _cache_path(kind: str, key: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{kind}_{key}")
    return os.path.join(CACHE_DIR, f"{safe}.json")


def _read_cache_entry(kind: str, key: str):
    """-> (data, fresh). `data` is None on a miss; `fresh` is False for an entry
    that is past its TTL but still inside the stale-serve grace window."""
    path = _cache_path(kind, key)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            blob = json.load(fh)
    except Exception:
        return None, False
    if not isinstance(blob, dict):
        return None, False  # corrupt/foreign file -> a cache miss, never raise
    age = time.time() - blob.get("fetched_at", 0)
    negative = bool(blob.get("negative"))
    ttl = NEGATIVE_TTL_OVERRIDE.get(kind, NEGATIVE_TTL) if negative else TTL.get(kind, 3600)
    if age < ttl:
        return blob.get("data"), True
    # A stale FAILURE is worthless — never serve it; retry instead.
    if not negative and age < ttl + STALE_GRACE:
        return blob.get("data"), False
    return None, False


def _write_negative(kind: str, key: str, res) -> None:
    """Negative-cache a failure — unless a GOOD blob is already on disk.

    A stale-while-revalidate refresh runs in the background against a blob we
    are still happily serving; if that refresh fails (offline, 429, SSL), the
    old code replaced the good blob with the failure, and the content that was
    on screen a moment ago was gone for good. Keep the positive blob instead: it
    goes on aging normally and the next read simply retries the refresh."""
    existing, _fresh = _read_cache_entry(kind, key)
    if isinstance(existing, dict) and existing.get("ok") is not False:
        return
    _write_cache(kind, key, res, negative=True)


def _purge_cache(kind: str = "") -> int:
    """Delete cached store data: every entry, or only the entries of one kind
    (as named by _cache_path). Returns how many files were removed."""
    removed = 0
    try:
        names = os.listdir(CACHE_DIR)
    except Exception as exc:
        decky.logger.warning(f"cache purge: {exc}")
        return 0
    for name in names:
        if name.endswith(".json") and (not kind or name.startswith(f"{kind}_")):
            try:
                os.remove(os.path.join(CACHE_DIR, name))
                removed += 1
            except Exception:
                pass
    return removed


def _write_cache(kind: str, key: str, data, negative: bool = False) -> None:
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        path = _cache_path(kind, key)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(
                {"fetched_at": time.time(), "negative": negative, "data": data},
                fh,
            )
        os.replace(tmp, path)  # atomic
    except Exception as exc:  # caching is best-effort
        decky.logger.warning(f"cache write failed ({kind}/{key}): {exc}")


# --------------------------------------------------------------------------- #
# Non-Steam matching: per-game store-appid records + title search
# --------------------------------------------------------------------------- #
def _read_matches() -> dict:
    try:
        with open(MATCHES_FILE, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_matches(d: dict) -> None:
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        tmp = MATCHES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, MATCHES_FILE)  # atomic
    except Exception as exc:
        decky.logger.warning(f"matches write failed: {exc}")


def _feature_non_steam() -> bool:
    """Whether non-Steam metadata providers (Hasheous) are enabled. OFF by
    default: read straight from the settings file so resolve_game can gate the
    provider fallback without threading a flag through the frontend call."""
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
            return bool(json.load(fh).get("nonSteamSources", False))
    except Exception:
        return False


SECRET_KEY = "igdbClientSecret"   # never returned by get_settings

# The settings that belong to a person rather than the device: one Deck often has
# several Steam users. set_settings keeps these under "users", by account.
USER_SETTINGS = ("sections", "expanded", "sectionOrder", "homePick", "familyGames", "storeGames",
                 "minMatch", "minReviews")


def _user_key(user) -> str:
    """A SteamID64 as a settings key, or "" for anything else."""
    u = str(user or "")
    return u if u.isascii() and u.isdigit() and len(u) <= 20 and int(u) else ""


STORE_SIMILAR_MAX = 50   # games asked about per page, in one request
STORE_ASSETS = "https://shared.fastly.steamstatic.com/store_item_assets/"


def _normalize_store_similar(raw) -> dict:
    """Games out now, from a GetItems reply, in the order they were asked for."""
    items = []
    for it in ((raw or {}).get("response") or {}).get("store_items") or []:
        if not isinstance(it, dict) or it.get("success") != 1 or not it.get("visible"):
            continue
        name, tags = str(it.get("name") or "").strip(), it.get("tagids")
        if it.get("type", 0) != 0 or not it.get("appid") or not name or not tags \
                or (it.get("release") or {}).get("is_coming_soon"):
            continue
        assets = it.get("assets") or {}

        def art(*names):
            """The first of these pictures the game has, on Steam's CDN, or ""."""
            path, file = assets.get("asset_url_format"), next((assets[n] for n in names if assets.get(n)), "")
            return _steam_media_url(STORE_ASSETS + str(path).replace("${FILENAME}", str(file))) if path and file else ""

        score = (it.get("reviews") or {}).get("summary_filtered") or {}
        count = int(score.get("review_count") or 0)
        items.append({"id": int(it["appid"]), "name": name, "tags": [int(t) for t in tags[:20]],
                      "cover": art("library_capsule_2x", "library_capsule"), "header": art("header_2x", "header"),
                      "hero": art("library_hero"), "reviews": count,
                      # Below ten Steam gives no score either: too few to say.
                      "reviewPct": int(score.get("percent_positive") or 0) if count >= 10 else 0})
    return {"ok": True, "items": items} if items else {"ok": False, "error": "nothing similar out yet"}


def _home_pick_state(raw) -> dict:
    """One user's suggestion state, holding nothing but whole numbers: the game
    (`id`), when it came up (`at`) and in which run of Steam (`start`), when it was
    added if that is why it was suggested (`since`), the played game a store one is
    like (`from`), how many there have been (`turn`), then the games already `shown`, oldest first, and those `hidden` for
    good."""
    raw = raw if isinstance(raw, dict) else {}

    def whole(v) -> bool:
        return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 53

    out = {k: raw[k] for k in ("id", "at", "start", "since", "from", "turn") if whole(raw.get(k))}
    for k in ("shown", "hidden"):
        ids = raw.get(k)
        out[k] = [x for x in ids if whole(x)][-20000:] if isinstance(ids, list) else []
    return out


def _read_home_picks() -> dict:
    try:
        with open(HOME_PICKS_FILE, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _users_of(saved) -> dict:
    users = saved.get("users") if isinstance(saved, dict) else None
    return {k: v for k, v in users.items() if isinstance(v, dict)} if isinstance(users, dict) else {}


def _igdb_creds():
    """(client_id, client_secret) for IGDB, or ("", "") when not configured.

    Read from the settings file for the same reason as _feature_non_steam. The
    SECRET is never logged, never returned to the frontend, and never placed in
    a URL.
    """
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        return (str(saved.get("igdbClientId", "") or "").strip(),
                str(saved.get("igdbClientSecret", "") or "").strip())
    except Exception:
        return ("", "")


def _igdb_configured() -> bool:
    """Both IGDB credentials are present. Cheap: reads the settings file only,
    mints no token — used to choose the resolver order, not to make a request."""
    cid, secret = _igdb_creds()
    return bool(cid and secret)


def _igdb_token_sync(client_id: str, client_secret: str) -> str:
    """An IGDB app access token, from cache when still valid.

    Twitch's client-credentials tokens last ~60 days, so minting one per request
    would be both slow and rude. The token is cached beside the settings file
    (not IN it: settings are read and rewritten by the frontend, and a token is
    derived state, not a preference) and refreshed once inside a 10-minute
    safety margin. Sent as a form body so the secret never reaches a URL.
    """
    now = time.time()
    try:
        with open(IGDB_TOKEN_FILE, "r", encoding="utf-8") as fh:
            tok = json.load(fh)
        if (tok.get("client_id") == client_id
                and float(tok.get("expires_at", 0)) - 600 > now
                and tok.get("access_token")):
            return str(tok["access_token"])
    except Exception:
        pass

    if not _ssl_verifies():
        raise RuntimeError(
            "IGDB credentials weren't sent: this device can't verify security "
            "certificates (no usable CA bundle)")

    body = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "client_credentials",
    }).encode("ascii")
    req = urllib.request.Request(
        IGDB_TOKEN_URL, data=body, method="POST",
        headers={"User-Agent": USER_AGENT,
                 "Content-Type": "application/x-www-form-urlencoded",
                 "Accept": "application/json"})
    with _IGDB_OPENER.open(req, timeout=REQUEST_TIMEOUT) as resp:
        got = json.loads(resp.read(MAX_RESPONSE_BYTES + 1).decode("utf-8", "replace"))

    token = str(got.get("access_token") or "")
    if not token:
        raise RuntimeError("no access_token in the token response")
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        # 0600 from creation, as set_settings does: open(..., "w") would use
        # 0666 & ~umask. This file holds a live ~60-day bearer token. The chmod
        # stays because O_CREAT's mode does not apply to an existing file, so it
        # is what repairs a token written by an older build.
        fd = os.open(IGDB_TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"client_id": client_id, "access_token": token,
                       "expires_at": now + float(got.get("expires_in") or 0)}, fh)
        os.chmod(IGDB_TOKEN_FILE, 0o600)
    except Exception:
        pass  # a token we cannot cache still works for this request
    return token


def _secure_delete(path: str) -> bool:
    """Overwrite a file's bytes, then unlink it. True if a file was there.

    Used for the two files that carry IGDB credential material. Plain os.remove
    drops the directory entry and leaves the contents in free space, so a secret
    stays readable to anything that can read the raw device until those blocks
    are reused.

    Best effort, and deliberately not described as more: on a copy-on-write or
    journalling filesystem the overwrite can land on fresh blocks, and an SSD
    doing wear levelling may never touch the originals at all. It removes every
    copy this plugin can reach. Regenerating the secret in the Twitch developer
    console is the only revocation that does not depend on the storage layer.
    """
    try:
        size = os.path.getsize(path)
    except Exception:
        size = 0
    if size:
        try:
            fd = os.open(path, os.O_WRONLY)
            try:
                os.write(fd, b"\0" * size)
                os.fsync(fd)
            finally:
                os.close(fd)
        except Exception:
            pass
    try:
        os.remove(path)
        return True
    except Exception:
        return False


def _igdb_forget_token() -> None:
    """Drop the cached token — called when the credentials change."""
    _secure_delete(IGDB_TOKEN_FILE)


def _igdb_post_sync(endpoint: str, body: str, client_id: str, token: str):
    """One POST against IGDB v4. Returns the decoded list (IGDB always answers
    with an array). Apicalypse bodies are plain text, not JSON."""
    if not _ssl_verifies():
        raise RuntimeError(
            "IGDB credentials weren't sent: this device can't verify security "
            "certificates (no usable CA bundle)")

    req = urllib.request.Request(
        f"{IGDB_API}/{endpoint}", data=body.encode("utf-8"), method="POST",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                 "Content-Type": "text/plain",
                 "Client-ID": client_id, "Authorization": f"Bearer {token}"})
    with _IGDB_OPENER.open(req, timeout=REQUEST_TIMEOUT) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1).decode("utf-8", "replace")
    if len(raw.encode("utf-8", "ignore")) > MAX_RESPONSE_BYTES:
        raise ValueError("IGDB response exceeds the size limit")
    return json.loads(raw)


def _hasheous_app_key() -> str:
    """This build's Hasheous app key, or "" when it has none (a local or fork
    build, or a file that doesn't look like a key)."""
    try:
        with open(HASHEOUS_KEY_FILE, "r", encoding="utf-8") as fh:
            key = fh.read(1024).strip()
    except Exception:
        return ""
    return key if _HASHEOUS_KEY_RE.match(key) else ""


def _hasheous_proxy_get_sync(endpoint: str, params: dict, key: str):
    """One keyed GET against Hasheous' IGDB proxy (`endpoint` is "Game" or
    "Company"). The key goes only to hasheous.org, only in its header, over
    verified TLS, and never across a redirect: this is the same no-redirect
    opener the IGDB credentials use, so a 3xx raises instead of forwarding the
    header to wherever Location points."""
    if not _ssl_verifies():
        raise RuntimeError(
            "the Hasheous app key wasn't sent: this device can't verify security "
            "certificates (no usable CA bundle)")
    url = f"{HASHEOUS_PROXY_IGDB}/{endpoint}?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": "application/json",
        "X-Client-API-Key": key})
    with _IGDB_OPENER.open(req, timeout=REQUEST_TIMEOUT) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1).decode("utf-8", "replace")
    if len(raw.encode("utf-8", "ignore")) > MAX_RESPONSE_BYTES:
        raise ValueError("Hasheous response exceeds the size limit")
    return json.loads(raw) if raw.strip() else None


def _from_hasheous_proxy(game: dict) -> dict:
    """A record from Hasheous' IGDB proxy, in the shape IGDB's own API answers
    with, which is what the parsers below read. The proxy expands a list
    reference into {"<id>": {...}, ...} rather than [...], and may serialize
    dates as ISO strings instead of unix seconds."""
    out = {}
    for k, v in game.items():
        if isinstance(v, dict) and v and all(str(x).isdigit() for x in v):
            v = [x for x in v.values() if isinstance(x, dict)]
        out[k] = v
    ts = _igdb_pick(out, "first_release_date")
    if isinstance(ts, str) and not ts.strip().isdigit():
        try:
            dt = datetime.datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            out["first_release_date"] = int(dt.timestamp())
        except Exception:
            pass
    return out


def _igdb_img(image_hash: str, size: str) -> str:
    """A sized IGDB CDN URL. Keyless and public (see the note above)."""
    h = re.sub(r"[^A-Za-z0-9_-]", "", str(image_hash or ""))
    return f"{IGDB_IMG_CDN}/{size}/{h}.jpg" if h else ""


def _igdb_pick(obj, *names):
    """Read the first present key from an IGDB proxy object.

    The proxy is a C# service in front of IGDB's snake_case JSON, and the OpenAPI
    spec types most nested objects as bare `object` — so the exact casing of a
    field is not guaranteed by the contract. Rather than pin one spelling and
    break on the other, try the plausible ones. Unverified against a live keyed
    response (no key available here), so this stays deliberately forgiving.
    """
    if not isinstance(obj, dict):
        return None
    for n in names:
        for cand in (n, n[:1].upper() + n[1:], n[:1].lower() + n[1:],
                     n.replace("_", ""), n.replace("_", "").lower(),
                     "".join(w[:1].upper() + w[1:] for w in n.split("_"))):
            if cand in obj and obj[cand] not in (None, ""):
                return obj[cand]
    return None


def _match_is_stale(rec: dict) -> bool:
    """True when a saved AUTO match predates the current resolver.

    Only auto matches: a "manual" record is the user's explicit choice and a
    "cleared" one is their explicit non-choice, and both must survive upgrades
    untouched.
    """
    if not isinstance(rec, dict):
        return False
    if str(rec.get("source", "auto")) != "auto":
        return False
    try:
        return int(rec.get("gen", 1)) < MATCH_GENERATION
    except Exception:
        return True


def _rec_to_result(rec: dict) -> dict:
    """Map a persisted matches.json record to a resolve_game result. Handles
    Steam matches, non-Steam provider matches (gated by the feature flag), and
    blank/cleared records. Shared by the fast path and the under-lock re-read."""
    sa = rec.get("store_appid")
    if sa:
        return {"ok": True, "store_appid": int(sa), "provider": "steam",
                "provider_id": int(sa), "name": rec.get("name", ""),
                "year": rec.get("year", ""), "source": rec.get("source", "auto"),
                "matched": True, "from_cache": True}
    prov = rec.get("provider")
    if prov and prov != "steam" and rec.get("provider_id") is not None:
        if not _feature_non_steam():
            # Feature turned off after a provider match was saved: behave as
            # unmatched (don't surface non-Steam content) without deleting the
            # record, so re-enabling restores it instantly.
            return {"ok": True, "store_appid": None, "matched": False,
                    "name": "", "year": "", "source": rec.get("source", "auto"),
                    "reason": "\"Look up emulated games\" is off"}
        return {"ok": True, "store_appid": None, "provider": prov,
                "provider_id": rec.get("provider_id"), "platform": rec.get("platform", ""),
                "name": rec.get("name", ""), "year": rec.get("year", ""),
                "source": rec.get("source", "auto"), "matched": True, "from_cache": True}
    # Blank/"cleared" record: stay unmatched, never auto-search over it.
    return {"ok": True, "store_appid": None, "matched": False, "name": "", "year": "",
            "source": rec.get("source", "cleared"), "reason": "cleared"}


def _year_from(release_date: str) -> str:
    m = re.search(r"\b(\d{4})\b", str(release_date or ""))
    return m.group(1) if m else ""


def _norm_title(s) -> str:
    # Accents folded first ("Pokémon" is "Pokemon"), not dropped with the rest
    # of what isn't a-z0-9 ("pok mon").
    s = unicodedata.normalize("NFKD", re.sub(r"[™®©]", "", str(s or "")))  # ™ ® ©
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _best_match(title: str, items: list):
    """Pick the store search result for a title. Exact normalized-title match
    wins; otherwise the top result (storesearch is already relevance-ranked)."""
    if not items:
        return None
    nt = _norm_title(title)
    if nt:
        for it in items:
            if _norm_title(it.get("name")) == nt:
                return it
    return items[0]


# --- The system a non-Steam shortcut's game is for ------------------------- #
# A shortcut that launches an emulator says which system its game is for: by
# the ROM's file extension, by the ROM folder (EmuDeck, RetroDECK and ES-DE
# name them after the system), or by the emulator itself. Hasheous and IGDB
# list one title on many systems ("Link's Awakening" is a Game Boy, Game Boy
# Color, 3DS and Switch game), and Hasheous has next to no Switch games at all,
# so without the system a Switch game can be matched to a Game Boy dump or an
# N64 rom hack. Only the system's name leaves the device (as the platform
# filter of a Hasheous search); the shortcut's paths never do.
#
# Names are IGDB's. Each entry: the Hasheous search filters (substrings of its
# platform names, which come in several naming families, e.g. "SNES/Super
# Famicom" and "Nintendo - Super Nintendo Entertainment System"), a pattern
# that recognises the platform in either service's names, and the near-misses
# it must not take ("Game Boy Color" is not the Game Boy, "Megadrive 32X" is
# not the Mega Drive).
_PLATFORMS = {
    "Nintendo Switch": (("Switch",), r"\bswitch\b(?!\s*2\b)", None),
    "Wii U": (("Wii U",), r"\bwii\s*u\b", None),
    "Wii": (("Wii",), r"\bwii\b", r"\bwii\s*u\b"),
    "Nintendo GameCube": (("GameCube",), r"game\s*cube", None),
    "Nintendo 64": (("Nintendo 64",), r"nintendo\s*64|\bn64\b", r"64\s*dd"),
    "Super Nintendo Entertainment System": (
        ("SNES", "Super Nintendo"), r"super\s*nintendo|\bsnes\b|super\s*famicom", None),
    "Nintendo Entertainment System": (
        ("NES", "Famicom"),
        r"\bnes\b|famicom|nintendo\s*entertainment\s*system|family\s*computer",
        r"super|\bsnes\b|disk\s*system"),
    "Family Computer Disk System": (("Disk System", "FDS"), r"disk\s*system|\bfds\b", None),
    "Game Boy": (("Game Boy",), r"game\s*boy", r"colou?r|advance|\bgbc\b|\bgba\b"),
    "Game Boy Color": (("Game Boy Color",), r"game\s*boy\s*colou?r|\bgbc\b", None),
    "Game Boy Advance": (("Game Boy Advance",), r"game\s*boy\s*advance|\bgba\b", None),
    "Nintendo DS": (("Nintendo DS",), r"nintendo\s*dsi?\b|\bnds\b", r"3ds"),
    "Nintendo 3DS": (("3DS",), r"3ds", None),
    "Virtual Boy": (("Virtual Boy",), r"virtual\s*boy", None),
    "PlayStation": (
        ("PlayStation",),
        r"playstation(?!\s*(?:[2-5]|portable|vita|network|move|vr))|\bpsx\b|\bps1\b|\bps\s*one\b",
        None),
    "PlayStation 2": (("PlayStation 2",), r"playstation\s*2|\bps2\b", None),
    "PlayStation 3": (("PlayStation 3",), r"playstation\s*3|\bps3\b", None),
    "PlayStation Portable": (("PlayStation Portable", "PSP"), r"playstation\s*portable|\bpsp\b", None),
    "PlayStation Vita": (("Vita",), r"\bvita\b", None),
    "Xbox": (("Xbox",), r"\bxbox\b(?!\s*(?:360|one|series))", None),
    "Xbox 360": (("Xbox 360",), r"xbox\s*360", None),
    "Sega Mega Drive/Genesis": (
        ("Mega Drive", "Genesis"), r"mega\s*-?\s*drive|genesis", r"32x|mega\s*-?\s*cd|\bcd\b"),
    "Sega Master System/Mark III": (("Master System",), r"master\s*system|mark\s*iii", None),
    "Sega Game Gear": (("Game Gear",), r"game\s*gear", None),
    "Sega CD": (("Sega CD", "Mega-CD"), r"mega\s*-?\s*cd|sega\s*cd", None),
    "Sega 32X": (("32X",), r"\b32x\b", None),
    "Sega Saturn": (("Saturn",), r"\bsaturn\b", None),
    "Dreamcast": (("Dreamcast",), r"dreamcast", None),
    "TurboGrafx-16/PC Engine": (("PC Engine", "TurboGrafx"), r"pc\s*engine|turbo\s*grafx", None),
    "Atari 2600": (("2600",), r"\b2600\b", None),
}
# IGDB's platform ids, for the search Hasheous runs on IGDB per platform. The
# NES has two: Japan's Famicom is a platform of its own there.
_IGDB_PLATFORM_IDS = {
    "Nintendo Switch": (130,), "Wii U": (41,), "Wii": (5,), "Nintendo GameCube": (21,),
    "Nintendo 64": (4,), "Super Nintendo Entertainment System": (19,),
    "Nintendo Entertainment System": (18, 99), "Family Computer Disk System": (51,),
    "Game Boy": (33,), "Game Boy Color": (22,), "Game Boy Advance": (24,),
    "Nintendo DS": (20,), "Nintendo 3DS": (37,), "Virtual Boy": (87,),
    "PlayStation": (7,), "PlayStation 2": (8,), "PlayStation 3": (9,),
    "PlayStation Portable": (38,), "PlayStation Vita": (46,), "Xbox": (11,), "Xbox 360": (12,),
    "Sega Mega Drive/Genesis": (29,), "Sega Master System/Mark III": (64,),
    "Sega Game Gear": (35,), "Sega CD": (78,), "Sega 32X": (30,), "Sega Saturn": (32,),
    "Dreamcast": (23,), "TurboGrafx-16/PC Engine": (86,), "Atari 2600": (59,),
}

_PLATFORM_RE = {name: (re.compile(inc), re.compile(exc) if exc else None)
                for name, (_f, inc, exc) in _PLATFORMS.items()}

_P_SWITCH, _P_WIIU, _P_WII, _P_GC = ("Nintendo Switch",), ("Wii U",), ("Wii",), ("Nintendo GameCube",)
_P_N64, _P_SNES = ("Nintendo 64",), ("Super Nintendo Entertainment System",)
_P_NES, _P_FDS = ("Nintendo Entertainment System",), ("Family Computer Disk System",)
_P_GB, _P_GBC, _P_GBA = ("Game Boy",), ("Game Boy Color",), ("Game Boy Advance",)
_P_DS, _P_3DS, _P_VB = ("Nintendo DS",), ("Nintendo 3DS",), ("Virtual Boy",)
_P_PS1, _P_PS2, _P_PS3 = ("PlayStation",), ("PlayStation 2",), ("PlayStation 3",)
_P_PSP, _P_VITA = ("PlayStation Portable",), ("PlayStation Vita",)
_P_XBOX, _P_X360 = ("Xbox",), ("Xbox 360",)
_P_MD, _P_SMS, _P_GG = ("Sega Mega Drive/Genesis",), ("Sega Master System/Mark III",), ("Sega Game Gear",)
_P_SCD, _P_32X, _P_SAT, _P_DC = ("Sega CD",), ("Sega 32X",), ("Sega Saturn",), ("Dreamcast",)
_P_PCE, _P_2600 = ("TurboGrafx-16/PC Engine",), ("Atari 2600",)

# ROM file extension -> systems. Only extensions that name a system: disc
# images (.iso .chd .cue .bin .m3u) fit many and are left to the folder or the
# emulator, and .wad is both a Wii channel and a Doom WAD.
_PLATFORM_EXT = {
    "nsp": _P_SWITCH, "nsz": _P_SWITCH, "xci": _P_SWITCH, "xcz": _P_SWITCH,
    "nca": _P_SWITCH, "nro": _P_SWITCH,
    "wua": _P_WIIU, "wux": _P_WIIU, "wud": _P_WIIU, "rpx": _P_WIIU,
    "wbfs": _P_WII, "gcm": _P_GC,
    "rvz": _P_GC + _P_WII, "gcz": _P_GC + _P_WII, "ciso": _P_GC + _P_WII,
    "z64": _P_N64, "n64": _P_N64, "v64": _P_N64,
    "sfc": _P_SNES, "smc": _P_SNES, "fig": _P_SNES, "swc": _P_SNES,
    "nes": _P_NES, "unf": _P_NES, "unif": _P_NES, "fds": _P_FDS,
    "gb": _P_GB, "gbc": _P_GBC, "gba": _P_GBA,
    "nds": _P_DS, "3ds": _P_3DS, "cia": _P_3DS, "cci": _P_3DS, "cxi": _P_3DS, "3dsx": _P_3DS,
    "vb": _P_VB, "vboy": _P_VB,
    "cso": _P_PSP, "pbp": _P_PSP + _P_PS1,
    "xbe": _P_XBOX, "xex": _P_X360,
    "md": _P_MD, "gen": _P_MD, "smd": _P_MD, "sms": _P_SMS, "gg": _P_GG, "32x": _P_32X,
    "cdi": _P_DC, "gdi": _P_DC, "pce": _P_PCE, "sgx": _P_PCE, "a26": _P_2600,
}
# Files that are a game but don't name its system: they still mark which
# argument is the ROM (its folder is the next clue, and its name is no clue to
# the emulator: "Dolphin Island.gba" is not a Dolphin game).
_ROMISH_EXT = frozenset(_PLATFORM_EXT) | {
    "iso", "chd", "cue", "bin", "img", "m3u", "ecm", "mdf", "zip", "7z", "elf", "dol"}

# ROM folder -> systems, compared with case and punctuation dropped. EmuDeck,
# RetroDECK, ES-DE and Batocera names, plus common spelled-out ones. Two-letter
# names that are also everyday folder names (dc, ds, gg) are left out.
_PLATFORM_DIR = {
    "switch": _P_SWITCH, "nintendoswitch": _P_SWITCH,
    "wiiu": _P_WIIU, "wii": _P_WII, "gc": _P_GC, "ngc": _P_GC, "gamecube": _P_GC,
    "nintendogamecube": _P_GC, "n64": _P_N64, "nintendo64": _P_N64,
    "snes": _P_SNES, "sfc": _P_SNES, "snesna": _P_SNES, "supernintendo": _P_SNES,
    "superfamicom": _P_SNES, "nes": _P_NES, "famicom": _P_NES, "fds": _P_FDS,
    "gb": _P_GB, "gameboy": _P_GB, "gbc": _P_GBC, "gameboycolor": _P_GBC,
    "gba": _P_GBA, "gameboyadvance": _P_GBA, "nds": _P_DS, "nintendods": _P_DS,
    "n3ds": _P_3DS, "3ds": _P_3DS, "nintendo3ds": _P_3DS, "virtualboy": _P_VB,
    "psx": _P_PS1, "ps1": _P_PS1, "playstation": _P_PS1, "ps2": _P_PS2,
    "playstation2": _P_PS2, "ps3": _P_PS3, "playstation3": _P_PS3, "psp": _P_PSP,
    "psvita": _P_VITA, "vita": _P_VITA, "xbox": _P_XBOX, "xbox360": _P_X360,
    "genesis": _P_MD, "megadrive": _P_MD, "mastersystem": _P_SMS, "gamegear": _P_GG,
    "segacd": _P_SCD, "megacd": _P_SCD, "sega32x": _P_32X, "32x": _P_32X,
    "saturn": _P_SAT, "dreamcast": _P_DC, "pcengine": _P_PCE, "tg16": _P_PCE,
    "turbografx16": _P_PCE, "atari2600": _P_2600,
}

# Emulator -> systems, matched in file names only (an emulator's binary,
# launcher script, Flatpak ID or RetroArch core), never in folder names, where
# a user name could pass for one. First match wins, so Slippi (a Dolphin build
# that only plays GameCube games) comes before Dolphin.
_PLATFORM_EMU = tuple((re.compile(pat), systems) for pat, systems in (
    (r"ryujinx|ryubing|yuzu|suyu|sudachi|citron|torzu|kenji-?nx|(?<![a-z0-9])eden(?![a-z])",
     _P_SWITCH),
    (r"cemu", _P_WIIU),
    (r"slippi", _P_GC),
    (r"dolphin|primehack", _P_GC + _P_WII),
    (r"citra|lime3ds|azahar|panda3ds|mandarine", _P_3DS),
    (r"melonds|desmume|drastic|noods", _P_DS),
    (r"gpsp", _P_GBA),
    (r"mgba|vbam|vba-m|vba_next|visualboyadvance|skyemu", _P_GBA + _P_GBC + _P_GB),
    (r"gambatte|sameboy|gearboy|tgbdual", _P_GB + _P_GBC),
    (r"snes9x|bsnes|mesen-s|supafaust", _P_SNES),
    (r"nestopia|fceumm|fceux|punes|quicknes", _P_NES + _P_FDS),
    (r"mupen64|simple64|parallel_n64|project64|rosalie|gopher64|(?<![a-z0-9])rmg(?![a-z])",
     _P_N64),
    (r"duckstation|swanstation|pcsx_rearmed|pcsx-rearmed|pcsx-redux|pcsxr|beetle_psx"
     r"|mednafen_psx|epsxe", _P_PS1),
    (r"pcsx2|aethersx2|nethersx2|(?<![a-z0-9])play_libretro", _P_PS2),
    (r"rpcs3", _P_PS3),
    (r"ppsspp", _P_PSP),
    (r"vita3k", _P_VITA),
    (r"xemu", _P_XBOX),
    (r"xenia", _P_X360),
    (r"flycast|redream|reicast", _P_DC),
    (r"yabause|kronos|yaba_?sanshiro|mednafen_saturn|beetle_saturn", _P_SAT),
    (r"blastem", _P_MD),
    (r"genesis_plus_gx|genesis-plus-gx|picodrive|kega|(?<![a-z0-9])gens(?![a-z])",
     _P_MD + _P_SMS + _P_GG + _P_SCD + _P_32X),
    (r"mednafen_pce|beetle_pce|pce_fast", _P_PCE),
    (r"mednafen_vb|beetle_vb", _P_VB),
    (r"stella", _P_2600),
))


def _platform_name_is(name: str, systems) -> bool:
    """Whether a Hasheous or IGDB platform name is one of `systems`."""
    low = str(name or "").lower()
    for s in systems:
        inc, exc = _PLATFORM_RE.get(s, (None, None))
        if inc is not None and inc.search(low) and not (exc is not None and exc.search(low)):
            return True
    return False


def _platforms_from_hint(hint) -> tuple:
    """A platform hint ("Nintendo GameCube|Wii", or free text such as "Sega
    Mega Drive") -> the systems it names, in table order."""
    named = set()
    for part in str(hint or "").split("|"):
        part = part.strip()
        if not part:
            continue
        if part in _PLATFORMS:
            named.add(part)
        else:
            named.update(p for p in _PLATFORMS if _platform_name_is(part, (p,)))
    return tuple(p for p in _PLATFORMS if p in named)


def _search_title(title) -> str:
    """A shortcut's title as a search for Hasheous' IGDB proxy, which writes it
    into an IGDB query verbatim: region and version tags in brackets dropped
    ("Super Mario Odyssey [0100000000010000]"), and the characters that would
    end or extend that query (quotes, backslashes, semicolons) blanked."""
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", " ", str(title or ""))
    s = re.sub(r'["\\;]', " ", s)
    return re.sub(r"\s+", " ", s).strip()[:120]


def _igdb_is_addon(game) -> bool:
    """Whether an IGDB game is an add-on (DLC, expansion, bundle, mod, episode,
    season, pack or update) rather than a game: standalone expansions, remakes,
    remasters and ports count as games. Reads game_type, or the older category,
    as an id or an object."""
    kind = _igdb_pick(game, "game_type", "category")
    if isinstance(kind, dict):
        kind = _igdb_pick(kind, "id")
    try:
        return int(kind or 0) in (1, 2, 3, 5, 6, 7, 13, 14)
    except (TypeError, ValueError):
        return False


def _igdb_parent_id(game) -> int:
    """The IGDB id of the game an entry stands for: the game it is an edition
    of (Special, Deluxe, Game of the Year...: version_parent), or, for an
    add-on, the game it adds to (parent_game). 0 when it is a game of its own;
    the proxy writes a missing id as 0, IGDB as null."""
    for field, applies in (("version_parent", True), ("parent_game", _igdb_is_addon(game))):
        if not applies:
            continue
        value = _igdb_pick(game, field)
        if isinstance(value, dict):
            value = _igdb_pick(value, "id")
        try:
            value = int(value or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return value
    return 0


def _launch_tokens(s: str) -> list:
    """A command line's arguments, quoted or not, with Windows separators made
    forward slashes."""
    s = str(s or "").replace("\\", "/")
    return [a or b or c for a, b, c in re.findall(r'"([^"]*)"|\'([^\']*)\'|(\S+)', s)]


def _detect_platform(launch) -> tuple:
    """The systems a non-Steam shortcut's game can be for, from its launch
    command ({"exe", "args", "dir"}, as Steam stores them): () when it doesn't
    say. The ROM's extension is the strongest clue, then its folder, then the
    emulator; a later clue only narrows an earlier one, and one that
    contradicts it is ignored."""
    if not isinstance(launch, dict):
        return ()
    exe = str(launch.get("exe") or "")[:4096]
    args = str(launch.get("args") or "")[:8192]
    start = str(launch.get("dir") or "")[:4096]
    by_ext, by_dir, names = set(), set(), []
    for tok in _launch_tokens(exe) + _launch_tokens(args):
        path = tok.strip().rstrip("/")
        base = path.rsplit("/", 1)[-1].lower()
        ext = base.rsplit(".", 1)[-1] if "." in base else ""
        if ext not in _ROMISH_EXT:
            names.append(base)
            continue
        by_ext.update(_PLATFORM_EXT.get(ext, ()))
        dirs = [re.sub(r"[^a-z0-9]", "", d.lower()) for d in path.split("/")[:-1]]
        after_roms = [dirs[i + 1] for i in range(len(dirs) - 1) if dirs[i] in ("roms", "rom")]
        for d in (after_roms or dirs[-2:]):
            by_dir.update(_PLATFORM_DIR.get(d, ()))
    names.append(start.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower())
    haystack = " ".join(names)
    by_emu = next((set(systems) for pat, systems in _PLATFORM_EMU if pat.search(haystack)), set())
    found = set()
    for clue in (by_ext, by_dir, by_emu):
        if not clue:
            continue
        if not found:
            found = set(clue)
        elif found & clue:
            found &= clue
    return tuple(p for p in _PLATFORMS if p in found)


def _match_needs_redo(rec, hint: str) -> bool:
    """Whether a saved match should be worked out again: an AUTO match from an
    older resolver, or an AUTO non-Steam match made before the shortcut's
    system was known (or under another one). Manual and cleared records are
    decisions, never redone, and an unknown system redoes nothing."""
    if _match_is_stale(rec):
        return True
    # With non-Steam sources off, a provider match is kept untouched (shown as
    # unmatched) so turning them back on restores it.
    return (bool(hint) and isinstance(rec, dict)
            and str(rec.get("source", "auto")) == "auto"
            and rec.get("provider") in ("hasheous", "igdb")
            and str(rec.get("hint") or "") != hint
            and _feature_non_steam())


def _parse_appid(s):
    """Accept a numeric appid OR a Steam store URL (…/app/<id>/…)."""
    s = str(s or "").strip()
    m = re.search(r"/app/(\d+)", s)
    if m:
        return int(m.group(1))
    if s.isdigit():
        return int(s)
    m = re.search(r"\b(\d{3,})\b", s)  # bare number embedded in other text
    return int(m.group(1)) if m else None


def _parse_ref(s):
    """A user-typed source reference -> (provider, id), or (None, None).

    Deliberately an extension of _parse_appid rather than a second input: the
    QAM already has one field for "where does this panel get its content", and
    a bare number keeps meaning a Steam appid exactly as before. The prefix is
    only needed to say "not Steam".

        730                      -> ("steam", 730)      (unchanged)
        store.steampowered.com/app/730/  -> ("steam", 730)      (unchanged)
        igdb:1103 / igdb 1103    -> ("igdb", 1103)
        igdb.com/games/super-metroid     -> ("igdb", 0)  slug, caller resolves
        hasheous:6292            -> ("hasheous", 6292)
    """
    s = str(s or "").strip()
    if not s:
        return (None, None)
    m = re.match(r"(?i)^(igdb|hasheous|steam)\s*[:/#]?\s*(\d+)$", s)
    if m:
        return (m.group(1).lower(), int(m.group(2)))
    if re.search(r"(?i)\bigdb\.com/games/", s):
        return ("igdb", 0)          # a slug; resolved by search, not by id
    if re.search(r"(?i)hasheous\.org", s):
        m = re.search(r"/(\d+)", s)
        return ("hasheous", int(m.group(1))) if m else (None, None)
    appid = _parse_appid(s)
    return ("steam", appid) if appid else (None, None)


def _igdb_slug(s):
    """The slug out of an igdb.com/games/<slug> URL, for a by-name lookup."""
    m = re.search(r"(?i)igdb\.com/games/([A-Za-z0-9\-_]+)", str(s or ""))
    return m.group(1).replace("-", " ") if m else ""


# --------------------------------------------------------------------------- #
# Text helpers: HTML sanitize + BBCODE -> HTML
# --------------------------------------------------------------------------- #
_GITHUB_HOSTS = frozenset((
    "github.com", "api.github.com", "objects.githubusercontent.com",
    "release-assets.githubusercontent.com", "codeload.github.com",
))


def _plain_url(u) -> str:
    """u, stripped, or "" if it holds a backslash, whitespace or a control
    character. urlsplit reads "\\" as an ordinary character (part of the
    userinfo or host), while browsers, CEF included, read it as "/". So a URL
    that puts another host, then a backslash, before "@github.com/" passes a
    host check here and loads that other host there. A real URL never needs any
    of these unencoded."""
    s = str(u or "").strip()
    if "\\" in s or any(ord(c) <= 0x20 or ord(c) == 0x7F for c in s):
        return ""
    return s


def _github_url(u) -> str:
    """A URL from the release API, or "" if it is not plainly GitHub over https.

    check_update's result is handed to Navigation.NavigateToExternalWeb and shown
    as the place to download a new build, so whoever controls that JSON chooses
    where the user is sent. Pin it to https and to GitHub's own hosts rather than
    trusting the field.
    """
    s = _plain_url(u)
    try:
        parts = urllib.parse.urlsplit(s)
    except Exception:
        return ""
    if parts.scheme != "https" or parts.hostname is None:
        return ""
    return s if parts.hostname.lower() in _GITHUB_HOSTS else ""


def _pinned_url(u, hosts) -> str:
    """A URL, or "" unless it is https on one of `hosts`.

    Shared by every fetch that follows a link SCRAPED from a third-party
    page's own HTML rather than built from a constant we wrote (e.g. an
    article href from a perfectly-nintendo.com search result): that source
    could, by compromise, mistake or a future redesign, hand back a link to
    any host. Redirects are
    pinned the same way, by _PinnedRedirect.
    """
    s = _plain_url(u)
    try:
        parts = urllib.parse.urlsplit(s)
        port = parts.port
    except Exception:
        return ""
    if (parts.scheme != "https" or port not in (None, 443)
            or parts.username or parts.password or parts.hostname is None):
        return ""
    return s if parts.hostname.lower() in hosts else ""


class _PinnedRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to https on the same pinned hosts (the default
    opener follows one anywhere)."""

    def __init__(self, hosts):
        super().__init__()
        self._hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _pinned_url(newurl, self._hosts):
            raise ValueError(f"{urllib.parse.urlsplit(req.full_url).netloc} redirected "
                             f"outside its pinned site")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _pinned_opener(hosts):
    return urllib.request.build_opener(
        _PinnedRedirect(hosts), urllib.request.HTTPSHandler(context=_SSL_CTX))


# --------------------------------------------------------------------------- #
# In-plugin installs
# --------------------------------------------------------------------------- #
# EnhancedGV installs its releases through Decky Loader's own installer, the one
# Decky's store uses: Decky asks the user to confirm in its own dialog, swaps the
# plugin in place and reloads it. Nobody downloads a zip by hand.
#
# Decky checks the zip's SHA-256 only AFTER it has removed the installed copy, so
# a download that fails that check leaves no plugin at all. So the backend fetches
# the release itself first, checks it against the SHA-256 GitHub recorded when CI
# uploaded it, checks it is an EnhancedGV package of the version asked for, and
# hands Decky that local file with the same hash. Decky reads a file:// artifact
# into memory before it uninstalls anything.
RELEASES_API = "https://api.github.com/repos/Featherwolf/EnhancedGV/releases"
RELEASE_DOWNLOAD_PREFIX = "https://github.com/Featherwolf/EnhancedGV/releases/download/"
PLUGIN_NAME = "EnhancedGV"
RELEASE_ASSET = "EnhancedGV.zip"
_RELEASE_TAG_RE = re.compile(r"v\d{1,4}\.\d{1,4}\.\d{1,4}(?:-(?:alpha|beta|rc)\.\d{1,4})?")
_SHA256_DIGEST_RE = re.compile(r"sha256:([0-9a-f]{64})")
# github.com answers a release download with a redirect to its asset storage.
_RELEASE_STORAGE_HOSTS = frozenset((
    "objects.githubusercontent.com", "release-assets.githubusercontent.com",
))
RELEASE_ZIP_MAX_BYTES = 32 * 1024 * 1024
RELEASE_UNPACKED_MAX_BYTES = 128 * 1024 * 1024
RELEASE_MAX_ENTRIES = 2000
# Older builds call the review endpoint Steam retired (see
# check_reviews_endpoint.py), so they are not offered.
RELEASE_MIN_INSTALLABLE = "0.20.0"
# The first build with this installer. Going back past it means the next
# update is a manual one again, and the version list says so.
RELEASE_FIRST_SELF_UPDATE = "0.21.0-beta.2"
UPDATE_DIR = os.path.join(CACHE_DIR, "update")
# Decky Loader's PluginInstallType.
INSTALL_REINSTALL, INSTALL_UPDATE, INSTALL_DOWNGRADE = 1, 2, 3


def _release_zip_url(tag: str) -> str:
    return f"{RELEASE_DOWNLOAD_PREFIX}{tag}/{RELEASE_ASSET}"


def _is_release_storage_url(u) -> bool:
    """Whether u is GitHub's asset storage over plain https: the only place a
    release download may be redirected to."""
    s = _plain_url(u)
    try:
        parts = urllib.parse.urlsplit(s)
        port = parts.port
    except Exception:
        return False
    return (parts.scheme == "https" and port in (None, 443)
            and not parts.username and not parts.password
            and (parts.hostname or "").lower() in _RELEASE_STORAGE_HOSTS)


class _ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a release download only into GitHub's asset storage."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_release_storage_url(newurl):
            raise ValueError("GitHub redirected the download somewhere unexpected")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_RELEASE_OPENER = urllib.request.build_opener(
    _ReleaseRedirect, urllib.request.HTTPSHandler(context=_SSL_CTX))


def _release_asset(rel, tag: str):
    """(download URL, sha256 hex) of a release's EnhancedGV.zip, or None unless
    it is exactly this repository's asset for this tag with a recorded digest."""
    if not isinstance(rel, dict) or rel.get("draft") or rel.get("tag_name") != tag:
        return None
    for a in rel.get("assets") or []:
        if not isinstance(a, dict) or a.get("name") != RELEASE_ASSET:
            continue
        if a.get("state", "uploaded") != "uploaded":
            return None
        url = str(a.get("browser_download_url") or "")
        m = _SHA256_DIGEST_RE.fullmatch(str(a.get("digest") or ""))
        size = a.get("size")
        if url != _release_zip_url(tag) or not m:
            return None
        if isinstance(size, int) and size > RELEASE_ZIP_MAX_BYTES:
            return None
        return url, m.group(1)
    return None


def _download_release(url: str) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    with _RELEASE_OPENER.open(req, timeout=REQUEST_TIMEOUT) as resp:
        final = resp.geturl()
        if final != url and not _is_release_storage_url(final):
            raise ValueError("the download ended somewhere other than GitHub")
        data = resp.read(RELEASE_ZIP_MAX_BYTES + 1)
    if len(data) > RELEASE_ZIP_MAX_BYTES:
        raise ValueError("the download is larger than any EnhancedGV release")
    return data


def _release_zip_problem(data: bytes, version: str) -> str:
    """"" when data is an installable EnhancedGV package of this version, else
    what is wrong with it. Decky unzips into its plugins folder as root, so every
    path must sit inside one EnhancedGV/ folder."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
    except Exception:
        return "the download isn't a zip file"
    if not infos or len(infos) > RELEASE_MAX_ENTRIES:
        return "the zip doesn't look like an EnhancedGV package"
    prefix = PLUGIN_NAME + "/"
    for info in infos:
        name = info.filename
        if (not name.startswith(prefix) or "\\" in name or "\x00" in name
                or ".." in name.split("/")):
            return "the zip holds a file outside the EnhancedGV folder"
    if sum(i.file_size for i in infos) > RELEASE_UNPACKED_MAX_BYTES:
        return "the zip unpacks larger than any EnhancedGV release"
    names = {i.filename for i in infos}
    for need in ("plugin.json", "main.py", "dist/index.js"):
        if prefix + need not in names:
            return f"the zip has no {need}"
    try:
        meta = json.loads(zf.read(prefix + "plugin.json").decode("utf-8"))
    except Exception:
        return "the zip's plugin.json can't be read"
    if not isinstance(meta, dict) or meta.get("name") != PLUGIN_NAME:
        return "the zip isn't EnhancedGV"
    if str(meta.get("version", "")).lstrip("v") != version:
        return "the zip's version doesn't match the release"
    return ""


def _clear_staged_releases() -> int:
    removed = 0
    try:
        names = os.listdir(UPDATE_DIR)
    except OSError:
        return 0
    for name in names:
        if name.startswith(PLUGIN_NAME + "-") and name.endswith((".zip", ".zip.part")):
            try:
                os.remove(os.path.join(UPDATE_DIR, name))
                removed += 1
            except OSError:
                pass
    return removed


def _prepare_release_sync(tag: str) -> dict:
    """Fetch and check one release, and stage it for Decky's installer."""
    if not _ssl_verifies():
        return {"ok": False, "error": "This device can't verify GitHub's certificate, "
                                      "so EnhancedGV won't install from here. Install "
                                      "the zip by hand instead."}
    # One preparation at a time: whatever an earlier one staged is dropped, so
    # a refused download never leaves an older file behind for Decky.
    _clear_staged_releases()
    asset = _release_asset(_http_get_json(f"{RELEASES_API}/tags/{tag}"), tag)
    if asset is None:
        return {"ok": False, "error": f"{tag} has no installable EnhancedGV.zip."}
    url, digest = asset
    data = _download_release(url)
    if hashlib.sha256(data).hexdigest() != digest:
        return {"ok": False, "error": "The download doesn't match the checksum GitHub "
                                      "recorded for it. Nothing was installed."}
    version = tag[1:]
    problem = _release_zip_problem(data, version)
    if problem:
        return {"ok": False, "error": f"Not installing {tag}: {problem}."}
    os.makedirs(UPDATE_DIR, exist_ok=True)
    path = os.path.join(UPDATE_DIR, f"{PLUGIN_NAME}-{version}.zip")
    with open(path + ".part", "wb") as fh:
        fh.write(data)
    os.replace(path + ".part", path)
    return {"ok": True, "path": path, "version": version, "hash": digest}


_SCHEME_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.\-]*:")


def _safe_url(u) -> str:
    """Only allow http(s) (and protocol-relative / relative / anchor) URLs in
    HTML rendered via dangerouslySetInnerHTML; neutralize javascript:/data:/
    vbscript:/etc.

    DOES NOT ESCAPE QUOTES. Every caller that interpolates the result into an
    attribute MUST wrap it in html.escape(..., quote=True) — see _filter_attrs
    and _bbcode_to_html.

    Two bugs this has had, both fixed here and covered by tests:
      * ONE unescape pass let `&amp;#106;avascript:` survive as `&#106;...`,
        which the browser then decodes back to `javascript:`. Now unescaped to a
        fixed point.
      * The scheme was derived by splitting on "#" FIRST. Every numeric
        character reference starts with "#", so a single entity truncated the
        string before the colon and the "no colon means relative" branch
        returned a live javascript: URL verbatim. The scheme is now matched
        directly, and any leftover "&" is treated as hostile.
    """
    u = str(u or "")
    for _ in range(8):                      # collapse &amp;#106; -> &#106; -> j
        nxt = html.unescape(u)
        if nxt == u:
            break
        u = nxt
    u = u.strip()
    u = "".join(ch for ch in u if ord(ch) >= 0x20)  # drop TAB/NEWLINE/etc.
    low = u.lower()
    if low.startswith(("http://", "https://", "//", "/", "#", "mailto:")):
        return u
    # Anything carrying a scheme, or an entity we could not resolve, is refused.
    if _SCHEME_RE.match(low) or "&" in u:
        return "#"
    return u


def _steam_media_url(u) -> str:
    """A media URL, or "" unless it is https on a Steam CDN host.

    Every legitimate value here is a steamstatic.com URL. These strings are
    fetched by the frontend (the DASH manifest is fetched and its segment paths
    are resolved relative to it) and a movie with no progressive sources
    AUTO-PLAYS on page open — so an appdetails response that names an arbitrary
    host gets a request series with no user interaction.
    """
    s = _plain_url(u)
    try:
        parts = urllib.parse.urlsplit(s)
    except Exception:
        return ""
    host = (parts.hostname or "").lower()
    if parts.scheme != "https":
        return ""
    return s if host == "steamstatic.com" or host.endswith(".steamstatic.com") else ""


def _safe_ext_url(u) -> str:
    """A URL fit to hand to the Steam client's external browser.

    Stricter than _safe_url on purpose: that one deliberately permits
    protocol-relative, root-relative, anchor and mailto: forms because it guards
    hrefs INSIDE our own HTML. A navigation target must be an absolute http(s)
    URL — `steam://` in particular is a live command channel to the Steam client.
    """
    try:
        parts = urllib.parse.urlsplit(_safe_url(u))
    except Exception:
        return ""
    return parts.geturl() if parts.scheme in ("http", "https") and parts.netloc else ""


# Allowlist HTML sanitizer — replaces the previous regex denylist, which had
# bypasses (e.g. `<svg/onload=…>`, unquoted `href=javascript:…`). Since the
# output is dangerouslySetInnerHTML'd in the Steam UI, we parse and REBUILD the
# HTML from an explicit allowlist: unknown tags are dropped (content kept),
# `on*` handlers and non-http(s) URLs are stripped.
#
# CRITICAL: this whole section must NEVER abort module import. A backend that
# fails to import is dead and every callable hangs ("Backend: NOT RESPONDING",
# observed on-device). So the html.parser import and class definition are
# guarded — if they fail for any reason on Decky's bundled Python, sanitizing
# falls back to a conservative regex strip and the backend still starts.
try:
    from html.parser import HTMLParser as _HTMLParser
except Exception:  # pragma: no cover - defensive
    _HTMLParser = object  # class still defines cleanly; _sanitize_html guards use

_HAVE_HTMLPARSER = _HTMLParser is not object

_ALLOWED_TAGS = {
    "p", "br", "b", "strong", "i", "em", "u", "s", "strike", "sup", "sub",
    "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote",
    "a", "img", "span", "div", "hr", "pre", "code", "table", "thead", "tbody",
    "tr", "td", "th",
    # Steam descriptions embed autoplaying muted <video> clips ("animated
    # graphics") — e.g. some games' ENTIRE About is video, so dropping these
    # left the section blank. picture/source support a <picture> avif+png
    # fallback (see _post_sanitize).
    "video", "source", "picture",
}
_VOID_TAGS = {"br", "img", "hr", "source"}
_URL_ATTRS = {"href", "src", "poster"}
# Layout attrs kept so Steam's descriptions keep their look (centered images,
# sizing) — they can't execute anything. `style` is kept but property-filtered.
# The <video> boolean attrs (autoplay/muted/loop/playsinline) + poster/type make
# the animated clips play like the store page; none can execute anything.
_ALLOWED_ATTRS = {
    "href", "src", "alt", "title", "align", "width", "height", "style",
    "poster", "type", "autoplay", "muted", "loop", "playsinline",
    "controls", "preload",
}
# Inline style properties safe to keep: purely presentational, no external loads
# or overlays. Everything else (position, url(), expression, behavior, @import…)
# is dropped.
_SAFE_STYLE_PROPS = {
    "text-align", "font-weight", "font-style", "text-decoration",
    "margin", "margin-top", "margin-bottom", "margin-left", "margin-right",
    "padding", "padding-top", "padding-bottom", "padding-left", "padding-right",
    "width", "max-width", "height", "max-height", "float", "clear",
    "display", "vertical-align", "line-height", "font-size",
}


def _safe_style(val: str) -> str:
    out = []
    for decl in str(val or "").split(";"):
        if ":" not in decl:
            continue
        prop, _, pval = decl.partition(":")
        prop = prop.strip().lower()
        pval = pval.strip()
        pl = pval.lower()
        if prop not in _SAFE_STYLE_PROPS:
            continue
        # Reject any value that could load or execute (defense in depth).
        if any(bad in pl for bad in ("url(", "expression", "javascript:", "@import", "/*")):
            continue
        if prop in ("position",) or "fixed" in pl or "sticky" in pl:
            continue
        out.append(f"{prop}: {pval}")
    return "; ".join(out)


def _filter_attrs(attrs) -> str:
    """Allowlist + value-filter a list of (name, value) attribute tuples. Shared
    by BOTH sanitizer engines (html.parser class and the regex tokenizer) so the
    security-critical filtering is identical on every runtime."""
    parts = []
    for name, val in attrs:
        name = (name or "").lower()
        if name.startswith("on") or name not in _ALLOWED_ATTRS:
            continue
        val = "" if val is None else str(val)
        if name in _URL_ATTRS:
            val = _safe_url(val)
        elif name == "style":
            val = _safe_style(val)
            if not val:
                continue
        elif name in ("width", "height"):
            # numeric / percentage only
            if not re.match(r"^\d+%?$", val.strip()):
                continue
        parts.append(f' {name}="{html.escape(val, quote=True)}"')
    return "".join(parts)


class _Sanitizer(_HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list = []
        self._open: list = []  # allowed tags we actually emitted (to close)

    def _emit_attrs(self, attrs) -> str:
        return _filter_attrs(attrs)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag not in _ALLOWED_TAGS:
            return  # drop the tag; its text content still flows through
        if tag in _VOID_TAGS:
            self.out.append(f"<{tag}{self._emit_attrs(attrs)}>")
        else:
            self.out.append(f"<{tag}{self._emit_attrs(attrs)}>")
            self._open.append(tag)

    def handle_startendtag(self, tag, attrs):
        # Self-closing form: emit balanced. Void tags stay open (<br>); non-void
        # get an immediate close so nothing is left dangling (<div/> -> <div></div>).
        tag = tag.lower()
        if tag not in _ALLOWED_TAGS:
            return
        open_tag = f"<{tag}{self._emit_attrs(attrs)}>"
        self.out.append(open_tag if tag in _VOID_TAGS else f"{open_tag}</{tag}>")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _VOID_TAGS or tag not in _ALLOWED_TAGS:
            return
        if tag in self._open:
            # Close nested unclosed tags up to and including this one.
            while self._open:
                t = self._open.pop()
                self.out.append(f"</{t}>")
                if t == tag:
                    break

    def handle_data(self, data):
        self.out.append(html.escape(data, quote=False))

    def result(self) -> str:
        while self._open:
            self.out.append(f"</{self._open.pop()}>")
        return "".join(self.out)


# --- html.parser-FREE allowlist sanitizer ----------------------------------- #
# The Decky/SteamOS Python runtime this ships on does NOT provide html.parser
# (importing it fails on device — the whole reason _HAVE_HTMLPARSER exists), so
# on the handheld the old fallback stripped EVERY tag and turned each store
# description into a wall of plain text. This tokenizer is what actually runs
# there: it preserves formatting (br / img / lists / safe styling) while running
# the SAME _filter_attrs / _safe_url / _safe_style filtering as the parser path.
# Proven equivalent to the html.parser output on real Steam HTML and a battery
# of XSS/overlay payloads (parse-the-output live-danger check) — see CHANGELOG
# v0.13.5. Anything it can't parse as a clean tag is escaped to inert text;
# anything it emits as a tag has been attribute-filtered.
# Comments, CDATA and declarations end at their terminator OR the end of the
# input. Without the \Z, an unterminated "<!--" failed to match, finditer moved
# one character on and tried again, rescanning to the end each time: quadratic,
# about 6 s for 64 KB of "<!--" on a desktop, on the event loop. A browser also
# runs an unterminated comment to the end of the document.
_TOKEN_RE = re.compile(
    r"<!--.*?(?:-->|\Z)"                                 # comments
    r"|<!\[CDATA\[.*?(?:\]\]>|\Z)"                       # cdata
    r"|<![^>]*(?:>|\Z)"                                  # doctype/declaration
    r"|<\s*/\s*([a-zA-Z][a-zA-Z0-9]*)\s*>"              # end tag        -> grp1
    r"|<\s*([a-zA-Z][a-zA-Z0-9]*)([^<>]*)>",             # start tag     -> grp2/3
    re.S,
)
# The start-tag branch used to read `((?:\s+[^<>]*?)?)\s*(/?)\s*>`: three
# quantifiers that all match whitespace, overlapping on the same run. On a
# `<`+letter followed by spaces that never reach `>`, the engine tries every
# partition of that run before failing — `"<a" + " "*800` measured at 48.8s on a
# developer machine, and this is the sanitizer that actually runs on the
# handheld (SteamOS's Python has no html.parser). It is fed Steam's
# about_the_game and Hasheous descriptions, on the event loop, so one hostile
# field froze every RPC. One greedy non-overlapping class matches linearly; the
# self-closing slash is now read off the end of the attribute span instead.
_ATTR_RE = re.compile(
    r"([a-zA-Z_:][-a-zA-Z0-9_:.]*)"                     # name
    r"(?:\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s\"'>]+))?"      # optional value
)


def _parse_attrs(s):
    out = []
    for m in _ATTR_RE.finditer(s or ""):
        name = m.group(1)
        raw = m.group(2)
        if raw is None:
            val = None
        elif raw[:1] in ("\"", "'"):
            val = raw[1:-1]
        else:
            val = raw
        if val is not None:
            val = html.unescape(val)
        out.append((name, val))
    return out


def _esc_text(s: str) -> str:
    """Escape a run of TEXT for safe re-insertion. Steam's HTML arrives with
    pre-encoded entities (&amp; &#39; &quot; &lt;), and the regex tokenizer sees
    them raw — so unescape first, THEN re-escape, or `&amp;` becomes
    `&amp;amp;` and renders literally (this mirrors html.parser's
    convert_charrefs). `<`/`>` are always re-escaped, so no markup slips through."""
    return html.escape(html.unescape(s), quote=False)


def _sanitize_html_regex(raw: str) -> str:
    out: list = []
    open_stack: list = []
    pos = 0
    for m in _TOKEN_RE.finditer(raw):
        if m.start() > pos:  # text before this tag
            out.append(_esc_text(raw[pos:m.start()]))
        pos = m.end()
        end_name, start_name = m.group(1), m.group(2)
        if end_name is not None:
            tag = end_name.lower()
            if tag in _VOID_TAGS or tag not in _ALLOWED_TAGS:
                continue
            if tag in open_stack:
                while open_stack:
                    t = open_stack.pop()
                    out.append(f"</{t}>")
                    if t == tag:
                        break
        elif start_name is not None:
            tag = start_name.lower()
            if tag not in _ALLOWED_TAGS:
                continue  # drop tag; inner text still flows through as text
            attrs = m.group(3) or ""
            self_closing = attrs.rstrip().endswith("/")
            if self_closing:
                attrs = attrs.rstrip()[:-1]
            out.append(f"<{tag}{_filter_attrs(_parse_attrs(attrs))}>")
            if tag not in _VOID_TAGS and not self_closing:
                open_stack.append(tag)
        # comments / cdata / doctype -> dropped entirely
    if pos < len(raw):
        out.append(_esc_text(raw[pos:]))
    while open_stack:
        out.append(f"</{open_stack.pop()}>")
    return "".join(out).strip()


# Which engine _sanitize_html actually used last (surfaced in QAM diagnostics so
# the on-device path is verifiable, not guessed).
SANITIZER_ENGINE = "regex" if not _HAVE_HTMLPARSER else "htmlparser?"

# Steam serves store images as <img src="....avif">, but the Steam Deck client
# may not decode AVIF — so the images silently didn't show. The CDN returns the
# ORIGINAL png/jpg when the ".avif" extension is dropped (verified). Rewrite each
# <img> into a <picture> that offers the avif first and falls back to the
# extensionless original: AVIF-capable clients get the small avif, others get the
# png/jpg. POSTER images (".poster.avif") have NO extensionless fallback (404),
# so the negative lookbehind leaves them untouched. Applied to OUR OWN already-
# sanitized output, so the injected <picture>/<source> are not attacker-supplied.
_IMG_AVIF_RE = re.compile(
    r'<img\b([^>]*?)\bsrc="([^"]+?)(?<!\.poster)\.avif((?:\?[^"]*)?)"([^>]*)>'
)


def _post_sanitize(out: str) -> str:
    def repl(m):
        pre, base, q, post = m.group(1), m.group(2), m.group(3), m.group(4)
        if "steamstatic" not in base:
            return m.group(0)  # only trust Steam's CDN for the ext-drop trick
        avif = f"{base}.avif{q}"
        png = f"{base}{q}"  # extensionless -> original png/jpg
        return (
            f'<picture><source srcset="{avif}" type="image/avif">'
            f"<img{pre}src=\"{png}\"{post}></picture>"
        )
    return _IMG_AVIF_RE.sub(repl, out)


def _sanitize_html(raw) -> str:
    """Allowlist-sanitize Steam-supplied HTML (rendered via
    dangerouslySetInnerHTML on the frontend). Unknown/dangerous tags and all
    event handlers / non-http URLs are removed. Uses html.parser when available,
    else the equivalent formatting-preserving regex tokenizer above."""
    global SANITIZER_ENGINE
    if not raw or not isinstance(raw, str):
        return ""
    if len(raw) > MAX_SANITIZE_BYTES:
        # Real store descriptions are a few KB. Truncate rather than hand an
        # unbounded field to the tokenizer.
        raw = raw[:MAX_SANITIZE_BYTES]
    if _HAVE_HTMLPARSER:
        try:
            p = _Sanitizer()
            p.feed(raw)
            p.close()
            SANITIZER_ENGINE = "htmlparser"
            return _post_sanitize(p.result().strip())
        except Exception as exc:
            decky.logger.warning(f"htmlparser sanitize failed, using regex: {exc}")
    # No html.parser on this runtime (the case on the handheld), or it errored:
    # the regex tokenizer PRESERVES formatting instead of flattening to text.
    try:
        SANITIZER_ENGINE = "regex"
        return _post_sanitize(_sanitize_html_regex(raw))
    except Exception as exc:
        # Absolute last resort — should never hit; keep output safe as text.
        decky.logger.warning(f"regex sanitize failed, stripping to text: {exc}")
        SANITIZER_ENGINE = "striptext"
        return _esc_text(re.sub(r"<[^>]*>", "", raw)).strip()


def _expand_clan_images(text: str) -> str:
    text = text.replace("{STEAM_CLAN_IMAGE}", CLAN_IMAGE_BASE)
    text = text.replace("{STEAM_CLAN_LOC_IMAGE}", CLAN_IMAGE_BASE)
    return text


def _bb_arg(s: str) -> str:
    """A BBCode tag argument, without the quotes Steam's event editor adds."""
    return s.strip().strip("\"'").strip()


# Every BBCode tag Steam news uses that isn't rendered below is dropped. Only
# these: any other bracketed text ("[PC]", "[Xbox only]", "[EU]") is part of the
# note, and dropping it made an Xbox-only fix read as if it applied everywhere.
_BB_KNOWN = (r"(?:p|b|i|u|s|strike|h[1-6]|list|olist|quote|code|url|img|hr|table"
             r"|tr|td|th|spoiler|noparse|previewyoutube|expand|video|dynamiclink"
             r"|carousel)")


def _bbcode_to_html(text) -> str:
    """Convert the BBCODE that Steam news `contents` uses into a small, safe
    HTML subset (the result is sanitized again by the caller). Known tags that
    aren't rendered are dropped; other bracketed text is kept as text."""
    if not text or not isinstance(text, str):
        return ""
    # A literal NUL from upstream would forge one of our own placeholder tokens
    # after the escape pass, so it never gets to exist.
    t = _expand_clan_images(text.replace("\x00", ""))
    # Steam writes a literal "[" as "\[". Set it aside before anything reads
    # tags, so "\[ GAMEPLAY ]" is neither parsed nor left with its backslash.
    t = t.replace("\\[", "\x00LB\x00")

    # Images first (before we escape), capture the URL. The event editor
    # writes [img src="URL"][/img]; older posts use [img]URL[/img].
    t = re.sub(r'\[img\s+src="?([^"\]]+)"?[^\]]*\](?:\s*\[/img\])?',
               lambda m: f'\x00IMG\x00{m.group(1).strip()}\x00', t,
               flags=re.IGNORECASE)
    t = re.sub(r"\[img\](.*?)\[/img\]",
               lambda m: f'\x00IMG\x00{m.group(1).strip()}\x00', t,
               flags=re.IGNORECASE | re.DOTALL)
    # Links: [url=x]label[/url] (x often quoted now) and [url]x[/url]
    t = re.sub(r"\[url=([^\]]+)\](.*?)\[/url\]",
               lambda m: f'\x00A\x00{_bb_arg(m.group(1))}\x00{m.group(2)}\x00/A\x00',
               t, flags=re.IGNORECASE | re.DOTALL)
    t = re.sub(r"\[url\](.*?)\[/url\]",
               lambda m: f'\x00A\x00{m.group(1).strip()}\x00{m.group(1).strip()}\x00/A\x00',
               t, flags=re.IGNORECASE | re.DOTALL)

    # Escape everything else so raw user text can't inject markup.
    t = html.escape(t)
    t = t.replace("\x00LB\x00", "&#91;")

    # Restore the tokens we set aside, as real (safe) HTML.
    # html.escape(..., quote=True) is NOT optional here. The URL was stashed as a
    # token BEFORE the escape pass above, so it never went through it, and
    # _safe_url only filters the scheme — it happily returns a value containing a
    # double quote. Without this, [img]https://x/p.png" onerror="…[/img] breaks
    # straight out of the attribute and runs in the Steam UI.
    t = t.replace("\x00/A\x00", "</a>")
    t = re.sub(r"\x00A\x00(.*?)\x00",
               lambda m: '<a href="%s" target="_blank" rel="noreferrer">'
                         % html.escape(_safe_url(m.group(1)), quote=True), t)
    t = re.sub(r"\x00IMG\x00(.*?)\x00",
               lambda m: '<img src="%s" style="max-width:100%%;border-radius:4px;" />'
                         % html.escape(_safe_url(m.group(1)), quote=True), t)

    # Block/inline formatting tags -> HTML.
    replacements = [
        (r"\[p(?:\s[^\]]*)?\]", lambda m: "<p>"), (r"\[/p\]", lambda m: "</p>"),
        (r"\[/?b\]", lambda m: "</b>" if m.group(0)[1] == "/" else "<b>"),
        (r"\[/?i\]", lambda m: "</i>" if m.group(0)[1] == "/" else "<i>"),
        (r"\[/?u\]", lambda m: "</u>" if m.group(0)[1] == "/" else "<u>"),
        (r"\[/?strike\]", lambda m: "</s>" if m.group(0)[1] == "/" else "<s>"),
        (r"\[h1\]", lambda m: "<h3>"), (r"\[/h1\]", lambda m: "</h3>"),
        (r"\[h2\]", lambda m: "<h3>"), (r"\[/h2\]", lambda m: "</h3>"),
        (r"\[h3\]", lambda m: "<h4>"), (r"\[/h3\]", lambda m: "</h4>"),
        (r"\[/?list\]", lambda m: "</ul>" if m.group(0)[1] == "/" else "<ul>"),
        (r"\[/?olist\]", lambda m: "</ol>" if m.group(0)[1] == "/" else "<ol>"),
        (r"\[\*\]", lambda m: "<li>"), (r"\[/\*\]", lambda m: "</li>"),
        (r"\[/?quote(=[^\]]*)?\]",
         lambda m: "</blockquote>" if m.group(0)[1] == "/" else "<blockquote>"),
        (r"\[/?code\]", lambda m: "</code>" if m.group(0)[1] == "/" else "<code>"),
    ]
    for pattern, repl in replacements:
        t = re.sub(pattern, repl, t, flags=re.IGNORECASE)

    # Drop the known tags we don't render (tables, spoilers, embeds...).
    t = re.sub(r"\[/?" + _BB_KNOWN + r"\b[^\]]*\]", "", t, flags=re.IGNORECASE)
    # A newline right after a block tag is source layout, not a line break in
    # the text; as <br> it only adds a blank line.
    t = re.sub(r"(</?(?:p|ul|ol|li|h3|h4|blockquote)>)[ \t]*\r?\n", r"\1", t)
    # Newlines -> <br> (older posts rely on literal newlines).
    t = t.replace("\r\n", "\n").replace("\n", "<br>")
    return t.strip()


# --------------------------------------------------------------------------- #
# Normalizers: raw Steam JSON -> clean shapes the frontend expects
# --------------------------------------------------------------------------- #
def _derive_movie_sources(movie: dict) -> dict:
    """appdetails no longer returns progressive mp4/webm keys (only dash/hls
    manifests). The progressive files still exist on the CDN keyed by the MOVIE
    ID (verified live: cdn.akamai/steam/apps/{movie_id}/movie480.mp4 -> 200,
    video/mp4). The previous thumbnail-path derivation pointed at
    store_item_assets and 404'd every trailer. 480p first: max variants buffer
    too slowly over WiFi and trip playback watchdogs."""
    thumb = movie.get("thumbnail", "") or ""
    mid = movie.get("id")
    candidates = []
    # Legacy API shape (regional/old caches): explicit mp4/webm URL dicts win.
    for key in ("mp4", "webm"):
        v = movie.get(key)
        if isinstance(v, dict):
            for q in ("480", "max"):
                if v.get(q):
                    candidates.append(v[q])
    if mid:
        # VP9 WebM FIRST: royalty-free codec that CEF always decodes. On-device
        # (2026-07-17) every mp4 failed with NotSupportedError while the network
        # fetched them fine at full speed — a Steam client update dropping H.264
        # decode is the prime suspect, and modern movies all have movie480_vp9
        # variants (verified 200 on both hosts); old movies have plain .webm.
        # H.264 mp4s stay as fallbacks for clients where they still work.
        candidates += [
            f"https://video.akamai.steamstatic.com/store_trailers/{mid}/movie480_vp9.webm",
            f"https://cdn.akamai.steamstatic.com/steam/apps/{mid}/movie480_vp9.webm",
            f"https://cdn.akamai.steamstatic.com/steam/apps/{mid}/movie480.webm",
            f"https://video.akamai.steamstatic.com/store_trailers/{mid}/movie480.mp4",
            f"https://cdn.akamai.steamstatic.com/steam/apps/{mid}/movie480.mp4",
            f"https://video.akamai.steamstatic.com/store_trailers/{mid}/movie_max_vp9.webm",
            f"https://cdn.akamai.steamstatic.com/steam/apps/{mid}/movie_max.webm",
            f"https://video.akamai.steamstatic.com/store_trailers/{mid}/movie_max.mp4",
        ]
    # Manifests are NOT playable as a plain <video> src — keep them out of the
    # progressive ladder and expose them separately for the MSE streaming
    # player (Steam's newest uploads are manifest-only: zero progressive files).
    return {
        "id": movie.get("id"),
        "name": movie.get("name", ""),
        "thumb": _steam_media_url(thumb),
        "sources": [c for c in (_steam_media_url(c) for c in candidates) if c],
        "hls": _steam_media_url(movie.get("hls_h264")),
        "dash": _steam_media_url(movie.get("dash_av1") or movie.get("dash_h264")),
    }


def _normalize_appdetails(data: dict) -> dict:
    price = None
    po = data.get("price_overview")
    if isinstance(po, dict):
        price = {
            "final": po.get("final_formatted", ""),
            "initial": po.get("initial_formatted", ""),
            "discount": po.get("discount_percent", 0),
            "is_free": False,
        }
    elif data.get("is_free"):
        price = {"final": "Free To Play", "initial": "", "discount": 0, "is_free": True}

    meta = data.get("metacritic")
    metacritic = None
    if isinstance(meta, dict) and meta.get("score") is not None:
        metacritic = {"score": meta.get("score"), "url": _safe_ext_url(meta.get("url", ""))}

    rd = data.get("release_date") or {}

    return {
        "name": data.get("name", ""),
        "type": data.get("type", ""),
        # Steam sends it HTML-escaped (&quot; and friends) and the panel shows it
        # as plain text, so decode it once here.
        "short_description": html.unescape(data.get("short_description") or ""),
        "about_html": _sanitize_html(data.get("about_the_game")),
        "header_image": data.get("header_image", ""),
        "background": data.get("background_raw") or data.get("background", ""),
        "developers": data.get("developers", []) or [],
        "publishers": data.get("publishers", []) or [],
        "release_date": rd.get("date", ""),
        "coming_soon": bool(rd.get("coming_soon")),
        "website": data.get("website"),
        "controller_support": data.get("controller_support"),
        "platforms": data.get("platforms", {}) or {},
        "genres": [
            {"id": str(g.get("id")), "description": g.get("description", "")}
            for g in (data.get("genres") or [])
        ],
        "categories": [
            {"id": c.get("id"), "description": c.get("description", "")}
            for c in (data.get("categories") or [])
        ],
        "screenshots": [
            {"id": s.get("id"),
             "thumb": s.get("path_thumbnail", ""),
             "full": s.get("path_full", "")}
            for s in (data.get("screenshots") or [])
        ],
        "movies": [_derive_movie_sources(m) for m in (data.get("movies") or [])],
        "metacritic": metacritic,
        "price": price,
        "recommendations_total": (data.get("recommendations") or {}).get("total"),
        "achievements_total": (data.get("achievements") or {}).get("total"),
        "supported_languages_html": _sanitize_html(data.get("supported_languages")),
        "content_descriptor_notes": (data.get("content_descriptors") or {}).get("notes"),
    }


def _normalize_reviews(data: dict) -> dict:
    qs = data.get("query_summary") or {}
    reviews = []
    for r in (data.get("reviews") or [])[:30]:
        author = r.get("author") or {}
        reviews.append({
            "id": r.get("recommendationid"),
            "voted_up": bool(r.get("voted_up")),
            "text": (r.get("review") or "").strip(),
            "playtime_hours": round((author.get("playtime_forever") or 0) / 60, 1),
            "timestamp": r.get("timestamp_created"),
            "votes_up": r.get("votes_up", 0),
            "steam_deck": bool(r.get("primarily_steam_deck")),
            # Hours on a Steam Deck when the review was written (absent for
            # reviewers who never played on one).
            "deck_hours": round((author.get("deck_playtime_at_review") or 0) / 60, 1),
            "early_access": bool(r.get("written_during_early_access")),
        })
    return {
        "summary": {
            "desc": qs.get("review_score_desc", ""),
            "score": qs.get("review_score", 0),
            "total_positive": qs.get("total_positive", 0),
            "total_negative": qs.get("total_negative", 0),
            "total_reviews": qs.get("total_reviews", 0),
        },
        "list": reviews,
    }


def _normalize_news(data: dict) -> dict:
    items = []
    for n in ((data.get("appnews") or {}).get("newsitems") or []):
        items.append({
            "gid": n.get("gid"),
            "title": n.get("title", ""),
            # Announcements are BBCode (feed_type 1); Valve's steam_updates
            # notes are HTML, which the BBCode pass would escape into visible
            # tags. Either way the result goes through the sanitizer.
            "html": _sanitize_html(
                _bbcode_to_html(n.get("contents", "")) if n.get("feed_type") != 0
                else n.get("contents", "")),
            "date": n.get("date"),
            "url": _safe_ext_url(n.get("url", "")),
            "external": bool(n.get("is_external_url")),
            "feedlabel": n.get("feedlabel", ""),
            "author": n.get("author", ""),
        })
    return {"items": items}


def _normalize_deck(data: dict) -> dict:
    results = data.get("results") or {}
    cat = results.get("resolved_category", 0)
    notes = []
    for item in (results.get("resolved_items") or []):
        tok = str(item.get("loc_token") or "").lstrip("#")
        notes.append({
            "display_type": item.get("display_type"),
            "text": DECK_LOC_TOKENS.get(
                tok, re.sub(r"(?<!^)(?=[A-Z])", " ",
                            tok.split("_")[-1]) if tok else ""),
            # Normalized key for the frontend's i18n lookup (deck.note.<token>);
            # unprefixed, so it's exactly the one DECK_LOC_TOKENS also matches
            # on, and falls back to "text" above (English) when neither
            # dictionary — ours or the plugin's i18n one — has that token.
            # Steam's own ajaxgetdeckappcompatibilityreport NEVER localizes
            # these (verified live: l=brazilian and l=english return
            # byte-identical loc_token strings), so only our own translation
            # can localize this text.
            "token": tok.split("_")[-1] if tok else "",
        })
    return {
        "category": cat,
        "label": DECK_LABELS.get(cat, "Unknown"),
        "steamos_category": results.get("steamos_resolved_category"),
        "notes": notes,
        "blog_url": results.get("steam_deck_blog_url", ""),
    }


# --------------------------------------------------------------------------- #
# Hasheous normalization (non-Steam / emulated games)
# --------------------------------------------------------------------------- #
def _md_to_html(md) -> str:
    """Minimal, SAFE Markdown -> HTML for Hasheous' AIDescription (## headers,
    **bold**, *italic*, - bullets, paragraphs). Output is re-run through
    _sanitize_html downstream, so this only needs to emit allowlisted tags
    (h1-h6/p/b/i/ul/li/br are all in _ALLOWED_TAGS)."""
    text = str(md or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return ""

    def inline(s: str) -> str:
        s = html.escape(s, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"__(.+?)__", r"<b>\1</b>", s)
        s = re.sub(r"\*(.+?)\*", r"<i>\1</i>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        return s

    out, para, bullets = [], [], []

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(inline(x) for x in para) + "</p>")
            para.clear()

    def flush_bullets():
        if bullets:
            out.append("<ul>" + "".join(f"<li>{inline(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    for line in text.split("\n"):
        l = line.strip()
        if not l:
            flush_bullets(); flush_para(); continue
        m = re.match(r"^(#{1,6})\s+(.*)$", l)
        if m:
            flush_bullets(); flush_para()
            lvl = min(len(m.group(1)) + 1, 6)  # "## X" -> <h3>
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            continue
        mb = re.match(r"^[-*+]\s+(.*)$", l)
        if mb:
            flush_para(); bullets.append(mb.group(1)); continue
        para.append(l)
    flush_bullets(); flush_para()
    return "".join(out)


def _hasheous_attrs(obj: dict, name: str) -> list:
    return [a for a in (obj.get("attributes") or []) if a.get("attributeName") == name]


def _hasheous_tags(obj: dict) -> list:
    """Flatten Hasheous' nested Tags attribute to a de-duped list of tag texts."""
    texts: list = []

    def walk(x):
        if isinstance(x, dict):
            t = x.get("text")
            if isinstance(t, str) and t.strip():
                texts.append(t.strip())
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for a in _hasheous_attrs(obj, "Tags"):
        walk(a.get("value"))
    seen, out = set(), []
    for t in texts:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out[:16]


def _igdb_facts(game: dict) -> dict:
    """The AppDetails fields "Features & details" reads, from an IGDB game.

    Kept separate from _igdb_delta because that one is an enrichment overlay
    applied on top of a Hasheous record, which already supplies these.
    """
    out = {}
    ts = _igdb_pick(game, "first_release_date")
    if ts:
        try:
            out["release_date"] = time.strftime("%d %b, %Y", time.gmtime(int(ts)))
        except Exception:
            pass
    plats = [str(_igdb_pick(p, "name") or "")
             for p in (_igdb_pick(game, "platforms") or []) if isinstance(p, dict)]
    plats = [p for p in plats if p]
    if plats:
        out["categories"] = [{"id": f"platform{i}", "description": p}
                             for i, p in enumerate(plats[:6])]
    return out


def _summarize(text, limit: int = 320, overshoot: int = 80) -> str:
    """A short blurb that never ends mid-word or mid-sentence.

    Both providers used to do `re.sub(...).strip()[:320]`, a blind character
    slice, which is why "What's this game about?" could stop partway through a
    word. The length target is unchanged — this is meant to stay a short
    paragraph — but where it lands is now chosen:

      1. Under the limit: returned whole.
      2. Otherwise end on the last sentence at or before the limit. The search
         runs a little PAST it so a sentence finishing just beyond is kept whole
         rather than discarded, which reads better than losing it.
      3. No usable sentence end (some descriptions have none): cut at the last
         word boundary and mark the elision with a single ellipsis.
    """
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(t) <= limit:
        return t

    window = t[:limit + overshoot]
    # A terminator, optionally closed by a quote or bracket, followed by a space
    # or the end — so "e.g." or a decimal inside a sentence is not an ending.
    ends = [m.end() for m in re.finditer(r"""[.!?]["')\]]?(?=\s|$)""", window)]
    # Ignore an ending so early that the blurb would say almost nothing.
    ends = [e for e in ends if e >= limit * 0.45]
    if ends:
        within = [e for e in ends if e <= limit]
        return window[:max(within) if within else min(ends)].strip()

    cut = t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-\u2014")
    return (cut + "\u2026") if cut else t[:limit]


def _empty_appdetails(name: str = "") -> dict:
    """Every key the frontend reads, with a safe default for each.

    The panel does `d.movies.length > 0 || d.screenshots.length > 0`, so a
    provider that omits a list crashes the whole Steam UI rather than rendering
    an empty section. Building every provider payload on top of this makes that
    impossible: a provider fills in what it knows and inherits the rest.
    """
    return {
        "ok": True,
        "name": name,
        "type": "game",
        "short_description": "",
        "about_html": "",
        "header_image": "",
        "background": "",
        "developers": [],
        "publishers": [],
        "release_date": "",
        "coming_soon": False,
        "website": "",
        "controller_support": None,
        "platforms": {},
        "genres": [],
        "categories": [],
        "screenshots": [],
        "movies": [],
        "metacritic": None,
        "price": None,
        "recommendations_total": None,
        "achievements_total": None,
        "supported_languages_html": "",
        "content_descriptor_notes": None,
        # Handle for the opt-in IGDB enrichment pass (0 = unmapped).
        "igdb_id": 0,
    }


def _normalize_hasheous(obj: dict) -> dict:
    """Map a Hasheous DataObjects/Game object onto the AppDetails contract.
    reviews/news/deck are supplied as {ok:False} by the caller and hide cleanly."""
    name = obj.get("name") or ""

    desc_md = ""
    ad = _hasheous_attrs(obj, "AIDescription")
    if ad:
        desc_md = ad[0].get("value") or ""
    about_html = _sanitize_html(_md_to_html(desc_md))
    # Plain-text lead-in for the "what's this game about" card (strip md syntax).
    short = re.sub(r"[#*_`>]", "", str(desc_md))
    short = _summarize(short)

    header = ""
    for a in _hasheous_attrs(obj, "Logo"):
        h = a.get("value")
        if h and str(h) != _HASHEOUS_EMPTY_IMG:
            header = HASHEOUS_IMAGE + str(h)
            break

    publishers = []
    pub = obj.get("publisher")
    if isinstance(pub, dict) and pub.get("name"):
        publishers.append(pub["name"])

    platform_name = ""
    pl = _hasheous_attrs(obj, "Platform")
    if pl and isinstance(pl[0].get("value"), dict):
        sd = pl[0]["value"].get("signatureDataObjects") or []
        if sd:
            platform_name = sd[0].get("Platform") or ""

    website = None
    igdb_id = 0
    for m in (obj.get("metadata") or []):
        if m.get("source") == "IGDB" and m.get("status") == "Mapped":
            if m.get("link") and not website:
                website = m["link"]
            # `id` (== immutableId) is the IGDB game id — the handle the keyed
            # MetadataProxy needs. Verified on a live DataObject: Super Metroid
            # (Hasheous 6292) carries IGDB id 1103.
            try:
                igdb_id = int(m.get("id") or m.get("immutableId") or 0)
            except Exception:
                igdb_id = 0
            if website and igdb_id:
                break

    year = ""
    for sd in (obj.get("signatureDataObjects") or []):
        y = _year_from(sd.get("Year", ""))
        if y:
            year = y
            break

    langs = ""
    la = _hasheous_attrs(obj, "Language")
    if la and la[0].get("value"):
        langs = html.escape(str(la[0]["value"]), quote=False)

    genres = [{"id": t, "description": t[:1].upper() + t[1:]} for t in _hasheous_tags(obj)]
    categories = ([{"id": "platform", "description": platform_name}] if platform_name else [])

    out = _empty_appdetails(name)
    out.update({
        "short_description": short,
        "about_html": about_html,
        "header_image": header,
        "publishers": publishers,
        "release_date": year,
        "website": website,
        "genres": genres,
        "categories": categories,
        "supported_languages_html": langs,
        "igdb_id": igdb_id,
    })
    return out


def _is_switch_platform(appdetails: dict) -> bool:
    """Whether a normalized non-Steam AppDetails describes a Nintendo Switch
    game — gates the update-history lookup below, which only makes sense
    for Switch (not a SNES/Genesis/PS1/etc. ROM also served through the same
    Hasheous/IGDB path). Reuses `categories`, already populated with the
    platform name by _normalize_hasheous/_igdb_facts, rather than re-deriving
    it from either provider's raw shape."""
    for c in (appdetails.get("categories") or []):
        if "switch" in str(c.get("description", "")).lower():
            return True
    return False


# Seconds get_all_provider waits for a Switch update-history lookup before
# answering without it (see _switch_news_for).
SWITCH_NEWS_WAIT = 5


def _nintendo_slug(title: str) -> str:
    """A game title as a lowercase, accent-free slug: how perfectly-nintendo.com
    titles are matched (see _parse_pn_search), and the cache key for a title.
    NFKD-decomposing first matters: without it, "Pokémon" loses its "é" to
    the ASCII-only strip below and becomes "pok-mon", which never matches
    "pokemon" (bug found live: every accented title silently got no match)."""
    s = unicodedata.normalize("NFKD", str(title or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[™®©]", "", s)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s


# --- perfectly-nintendo.com: Switch update history ------------------------- #
# perfectly-nintendo.com maintains one hand-written "all the updates" article
# per game — a single page, continuously edited in place, with the full real
# version/patch-note history. Only the changes of its newest releases are
# shown, with a link to the full article. A game it has no article for shows
# no update history: Nintendo's own eShop "related news" is PR-style
# announcements rather than patch notes, so it isn't used. The site has no
# API and no server-rendered search result we can query as JSON either, just
# an ordinary WordPress search page, so this is scraped: request a page,
# regex out what's needed.
# The article href comes from this site's OWN search-result HTML
# (_parse_pn_search), not a constant we built — see _pinned_url.
_PN_HOSTS = frozenset(("www.perfectly-nintendo.com", "perfectly-nintendo.com"))
PN_BASE = "https://www.perfectly-nintendo.com"
# This host's TLS handshake intermittently times out — confirmed live, ~30%
# of requests, independent of UA, spaced seconds apart, immediately followed
# by a clean success (looks like a WAF/edge node that occasionally just
# drops the connection rather than a slow server or a hard block). A single
# retry still missed it occasionally in practice (confirmed live), so
# _fetch_pn_update_page gets 3 attempts per request rather than 2.
PN_RETRY_ATTEMPTS = 3
PN_RETRY_DELAY = 2.0
# The rest of the history stays behind the "read the full article" link.
PN_MAX_RELEASES = 3
_PN_RESULT_RE = re.compile(r'<h2 class="cm-entry-title">\s*<a href="([^"]+)" title="([^"]*)">')
# Every "all the updates" article's URL carries this segment (sometimes with
# a "switch" infix, sometimes not) — verified against a dozen real titles.
# Not anchored to the end: some of these slugs tack on a trailing version
# number at creation time (e.g. "...-switch-software-updates-latest-ver-1-0-2/"
# for Donkey Kong Country: Tropical Freeze — confirmed live), so the end-
# anchored form missed real update pages.
_PN_UPDATES_URL_RE = re.compile(r'-(?:switch-)?(?:software-updates|all-the-updates)(?:-|/|$)')


def _pn_http_get_text(url: str) -> str:
    """_http_get_text against perfectly-nintendo.com, retrying PN_RETRY_
    ATTEMPTS times on failure (see PN_RETRY_ATTEMPTS comment above). Runs
    inside the executor thread, so the blocking sleep between attempts
    doesn't stall the event loop."""
    last_exc = None
    for attempt in range(PN_RETRY_ATTEMPTS):
        try:
            return _http_get_text(url, _PN_HOSTS)
        except ValueError:
            raise  # a refused host or an oversized page won't change on retry
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < PN_RETRY_ATTEMPTS:
                time.sleep(PN_RETRY_DELAY)
    raise last_exc
_PN_DIV_RE = re.compile(r'<(/?)div\b[^>]*>')
_PN_CONTENT_START_RE = re.compile(r'<div class="cm-entry-summary">')
_PN_TITLE_RE = re.compile(r'<h1 class="cm-entry-title">\s*(.*?)\s*</h1>', re.S)
_PN_DATE_RE = re.compile(r'<time\b[^>]*\bdatetime="([^"]+)"')
# A release starts at a heading naming its version ("Mario Kart 8 Deluxe – Ver.
# 4.0.1", "Guardian Tales – Ver. ??? (November 24th Update)"); the sub-headings
# inside one release ("Forsaken Traders", "General") never carry "Ver.".
_PN_RELEASE_HEADING_RE = re.compile(
    r'<h([1-6])\b[^>]*>((?:(?!</h\1>).)*?\bVer\.(?:(?!</h\1>).)*)</h\1>', re.S | re.I)
# Each release wraps its changes in two metadata lists: one ending in "Patch
# notes:" (release date, maintenance, platforms, file size) and one starting
# with "Additional notes" (official website, source).
_PN_PATCH_NOTES_LABEL_RE = re.compile(
    r'<li\b[^>]*>\s*(?:<(?:strong|b)>\s*)?Patch notes\s*(?:</(?:strong|b)>\s*)?:?', re.I)
_PN_TRAILER_LABEL_RE = re.compile(
    r'<li\b[^>]*>\s*(?:<(?:strong|b)>\s*)?(?:Additional notes|Official website|Source)\b', re.I)
_PN_HR_RE = re.compile(r'<hr\b[^>]*>', re.I)


def _pn_title_matches(want_words: list, got: str) -> bool:
    """Whether every word of our (slugified) game title appears in the
    candidate article's slug, IN ORDER, allowing gaps. A plain prefix check
    (got.startswith(want)) missed real pages where perfectly-nintendo.com
    bundles several games into one article — e.g. "Super Mario Galaxy +
    Super Mario Galaxy 2" for a "Super Mario Galaxy 2" lookup, or "Pokémon
    Brilliant Diamond / Shining Pearl" for "Pokémon Shining Pearl" — both
    confirmed live misses before this. The URL-suffix filter already run by
    the caller keeps this from being too loose."""
    got_words = got.split("-")
    i = 0
    for w in want_words:
        try:
            i = got_words.index(w, i) + 1
        except ValueError:
            return False
    return True


def _parse_pn_search(raw_html: str, game_title: str) -> str:
    """Best-matching 'software updates' article URL from a perfectly-nintendo.
    com search-results page, or "" if nothing looks like a safe match. The
    site's search hands back real article titles, so a result is only
    trusted when its title actually
    contains our game's words in order (see _pn_title_matches) — avoids
    attaching another game's update history just because it mentioned ours
    in passing."""
    want = _nintendo_slug(game_title)
    if not want:
        return ""
    want_words = want.split("-")
    for href, title_attr in _PN_RESULT_RE.findall(raw_html or ""):
        if not _PN_UPDATES_URL_RE.search(href):
            continue
        got = _nintendo_slug(html.unescape(title_attr))
        if _pn_title_matches(want_words, got):
            return href
    return ""


def _pn_extract_div_content(raw_html: str, open_tag_end: int) -> str:
    """Inner HTML of a <div>...</div>, matched by nesting depth rather than a
    fixed sibling marker — the article body is long (full version history)
    and nothing reliably follows it across every page layout variant."""
    depth = 1
    for m in _PN_DIV_RE.finditer(raw_html, open_tag_end):
        depth += 1 if m.group(1) == "" else -1
        if depth == 0:
            return raw_html[open_tag_end:m.start()]
    return raw_html[open_tag_end:]


def _pn_release_changes(block: str) -> str:
    """The changes in one release block: what lies between its two metadata
    lists. Some releases give a one-line "Patch notes: …" value instead of a
    list, so that value is kept too."""
    start = 0
    inline = ""
    label = _PN_PATCH_NOTES_LABEL_RE.search(block)
    if label:
        li_end = block.find("</li>", label.end())
        if li_end != -1:
            inline = re.sub(r"<[^>]+>", "", block[label.end():li_end]).strip(" :\t\r\n")
        ul_end = block.find("</ul>", label.end())
        start = ul_end + len("</ul>") if ul_end != -1 else label.end()
    end = len(block)
    trailer = _PN_TRAILER_LABEL_RE.search(block, start)
    if trailer:
        ul_start = block.rfind("<ul", start, trailer.start())
        end = ul_start if ul_start != -1 else trailer.start()
    changes = _PN_HR_RE.sub("", block[start:end])
    if inline:
        changes = f"<p>{html.escape(html.unescape(inline), quote=False)}</p>{changes}"
    return changes


def _parse_pn_article(raw_html: str):
    """The changes of the newest PN_MAX_RELEASES releases, each under its
    version heading — and nothing else: the intro, older releases, release
    dates, file sizes, sources and links are dropped, leaving the full article
    to the "read the full article" link. A release heading names the game
    before "Ver." ("No Man's Sky – Ver. 7.0 (Cosmos) Hotfixes"); one starting
    with "Ver." ("Ver. 7.01") is a sub-version inside a hotfix release, not a
    release of its own. An article with no recognizable release heading
    yields nothing, so the game shows no update history rather than the
    whole article."""
    m = _PN_CONTENT_START_RE.search(raw_html or "")
    if not m:
        return None
    body_raw = _pn_extract_div_content(raw_html, m.end())
    releases = [
        rel for rel in _PN_RELEASE_HEADING_RE.finditer(body_raw)
        if not html.unescape(re.sub(r"<[^>]+>", "", rel.group(2))).strip().lower().startswith("ver.")
    ]
    parts = []
    for i, rel in enumerate(releases):
        end = releases[i + 1].start() if i + 1 < len(releases) else len(body_raw)
        changes = _pn_release_changes(body_raw[rel.end():end])
        if not re.sub(r"<[^>]+>|&nbsp;|\s", "", changes):
            continue
        heading = html.unescape(re.sub(r"<[^>]+>", "", rel.group(2))).strip()
        parts.append(f"<h3>{html.escape(heading, quote=False)}</h3>{changes}")
        if len(parts) == PN_MAX_RELEASES:
            break
    if not parts:
        return None
    title_m = _PN_TITLE_RE.search(raw_html)
    title = html.unescape(re.sub(r"<[^>]+>", "", title_m.group(1))).strip() if title_m else ""
    date_m = _PN_DATE_RE.search(raw_html)
    ts = 0
    if date_m:
        try:
            ts = int(datetime.datetime.fromisoformat(date_m.group(1)).timestamp())
        except Exception:
            ts = 0
    return {"title": title, "html": _sanitize_html("".join(parts)), "date": ts}


# --------------------------------------------------------------------------- #
# Plugin
# --------------------------------------------------------------------------- #
def _quit_when_told() -> None:
    """Once Decky says stop, be gone within a second, even if this process is stuck.

    Decky stops a plugin with SIGTERM and closes its socket to it. When the closed
    socket is noticed first, Decky's read loop in this process spins without ever
    yielding, so the event loop never gets to the signal. Decky then kills the process
    after 5 seconds. During an update, Decky can be waiting on that same socket, and
    from then on it spins too: every plugin is dead until Decky is restarted.

    Decky's own clean shutdown still gets the signal, and normally ends the process in
    a tenth of a second. This handler runs even in that loop, and only sets an alarm,
    whose default action ends the process. Decky tries the socket again after 2 seconds,
    so one second is in time. Settings are written to a temporary file and then moved
    into place, so none can be cut short. scripts/check_quits_when_told.py tests this.
    """
    try:
        signal.signal(signal.SIGTERM, lambda *_: signal.alarm(1))
    except (AttributeError, ValueError):
        pass  # no alarms on Windows, and only the main thread may set handlers


class Plugin:
    async def _main(self):
        _quit_when_told()
        self.loop = asyncio.get_event_loop()
        self._inflight = {}
        os.makedirs(CACHE_DIR, exist_ok=True)
        self._purge_stale_cache()
        # A release staged for Decky's installer has done its job once any
        # build starts: either it is now installed, or the user said no.
        _clear_staged_releases()
        decky.logger.info("EnhancedGV backend started (TLS verification: %s)",
                          "on" if _ssl_verifies() else "OFF - no usable CA bundle")

    def _purge_stale_cache(self):
        """Drop the on-disk cache when CACHE_VERSION changes, so a fix ships with
        a clean slate instead of serving old negative-cached failures."""
        marker = os.path.join(CACHE_DIR, ".cache_version")
        try:
            old = ""
            if os.path.exists(marker):
                with open(marker, "r", encoding="utf-8") as fh:
                    old = fh.read().strip()
            if old != CACHE_VERSION:
                removed = _purge_cache()
                with open(marker, "w", encoding="utf-8") as fh:
                    fh.write(CACHE_VERSION)
                decky.logger.info(
                    "purged %d cached file(s) on version change %r -> %r",
                    removed, old, CACHE_VERSION)
        except Exception as exc:
            decky.logger.warning("cache purge failed: %s", exc)

    async def _unload(self):
        decky.logger.info("EnhancedGV backend unloading")

    async def _uninstall(self):
        # Deliberately log-only. Decky implements an UPDATE as uninstall then
        # install, so this hook fires on every update as well as on a real
        # removal, and nothing reaches the plugin that tells the two apart.
        # Erasing credentials here would therefore log the user out of IGDB on
        # every upgrade. "Remove credentials" in the panel is the erase path.
        decky.logger.info("EnhancedGV backend uninstalling")

    # --- generic fetch with cache + in-flight dedup ------------------------ #
    def _clear_inflight(self, inflight_key: str, task) -> None:
        if getattr(self, "_inflight", {}).get(inflight_key) is task:
            self._inflight.pop(inflight_key, None)

    async def _fetch(self, kind: str, key: str, url: str, normalize):
        cached, fresh = _read_cache_entry(kind, key)
        if cached is not None and fresh:
            return cached

        # Always schedule on the loop that is executing THIS call. A loop captured
        # once in _main can be stale (observed on-device: get_settings answered
        # "ok" while get_all hung forever — run_in_executor on the wrong loop never
        # completes, and the hung task then poisons the dedup map below so every
        # later request for the same resource awaits it too).
        loop = asyncio.get_running_loop()
        if not hasattr(self, "_inflight"):
            self._inflight = {}

        # De-dup concurrent/rapid requests for the same resource.
        inflight_key = f"{kind}:{key}"
        existing = self._inflight.get(inflight_key)
        if existing is not None and not existing.done():
            # A stale-but-usable copy beats waiting on the refresh that is
            # already running for it.
            if cached is not None:
                return cached
            return await existing

        async def _do():
            try:
                raw = await loop.run_in_executor(None, _http_get_json, url)
                result = normalize(raw)
                if result.get("ok"):
                    _write_cache(kind, key, result)
                else:
                    _write_negative(kind, key, result)
                return result
            except urllib.error.HTTPError as exc:
                decky.logger.error(f"{kind} HTTP {exc.code} for {key}")
                res = {"ok": False, "error": f"HTTP {exc.code}"}
                _write_negative(kind, key, res)
                return res
            except Exception as exc:
                decky.logger.error(f"{kind} fetch failed for {key}: {exc}")
                res = {"ok": False, "error": str(exc)}
                _write_negative(kind, key, res)
                return res

        task = asyncio.create_task(_do())
        self._inflight[inflight_key] = task
        # Always clear the slot when the task ends, so a task nobody awaits
        # (the background refresh below) can't leave a poisoned entry behind.
        task.add_done_callback(lambda t: self._clear_inflight(inflight_key, t))

        if cached is not None:
            # Stale-while-revalidate: answer NOW with the last known-good copy
            # and let the refresh land in the cache for the next read. `_do`
            # swallows its own exceptions, so this task never goes unretrieved.
            return cached

        try:
            return await task
        finally:
            # Pop in the awaiter too (not only inside _do) so even a
            # cancelled/never-run task cannot leave a permanent poisoned entry.
            self._clear_inflight(inflight_key, task)

    # --- individual endpoints ---------------------------------------------- #
    async def get_appdetails(self, appid: int, lang: str = "english", cc: str = "us"):
        url = "https://store.steampowered.com/api/appdetails?" + urllib.parse.urlencode(
            {"appids": appid, "l": lang, "cc": cc}
        )

        def norm(raw):
            # Three different failures, which v0.19.1 reported with one message.
            # appdetails has been known to answer with an empty body when it is
            # throttling; anything that is not a non-empty object lands here.
            if not isinstance(raw, dict) or not raw:
                return {"ok": False,
                        "error": "Steam sent an empty or unreadable reply, often a sign "
                                 "of too many requests. Try again in a minute."}
            env = _appdetails_envelope(raw, appid)
            if not isinstance(env, dict):
                # Logged because nothing on screen shows what Steam actually sent.
                # Keys are clipped: they come from the network, and one oversized
                # reply must not be able to write megabytes into the log.
                decky.logger.warning(
                    f"appdetails {appid}: no entry matched; reply keyed "
                    f"{[str(k)[:16] for k in list(raw)[:3]]}")
                return {"ok": False, "error": "Steam sent no entry for this game"}
            # isinstance, not a key check: an envelope can carry success:true with
            # data null or [], and _normalize_appdetails raises on either. Only
            # say success=false when Steam actually did.
            if not env.get("success"):
                return {"ok": False, "error": NO_STORE_PAGE}
            if not isinstance(env.get("data"), dict):
                return {"ok": False, "error": "Steam sent no data for this game"}
            out = _normalize_appdetails(env["data"])
            out["ok"] = True
            return out

        return await self._fetch("appdetails", f"{appid}_{lang}_{cc}", url, norm)

    async def get_reviews(self, appid: int, lang: str = "english"):
        """Store-page-style review scores across every language (all time, the
        last 30 days, and Steam Deck players), plus the newest review texts in
        the user's language (English when that language has none)."""
        try:
            appid = int(appid)  # it goes into a URL path
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        base = STEAM_REVIEWS_URL.format(appid=appid)

        def summary_url(extra: dict) -> str:
            # num_per_page 0 used to mean "summary only". The ajax endpoint
            # ignores 0 and sends 20 reviews (~29 KB) we would throw away; 1 is
            # honoured (~1.4 KB) and the query_summary is identical.
            q = {"json": 1, "language": "all", "purchase_type": "all",
                 "num_per_page": 1, "filter": "all", "review_type": "all"}
            q.update(extra)
            return base + urllib.parse.urlencode(q)

        def norm_summary(raw):
            if not raw or raw.get("success") != 1:
                return {"ok": False, "error": "reviews unavailable"}
            qs = raw.get("query_summary") or {}
            return {
                "ok": True,
                "desc": qs.get("review_score_desc", ""),
                "score": qs.get("review_score", 0),
                "total_positive": qs.get("total_positive", 0),
                "total_negative": qs.get("total_negative", 0),
                "total_reviews": qs.get("total_reviews", 0),
            }

        # The store page's "Recent Reviews" row is this summary limited to the
        # last 30 days. date_range_type=include does that, and Steam labels the
        # result itself, including "3 user reviews" when there are too few to
        # score. (day_range does not: it leaves the totals all-time.)
        now = int(time.time())
        last_30_days = {"date_range_type": "include",
                        "start_date": now - 30 * 86400, "end_date": now}

        parts = await asyncio.gather(
            self._fetch("reviews_sum", str(appid), summary_url({}), norm_summary),
            self._fetch("reviews_30d", str(appid), summary_url(last_30_days),
                        norm_summary),
            # Only reviews from people who played mostly on a Steam Deck.
            self._fetch("reviews_deck", str(appid),
                        summary_url({"playtime_type": "deck"}), norm_summary),
            self.get_reviews_list(appid, "all", lang),
            return_exceptions=True,
        )
        alltime, recent, deck, texts = (
            p if isinstance(p, dict) else {"ok": False} for p in parts)

        if not alltime.get("ok") and not texts.get("ok"):
            return {"ok": False, "error": alltime.get("error", "reviews unavailable")}

        def score(part):
            if not part.get("ok"):
                return None
            return {k: v for k, v in part.items() if k != "ok"}

        return {
            "ok": True,
            "summary": score(alltime) or {
                "desc": "", "score": 0, "total_positive": 0,
                "total_negative": 0, "total_reviews": 0,
            },
            "recent": score(recent),
            "deck": score(deck),
            # The store page's "ENGLISH REVIEWS (N)" row rides along free in the
            # list reply (its query_summary respects the language). Only when
            # the list really is in the user's language: after the English
            # fallback it would put English totals under the user's language.
            "lang_summary": (texts.get("summary")
                             if texts.get("ok") and texts.get("lang") == lang
                             else None),
            "lang": lang,
            "list": texts.get("list", []) if texts.get("ok") else [],
        }

    async def get_reviews_list(self, appid: int, review_type: str = "all",
                               lang: str = "english"):
        """The newest reviews for one filter chip: all, positive, negative, or
        deck (people who played mostly on a Steam Deck). In the user's
        language, falling back to English when that language has none."""
        try:
            appid = int(appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        if review_type not in ("all", "positive", "negative", "deck"):
            review_type = "all"

        def build(language: str) -> str:
            q = {"json": 1, "language": language, "purchase_type": "all",
                 # The panel shows ten.
                 "num_per_page": 10, "filter": "recent",
                 "review_type": review_type}
            if review_type == "deck":
                q.update(review_type="all", playtime_type="deck")
            return STEAM_REVIEWS_URL.format(appid=appid) + urllib.parse.urlencode(q)

        def norm(raw):
            if not raw or raw.get("success") != 1:
                return {"ok": False, "error": "reviews unavailable"}
            out = _normalize_reviews(raw)
            out["ok"] = True
            return out

        used = lang
        res = await self._fetch(
            f"reviews_list_{review_type}_{lang}", str(appid), build(lang), norm
        )
        # Only when the user's language came back empty. After a failure, a
        # second request would usually fail the same way and double the wait
        # (two 15 s timeouts can outlast the panel's own time limit).
        if lang != "english" and res.get("ok") and not res.get("list"):
            used = "english"
            res = await self._fetch(
                f"reviews_list_{review_type}_english", str(appid), build("english"), norm
            )
        # A copy: _fetch can hand the same dict to every caller awaiting it.
        return {**res, "lang": used}

    async def get_news(self, appid: int, count: int = 10):
        url = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?" + urllib.parse.urlencode(
            {"appid": appid, "count": count, "maxlength": 0, "format": "json",
             # The developer's own posts on Steam, plus Valve's update notes for
             # its games (Team Fortress 2's arrive only on steam_updates).
             # Unfiltered, press coverage filled the list: all ten items for
             # Baldur's Gate 3 were articles from gaming sites.
             "feeds": "steam_community_announcements,steam_updates"}
        )

        def norm(raw):
            if not raw or "appnews" not in raw:
                return {"ok": False, "error": "news unavailable"}
            out = _normalize_news(raw)
            out["ok"] = True
            return out

        # Its own cache kind ("news" held the unfiltered list rendered by the old
        # converter), so the fix shows at once instead of after the cached copy
        # expires.
        return await self._fetch("news_posts", str(appid), url, norm)

    async def _fetch_pn_update_page(self, title: str) -> dict:
        """perfectly-nintendo.com lookup for get_switch_news (see the module
        comment above PN_BASE): search the site for this title, then scrape
        its one "all the updates" article into a news item holding the
        changes of its newest releases."""
        loop = asyncio.get_running_loop()
        search_url = f"{PN_BASE}/?s={urllib.parse.quote_plus(title)}"
        try:
            search_html = await loop.run_in_executor(
                None, functools.partial(_pn_http_get_text, search_url))
        except Exception as exc:
            decky.logger.warning(f"perfectly-nintendo search failed ({title}): {exc}")
            return {"ok": False, "error": "perfectly-nintendo.com search failed"}

        article_url = _pinned_url(_parse_pn_search(search_html, title), _PN_HOSTS)
        if not article_url:
            return {"ok": True, "items": []}

        try:
            article_html = await loop.run_in_executor(
                None, functools.partial(_pn_http_get_text, article_url))
        except Exception as exc:
            decky.logger.warning(f"perfectly-nintendo article fetch failed ({article_url}): {exc}")
            return {"ok": True, "items": []}

        art = _parse_pn_article(article_html)
        if not art or not art.get("html"):
            return {"ok": True, "items": []}

        item = {
            "gid": _nintendo_slug(title) or "pn-updates",
            "title": art.get("title") or f"{title}: software updates",
            "html": art["html"],
            "date": art.get("date", 0),
            "url": _safe_ext_url(article_url),
            "external": True,
            "feedlabel": "Perfectly Nintendo",
            "author": "",
            "excerpt": True,
        }
        return {"ok": True, "items": [item]}

    async def get_switch_news(self, title: str) -> dict:
        """Update history for a Switch game, from perfectly-nintendo.com's "all
        the updates" article: an actual version/patch-note history. A game the
        site has no article for gets an empty list, which the panel shows as
        "No recent updates". There is deliberately no second source: Nintendo's
        own eShop "related news" is PR-style announcements, not patch notes
        (Super Mario Bros. Wonder has 6 such articles and zero patch notes)."""
        slug_base = _nintendo_slug(title)
        if not slug_base:
            return {"ok": False, "error": "no title to search"}

        cached, fresh = _read_cache_entry("switch_news", slug_base)
        if cached is not None and fresh:
            return cached

        res = await self._fetch_pn_update_page(title)

        # An empty/failed result is negative-cached (NEGATIVE_TTL_OVERRIDE's
        # 1h for this kind) rather than for a full day like a real hit — a
        # transient PN fetch hiccup looks identical to "genuinely no article
        # exists" from here, so a real miss still gets rechecked same-day.
        if res.get("ok") and res.get("items"):
            _write_cache("switch_news", slug_base, res)
        else:
            _write_negative("switch_news", slug_base, res)
        return res

    async def get_deck(self, appid: int, lang: str = "english"):
        url = ("https://store.steampowered.com/saleaction/"
               "ajaxgetdeckappcompatibilityreport?" + urllib.parse.urlencode(
                   {"nAppID": appid, "l": lang}))

        def norm(raw):
            if not raw or raw.get("success") != 1 or "results" not in raw:
                return {"ok": False, "error": "deck report unavailable"}
            out = _normalize_deck(raw)
            out["ok"] = True
            return out

        return await self._fetch("deck", str(appid), url, norm)

    async def get_store_tags(self, appid: int):
        """A Steam page's store tags, strongest first. Only asked for a non-Steam
        game matched to a Steam page the user doesn't own: for library games the
        Steam client already holds them, and nothing is requested."""
        try:
            appid = int(appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        url = ("https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?" +
               urllib.parse.urlencode({"input_json": json.dumps({
                   "ids": [{"appid": appid}],
                   "context": {"language": "english", "country_code": "US"},
                   "data_request": {"include_tag_count": 20},
               })}))

        def norm(raw):
            items = ((raw or {}).get("response") or {}).get("store_items") or []
            tags = items[0].get("tagids") if items else None
            if not tags:
                return {"ok": False, "error": "no store tags"}
            return {"ok": True, "tags": [int(t) for t in tags[:20]]}

        return await self._fetch("tags", str(appid), url, norm)

    async def get_store_similar(self, appid: int, lang: str = "english", cc: str = "us"):
        """The games Steam's store lists as similar to `appid`, with the name, tags
        and cover the panel needs. Only asked for with "Show games you don't own"
        on. The list is a web page with bare ids; what they are comes from the
        same item service as get_store_tags, in one request for all of them."""
        try:
            appid = int(appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        key = f"{appid}_{lang}_{cc}"
        cached, fresh = _read_cache_entry("store_similar", key)
        if cached is not None and fresh:
            return cached
        try:
            page = await asyncio.get_running_loop().run_in_executor(
                None, _http_get_text,
                f"https://store.steampowered.com/recommended/morelike/app/{appid}/",
                ("store.steampowered.com",))
        except Exception as exc:
            decky.logger.error(f"store_similar fetch failed for {appid}: {exc}")
            if cached is not None:
                return cached
            res = {"ok": False, "error": str(exc)}
            _write_negative("store_similar", key, res)
            return res
        # A bundle has several ids in one attribute; those aren't games to show.
        ids = [int(i) for i in dict.fromkeys(re.findall(r'data-ds-appid="(\d{1,10})"', page))]
        ids = [i for i in ids if i != appid][:STORE_SIMILAR_MAX]
        if not ids:
            res = {"ok": False, "error": "the store lists nothing similar"}
            _write_negative("store_similar", key, res)
            return res
        url = ("https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?" +
               urllib.parse.urlencode({"input_json": json.dumps({
                   "ids": [{"appid": i} for i in ids],
                   "context": {"language": lang, "country_code": str(cc).upper()},
                   "data_request": {"include_tag_count": 20, "include_assets": True,
                                    "include_reviews": True, "include_release": True},
               })}))
        return await self._fetch("store_similar", key, url, _normalize_store_similar)

    # --- aggregate: the frontend calls THIS -------------------------------- #
    async def get_all(self, appid: int, lang: str = "english", cc: str = "us"):
        try:
            appid = int(appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}

        # Hard upper bound: each section is HTTP-bounded (~15s + SSL retry), so a
        # healthy gather always finishes well under this. If something wedges at
        # the asyncio/executor layer, return a real error instead of hanging the
        # frontend callable forever.
        try:
            appdetails, reviews, news, deck = await asyncio.wait_for(
                asyncio.gather(
                    self.get_appdetails(appid, lang, cc),
                    self.get_reviews(appid, lang),
                    self.get_news(appid, 10),
                    self.get_deck(appid, lang),
                    return_exceptions=True,  # one failing section must not sink the rest
                ),
                timeout=40,
            )
        except asyncio.TimeoutError:
            decky.logger.error(f"get_all({appid}) timed out at the backend")
            return {"ok": False, "error": "loading it took longer than 40 seconds"}

        def _coerce(section):
            if isinstance(section, BaseException):
                decky.logger.error(f"get_all section failed: {section}")
                return {"ok": False, "error": str(section)}
            return section

        details = _coerce(appdetails)
        if isinstance(details, dict) and not details.get("ok"):
            # Everything except Steam's own success=false can clear up on a
            # retry: a throttled or empty reply, a timeout, a network error.
            # Saying so lets the panel try again on a later visit instead of
            # keeping the failure for the rest of the Steam session (#11).
            details = {**details, "transient": details.get("error") != NO_STORE_PAGE}

        return {
            "ok": True,
            "appid": appid,
            "appdetails": details,
            "reviews": _coerce(reviews),
            "news": _coerce(news),
            "deck": _coerce(deck),
        }

    # --- non-Steam matching ------------------------------------------------ #
    def _matches_lock(self):
        # Serializes the read-modify-write of matches.json across
        # resolve_game/set_match/clear_match. Lazily created on the running loop.
        if not hasattr(self, "_mlock_obj"):
            self._mlock_obj = asyncio.Lock()
        return self._mlock_obj

    async def _search_store(self, term: str, lang: str, cc: str):
        url = "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode(
            {"term": term, "l": lang, "cc": cc}
        )

        def norm(raw):
            out = []
            for it in ((raw or {}).get("items") or []):
                aid = it.get("id")
                typ = (it.get("type") or "app").lower()
                # Only real apps have appids usable with appdetails (skip
                # bundles/packages whose id is a different namespace).
                if isinstance(aid, int) and aid > 0 and typ in ("app", "game"):
                    out.append({"appid": aid, "name": it.get("name", ""),
                                "image": it.get("tiny_image", "")})
            return {"ok": True, "items": out}

        # The exact query, hashed. _norm_title keeps only [a-z0-9], so every
        # Japanese, Chinese, Korean, Cyrillic or Greek title used to share one
        # key, and "ドラゴンクエストVII" was answered with the cached results for
        # "ファイナルファンタジーVII", then saved as that game.
        key = hashlib.sha1(f"{term}\n{lang}\n{cc}".encode("utf-8")).hexdigest()
        return await self._fetch("storesearch", key, url, norm)

    async def _name_year(self, appid: int, lang: str, cc: str):
        """Store name + release year for an appid, reusing the appdetails cache
        (so a later get_all for the same id doesn't refetch)."""
        d = await self.get_appdetails(int(appid), lang, cc)
        if isinstance(d, dict) and d.get("ok"):
            return {"ok": True, "appid": int(appid),
                    "name": d.get("name", ""), "year": _year_from(d.get("release_date", ""))}
        err = d.get("error") if isinstance(d, dict) else None
        return {"ok": False, "appid": int(appid), "error": err or "Steam sent no data for this game"}

    # --- Hasheous (non-Steam / emulated metadata) -------------------------- #
    async def _hasheous_search(self, title: str, platform: str = "") -> list:
        """MCP hasheous_search_games -> signature game records (with reference
        ROM hashes). Keyless. The cleanest title matcher Hasheous offers."""
        args = {"name": title, "limit": 8, "includeRoms": True}
        if platform:
            args["platform"] = platform
        payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "hasheous_search_games", "arguments": args}}
        loop = asyncio.get_running_loop()
        raw = await loop.run_in_executor(
            None, _http_post_json, HASHEOUS_BASE + "/Mcp", payload)
        content = ((raw or {}).get("result") or {}).get("content") or []
        text = content[0].get("text") if content else None
        data = json.loads(text) if text else {}
        return data.get("games") or []

    async def _hasheous_lookup_hash(self, alg: str, value: str):
        url = f"{HASHEOUS_BASE}/Lookup/ByHash/{alg}/{value}"
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _http_get_json, url)

    async def _hasheous_resolve(self, title: str, platform: str = ""):
        """Keyless title -> stable Hasheous game (DataObject) id. Search by name,
        pick the best normalized-title match that carries a reference ROM hash,
        then bridge that hash to the metadata-side game id via Lookup/ByHash.

        With the game's system known (`platform`, a hint such as "Nintendo
        GameCube|Wii"), only entries on that system count. Hasheous is searched
        with the system as its filter first, then without, and an entry on any
        other system is never taken: a Switch game Hasheous doesn't have stays
        unmatched instead of becoming a Game Boy dump or an N64 rom hack."""
        wanted = _platforms_from_hint(platform)
        queries = [""]
        if wanted:
            filters = []
            for p in wanted:
                for f in _PLATFORMS[p][0]:
                    if f not in filters:
                        filters.append(f)
            queries = filters[:HASHEOUS_MAX_FILTERS] + [""]
        games, error = [], None
        for query in queries:
            try:
                got = await self._hasheous_search(title, query)
            except Exception as exc:
                decky.logger.warning(f"hasheous search failed: {exc}")
                error = error or f"hasheous search: {exc}"
                continue
            if wanted:
                got = [g for g in got if _platform_name_is(
                    str((g.get("platform") or {}).get("name") or ""), wanted)]
            if any(g.get("roms") for g in got):
                games = got
                break
            games = games or got
        if not games:
            if error:
                return {"ok": False, "error": error}
            return {"ok": False, "error": "no hasheous match"
                    + (" on " + " or ".join(wanted) if wanted else "")}
        nt = _norm_title(title)

        # Hasheous is a ROM-signature database, so a title search returns dumps,
        # not releases: rom hacks, bootlegs, soundtracks and amiibo entries sit
        # alongside the real thing and frequently outrank it. Measured live:
        # "Kirby and the Forgotten Land" returns only Game Boy / Game Boy Color
        # entries, "Metroid Dread" returns Game Boy Color and amiibo. Taking the
        # first candidate that happens to carry a resolvable hash is how a Switch
        # game ended up showing a Game Boy listing.
        def _rank(g):
            name = _norm_title(g.get("name"))
            plat = ((g.get("platform") or {}).get("name") or "").lower()
            score = 0
            if name != nt:
                score += 4                      # not the title we asked for
            if any(w in plat for w in ("rom hack", "hack", "bootleg", "audio cd",
                                       "amiibo", "demo", "prototype",
                                       "memory card", "wallpaper")):
                score += 8                      # not a release of the game
            return score

        # A candidate with no reference ROM can NEVER bridge to a game id, so it
        # is not a candidate at all — spending lookups on it is what exhausted
        # the budget before reaching a real match.
        usable = [g for g in games if (g.get("roms") or [])]
        ranked = sorted(usable, key=_rank)
        # The response is upstream-controlled, and every (rom, algorithm) pair
        # becomes its own sequential 15s-timeout request. Unclamped, a hostile or
        # broken search result (8 games x thousands of roms x 3 algorithms) turns
        # one panel open into tens of thousands of requests at a third party,
        # holding an executor thread the whole time. Bound the whole walk.
        attempts = 0
        for g in ranked[:HASHEOUS_MAX_GAMES]:
            for rom in (g.get("roms") or [])[:HASHEOUS_MAX_ROMS]:
                for alg in ("sha1", "md5", "crc"):
                    hv = rom.get(alg)
                    if not hv:
                        continue
                    if attempts >= HASHEOUS_MAX_LOOKUPS:
                        decky.logger.warning(
                            "hasheous: lookup budget spent (%d); giving up on %r",
                            HASHEOUS_MAX_LOOKUPS, title)
                        return {"ok": False, "error": "no resolvable rom hash"}
                    attempts += 1
                    try:
                        res = await self._hasheous_lookup_hash(alg, hv)
                    except Exception:
                        continue
                    rec = res[0] if isinstance(res, list) and res else res
                    if isinstance(rec, dict) and rec.get("id"):
                        return {"ok": True, "id": int(rec["id"]),
                                "name": rec.get("name") or g.get("name") or title,
                                "year": _year_from(g.get("year", "")),
                                "platform": (g.get("platform") or {}).get("name", "")}
        return {"ok": False, "error": "no resolvable rom hash"}

    # --- IGDB enrichment (opt-in; needs a Hasheous client API key) --------- #
    async def _igdb_token(self, client_id: str, client_secret: str) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, functools.partial(_igdb_token_sync, client_id, client_secret))

    async def _igdb_game(self, igdb_id: int, client_id: str, token: str):
        """The one expanded request that backs the whole enrichment.

        Field expansion resolves covers, screenshots, artworks, genres and
        companies inline, so this replaces the proxy-era fan-out of one request
        per image id. IGDB answers with an array; we want its single element.
        """
        body = f"{IGDB_GAME_FIELDS} where id = {int(igdb_id)}; limit 1;"
        loop = asyncio.get_running_loop()
        got = await loop.run_in_executor(
            None, functools.partial(_igdb_post_sync, "games", body, client_id, token))
        if isinstance(got, list) and got and isinstance(got[0], dict):
            return got[0]
        return None

    async def _hasheous_igdb_game(self, igdb_id: int, key: str):
        """IGDB's record for a game through Hasheous, in IGDB's own shape."""
        loop = asyncio.get_running_loop()
        got = await loop.run_in_executor(
            None, _hasheous_proxy_get_sync, "Game",
            {"Id": int(igdb_id), "expandColumns": HASHEOUS_IGDB_EXPAND}, key)
        if not isinstance(got, dict) or not got:
            return None
        game = _from_hasheous_proxy(got)
        # Companies arrive as bare ids. Name the developers and publishers,
        # developers first, within a small budget; the rest are dropped rather
        # than shown as numbers.
        ics = [ic for ic in (_igdb_pick(game, "involved_companies") or [])
               if isinstance(ic, dict)
               and (_igdb_pick(ic, "developer") or _igdb_pick(ic, "publisher"))]
        ics.sort(key=lambda ic: not _igdb_pick(ic, "developer"))
        picked = ics[:HASHEOUS_MAX_COMPANIES]

        # All at once, not one after another: this is the price the proxy pays
        # over IGDB's own API (which names companies in the game's request), so
        # it costs one extra round trip rather than four.
        async def _company_name(comp):
            if not isinstance(comp, dict):
                try:
                    comp = await loop.run_in_executor(
                        None, _hasheous_proxy_get_sync, "Company", {"Id": int(comp)}, key)
                except Exception:
                    return None
            return _igdb_pick(comp, "name") if isinstance(comp, dict) else None

        names = await asyncio.gather(*(_company_name(_igdb_pick(ic, "company")) for ic in picked))
        game["involved_companies"] = [{**ic, "company": {"name": str(n)}}
                                      for ic, n in zip(picked, names) if n]
        return game

    async def _igdb_game_by_id(self, igdb_id: int):
        """IGDB's record for one game: through Hasheous with EnhancedGV's app
        key, else (no key, or the proxy failing or knowing no such game) from
        IGDB itself with the user's own credentials, which are only the
        fallback. None when neither is available or both fail."""
        key = _hasheous_app_key()
        if key:
            try:
                game = await self._hasheous_igdb_game(int(igdb_id), key)
                if isinstance(game, dict) and game:
                    return game
            except urllib.error.HTTPError as exc:
                decky.logger.error(f"hasheous igdb proxy: HTTP {exc.code} for game {igdb_id}")
            except Exception as exc:
                decky.logger.error(f"hasheous igdb proxy: game {igdb_id} failed: {exc}")
        cid, token = await self._igdb_ready()
        if cid:
            try:
                game = await self._igdb_game(int(igdb_id), cid, token)
                if isinstance(game, dict):
                    return game
            except urllib.error.HTTPError as exc:
                # 401/403 = rejected credentials, 429 = over the 4 req/s limit.
                # Logged without the credentials themselves.
                decky.logger.error(f"igdb: HTTP {exc.code} for game {igdb_id}")
            except Exception as exc:
                decky.logger.error(f"igdb: game {igdb_id} failed: {exc}")
        return None

    async def _igdb_ready(self):
        """(client_id, token) when IGDB is usable, else (None, None)."""
        cid, secret = _igdb_creds()
        if not (cid and secret):
            return (None, None)
        try:
            return (cid, await self._igdb_token(cid, secret))
        except Exception as exc:
            decky.logger.warning(f"igdb: no token: {exc}")
            return (None, None)

    async def _igdb_search(self, title: str, limit: int = 8):
        """Title -> IGDB game candidates. Hasheous indexes ROM DUMPS, so modern
        console releases are absent from it (Breath of the Wild returns one Wii U
        entry with no ROMs; Animal Crossing returns nothing) or present only as
        rom hacks and bootlegs that outrank the real thing. IGDB indexes GAMES,
        which is what those titles need."""
        cid, token = await self._igdb_ready()
        if not cid:
            return []
        safe = str(title or "").replace('"', " ").strip()[:120]
        if not safe:
            return []
        body = (f'search "{safe}"; '
                'fields name,first_release_date,platforms.name,category,game_type,version_parent,parent_game; '
                f'limit {int(limit)};')
        loop = asyncio.get_running_loop()
        try:
            got = await loop.run_in_executor(
                None, functools.partial(_igdb_post_sync, "games", body, cid, token))
        except Exception as exc:
            decky.logger.warning(f"igdb search failed: {exc}")
            return []
        return got if isinstance(got, list) else []

    async def _igdb_delta(self, igdb_id: int) -> dict:
        """Fetch the IGDB-derived fields for a game, from whichever source is
        available (see _igdb_game_by_id). CACHED ON ITS OWN — never cache the
        merged result: the merge depends on what the Hasheous baseline already
        had, so a cached merge made against one baseline would be served over a
        different one. Also carries the name and the "Features & details" facts,
        so a game matched straight to IGDB needs no second request for them.
        Returns {} when nothing could be fetched."""
        cached = _read_cache_entry("igdb", str(igdb_id))[0]
        # A delta cached before 0.21 has no name: fetch once more to add it,
        # falling back to the old copy if that fails.
        if isinstance(cached, dict) and cached.get("name"):
            return cached

        game = await self._igdb_game_by_id(int(igdb_id))
        if not isinstance(game, dict):
            return cached if isinstance(cached, dict) else {}

        delta = {}

        # Expanded objects: cover/screenshots/artworks arrive as dicts carrying
        # image_id, so no follow-up request is needed to resolve any of them.
        cover_hash = _igdb_pick(_igdb_pick(game, "cover") or {}, "image_id")
        if cover_hash:
            url = _igdb_img(cover_hash, IGDB_SIZE_COVER)
            if url:
                delta["header_image"] = url

        # Screenshots (+ artworks as filler) — the media hero is the whole point
        # of this phase; the keyless baseline has none.
        shots = []
        for obj in (list(_igdb_pick(game, "screenshots") or [])
                    + list(_igdb_pick(game, "artworks") or [])):
            if len(shots) >= IGDB_MAX_SHOTS:
                break
            h = _igdb_pick(obj, "image_id") if isinstance(obj, dict) else None
            thumb, full = _igdb_img(h, IGDB_SIZE_THUMB), _igdb_img(h, IGDB_SIZE_FULL)
            if thumb and full:
                shots.append({"id": int(_igdb_pick(obj, "id") or len(shots)),
                              "thumb": thumb, "full": full})
        if shots:
            delta["screenshots"] = shots

        names = [str(_igdb_pick(g, "name")) for g in (_igdb_pick(game, "genres") or [])
                 if isinstance(g, dict) and _igdb_pick(g, "name")]
        if names:
            delta["genres"] = [{"id": n, "description": n} for n in names]

        devs, pubs = [], []
        for ic in (_igdb_pick(game, "involved_companies") or []):
            if not isinstance(ic, dict):
                continue
            nm = _igdb_pick(_igdb_pick(ic, "company") or {}, "name")
            if not nm:
                continue
            if _igdb_pick(ic, "developer"):
                devs.append(str(nm))
            elif _igdb_pick(ic, "publisher"):
                pubs.append(str(nm))
        if devs:
            delta["developers"] = devs
        if pubs:
            delta["publishers"] = pubs

        summary = _igdb_pick(game, "summary")
        if summary:
            delta["summary_html"] = _sanitize_html(
                "<p>" + html.escape(str(summary), quote=False).replace("\n", "<br>") + "</p>")
            delta["summary_text"] = _summarize(summary)

        url_ = _igdb_pick(game, "url")
        if url_:
            delta["website"] = _safe_url(url_)

        name = _igdb_pick(game, "name")
        if name:
            delta["name"] = str(name)
        delta.update(_igdb_facts(game))

        if delta:
            _write_cache("igdb", str(igdb_id), delta)
        return delta

    async def _igdb_enrich(self, igdb_id: int, base: dict) -> dict:
        """Layer IGDB artwork/details onto a normalized Hasheous AppDetails.

        Best-effort throughout: bad credentials, a rate limit or an unexpected
        shape degrades to the keyless baseline rather than blanking the panel. Hasheous
        data WINS wherever it has some — IGDB only fills what was empty. The one
        exception is `screenshots`, which the baseline can never populate.
        """
        if not igdb_id:
            return base
        delta = await self._igdb_delta(int(igdb_id))
        if not delta:
            return base

        out = dict(base)
        if delta.get("screenshots"):
            out["screenshots"] = delta["screenshots"]
        for field in ("header_image", "website", "developers", "publishers"):
            if delta.get(field) and not out.get(field):
                out[field] = delta[field]
        # Genres: the baseline's are Hasheous tag soup, so prefer IGDB's when it
        # has any — this is a quality upgrade, not a gap-fill.
        if delta.get("genres"):
            out["genres"] = delta["genres"]
        if delta.get("summary_html") and not (base.get("about_html") or "").strip():
            out["about_html"] = delta["summary_html"]
            if not (base.get("short_description") or "").strip():
                out["short_description"] = delta.get("summary_text", "")
        out["igdb_enriched"] = True
        return out

    async def _switch_news_for(self, appdetails: dict) -> dict:
        """News section for a non-Steam provider result: perfectly-nintendo.com's
        update notes when this is recognizably a Switch game,
        the existing "Steam-only" placeholder otherwise (SNES/Genesis/PS1/…
        ROMs matched through the exact same Hasheous/IGDB path have no
        equivalent to try).

        get_all_provider awaits this after the cover and description are
        already in hand, so it waits only SWITCH_NEWS_WAIT for the lookup. A
        slower one (a perfectly-nintendo.com connection drop and retry alone
        takes most of 20 s) keeps running in the background under shield and
        fills the cache; the result says so with `transient`, which makes the
        frontend ask again a minute later instead of keeping the answer for
        half an hour. One lookup per title at a time: a revisit while it runs
        waits on the same task.
        """
        if not _is_switch_platform(appdetails):
            return {"ok": False, "error": "update history is Steam-only"}
        title = str(appdetails.get("name") or "")
        key = _nintendo_slug(title)
        if not hasattr(self, "_switch_news_tasks"):
            self._switch_news_tasks = {}
        task = self._switch_news_tasks.get(key)
        if task is None or task.done():
            task = asyncio.ensure_future(self.get_switch_news(title))
            self._switch_news_tasks[key] = task

            def _settled(t, key=key):
                if self._switch_news_tasks.get(key) is t:
                    del self._switch_news_tasks[key]
                if not t.cancelled() and t.exception() is not None:
                    decky.logger.warning(f"switch update history failed ({title}): {t.exception()}")

            task.add_done_callback(_settled)
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout=SWITCH_NEWS_WAIT)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "update history is still loading", "transient": True}
        except Exception as exc:
            return {"ok": False, "error": f"update history failed: {exc}"}

    async def get_all_provider(self, provider, id, lang: str = "english",
                               cc: str = "us"):
        """Non-Steam metadata aggregate — same AppData shape as get_all, with
        reviews/news/deck = {ok:False} (they hide cleanly in the panel).

        This is the callable the frontend reaches for every non-Steam game
        (src/api.ts -> "get_all_provider"), so without it the whole Hasheous
        path answers "unknown method" and no non-Steam panel can render.
        """
        if provider not in ("hasheous", "igdb"):
            return {"ok": False, "error": f"unknown provider: {provider}"}
        try:
            gid = int(id)
        except Exception:
            return {"ok": False, "error": "invalid provider id"}

        if provider == "igdb":
            # Reuses _igdb_delta wholesale: it already produces the name, cover,
            # screenshots, genres, developers, publishers, summary and facts, from
            # the user's IGDB credentials or EnhancedGV's Hasheous app key.
            delta = await self._igdb_delta(gid)
            if not delta:
                appdetails = {"ok": False, "error": (
                    "IGDB has no data for this game"
                    if _igdb_configured() or _hasheous_app_key()
                    else "it needs an IGDB account, and none is saved")}
            else:
                # On the full contract, never a bare delta: the delta only
                # carries the fields IGDB happened to have, and a missing
                # `movies` list crashed the panel.
                appdetails = _empty_appdetails(str(delta.get("name") or ""))
                appdetails.update(delta)
                # _igdb_delta is an OVERLAY for Hasheous baselines, so it names
                # its prose summary_html/summary_text, keys the panel never
                # reads. Standing alone as a provider, it has to be translated
                # into the AppDetails contract or the description renders empty.
                appdetails["about_html"] = delta.get("summary_html", "")
                appdetails["short_description"] = delta.get("summary_text", "")
                appdetails.pop("summary_html", None)
                appdetails.pop("summary_text", None)
                appdetails["igdb_id"] = gid
                appdetails["igdb_enriched"] = True
            return {
                "ok": True, "appid": gid, "appdetails": appdetails,
                "reviews": {"ok": False, "error": "reviews are Steam-only"},
                "news": await self._switch_news_for(appdetails),
                "deck": {"ok": False, "error": "not a Steam app"},
            }
        url = f"{HASHEOUS_BASE}/DataObjects/Game/{gid}"

        def norm(raw):
            if not isinstance(raw, dict) or not raw.get("name"):
                return {"ok": False, "error": "Hasheous has no data for this game"}
            return _normalize_hasheous(raw)

        appdetails = await self._fetch("hasheous", str(gid), url, norm)

        # IGDB artwork rides on top of the keyless baseline. Deliberately AFTER
        # _fetch, never inside norm(): _fetch caches its callback's output, and
        # a merged result cached against one baseline would later be served over
        # a different one. _igdb_delta caches only the IGDB half, so a cached
        # baseline still gets enriched here.
        if isinstance(appdetails, dict) and appdetails.get("ok") is not False:
            try:
                igdb_id = int(appdetails.get("igdb_id") or 0)
            except Exception:
                igdb_id = 0
            if igdb_id:
                appdetails = await self._igdb_enrich(igdb_id, appdetails)

        return {
            "ok": True,
            "appid": gid,
            "appdetails": appdetails,
            "reviews": {"ok": False, "error": "reviews are Steam-only"},
            "news": await self._switch_news_for(appdetails),
            "deck": {"ok": False, "error": "not a Steam app"},
        }

    async def test_igdb(self, game_appid=0):
        """Per-step IGDB probe for the QAM, so a tester can see exactly where
        enrichment stops instead of just 'no artwork appeared'. Never returns the
        credentials — only whether they are set, and the client id's length."""
        client_id, client_secret = _igdb_creds()
        steps = []

        def step(name, ok, detail=""):
            steps.append({"name": name, "ok": bool(ok), "detail": str(detail)[:200]})

        step("Look up emulated games", _feature_non_steam(),
             "on" if _feature_non_steam() else "turn it on above")
        creds = bool(client_id and client_secret)
        app_key = _hasheous_app_key()
        # EnhancedGV's Hasheous app answers first; the user's own account, when
        # saved, is the fallback. The test follows the same order.
        own = creds and not app_key
        if app_key:
            step("IGDB access", True, "through EnhancedGV's Hasheous app"
                 + (", your IGDB account as fallback" if creds else ", no setup needed"))
        elif creds:
            step("Credentials saved", True, "Client ID and Client Secret saved")
        else:
            step("Credentials saved", False,
                 "missing " + (" and ".join(
                     ([] if client_id else ["Client ID"])
                     + ([] if client_secret else ["Client Secret"]))))
            return {"ok": False, "steps": steps, "error": "No IGDB account is saved."}

        token = ""
        if creds:
            name = "Access token from Twitch" if own else "Your IGDB account (fallback)"
            try:
                token = await self._igdb_token(client_id, client_secret)
                step(name, bool(token), "token obtained")
            except urllib.error.HTTPError as exc:
                detail = f"HTTP {exc.code}"
                if exc.code in (400, 401, 403):
                    detail += ": Twitch rejected the Client ID or Client Secret"
                step(name, False, detail)
                if own:
                    return {"ok": False, "steps": steps, "error": detail}
            except Exception as exc:
                step(name, False, str(exc))
                if own:
                    return {"ok": False, "steps": steps, "error": str(exc)}

        # Which game? The one on screen if it is matched to IGDB, directly or
        # through Hasheous, else a known public mapping (Super Metroid) so the
        # access itself can still be tested.
        igdb_id, label = 0, ""
        try:
            rec = _read_matches().get(str(int(game_appid or 0)))
        except Exception:
            rec = None
        if isinstance(rec, dict) and rec.get("provider") == "igdb":
            try:
                igdb_id = int(rec.get("provider_id") or 0)
            except (TypeError, ValueError):
                igdb_id = 0
            label = str(rec.get("name") or "")
        elif isinstance(rec, dict) and rec.get("provider") == "hasheous":
            try:
                raw = await self._fetch(
                    "hasheous", str(rec["provider_id"]),
                    f"{HASHEOUS_BASE}/DataObjects/Game/{int(rec['provider_id'])}",
                    lambda r: _normalize_hasheous(r) if isinstance(r, dict) and r.get("name")
                    else {"ok": False, "error": "Hasheous has no data for this game"})
                igdb_id = int((raw or {}).get("igdb_id") or 0)
                label = (raw or {}).get("name") or ""
            except Exception as exc:
                step("Look up this game on Hasheous", False, str(exc))
        if igdb_id:
            step("This game is linked to IGDB", True, f"{label}, IGDB ID {igdb_id}")
        else:
            igdb_id, label = 1103, "Super Metroid (fallback probe)"
            step("This game is linked to IGDB", False,
                 "no link for this game, so a known one is tested")

        try:
            game = (await self._igdb_game(igdb_id, client_id, token) if own
                    else await self._hasheous_igdb_game(igdb_id, app_key))
            step("IGDB game fetched", isinstance(game, dict),
                 _igdb_pick(game, "name") if isinstance(game, dict)
                 else "IGDB returned no game for that ID")
        except urllib.error.HTTPError as exc:
            detail = f"HTTP {exc.code}"
            if exc.code in (401, 403):
                detail += (": IGDB rejected the access token or Client ID" if own
                           else ": Hasheous rejected EnhancedGV's app key")
            elif exc.code == 429:
                detail += (": more than 4 requests per second" if own
                           else ": too many requests to Hasheous. Try again in a minute.")
            step("IGDB game fetched", False, detail)
            return {"ok": False, "steps": steps, "error": detail}
        except Exception as exc:
            step("IGDB game fetched", False, str(exc))
            return {"ok": False, "steps": steps, "error": str(exc)}

        shots = list(_igdb_pick(game, "screenshots") or [])
        step("Screenshots listed", bool(shots), f"{len(shots)} found")
        sample = ""
        if shots:
            sample = _igdb_img(_igdb_pick(shots[0], "image_id"), IGDB_SIZE_THUMB)
            step("Image address resolved", bool(sample),
                 sample or "the screenshot has no image ID")
        return {"ok": True, "steps": steps, "igdb_id": igdb_id,
                "name": label, "sample_image": sample}

    async def _igdb_resolve(self, title: str, platform: str = ""):
        """Title -> IGDB game id, same result shape as _hasheous_resolve. With
        the game's system known (`platform`, as for _hasheous_resolve), only
        games released on it count, which also picks the right one of two
        same-named games (the 1993 Game Boy "Link's Awakening" or the 2019
        Switch one)."""
        nt = _norm_title(title)
        try:
            games = await self._igdb_search(title)
        except Exception as exc:
            return {"ok": False, "error": f"igdb search: {exc}"}
        if not games:
            return {"ok": False, "error": "no igdb match"}
        wanted = _platforms_from_hint(platform)

        def _plats(g):
            return [str(_igdb_pick(p, "name") or "")
                    for p in (_igdb_pick(g, "platforms") or []) if isinstance(p, dict)]

        if wanted:
            games = [g for g in games
                     if any(_platform_name_is(n, wanted) for n in _plats(g))]
            if not games:
                return {"ok": False, "error": "no igdb match on " + " or ".join(wanted)}
        # IGDB's own search already orders by relevance; only pull an exact
        # title match forward, and prefer a main game over a DLC/bundle entry,
        # and over an edition of it.
        def _rank(g):
            return (0 if _norm_title(_igdb_pick(g, "name")) == nt else 1,
                    0 if int(_igdb_pick(g, "category") or 0) == 0 else 1,
                    _igdb_parent_id(g) > 0)
        best = sorted(games, key=_rank)[0]
        ts = _igdb_pick(best, "first_release_date")
        year = ""
        if ts:
            try:
                year = time.strftime("%Y", time.gmtime(int(ts)))
            except Exception:
                year = ""
        plats = _plats(best)
        shown = next((n for n in plats if wanted and _platform_name_is(n, wanted)),
                     plats[0] if plats else "")
        return {"ok": True, "provider": "igdb", "id": int(_igdb_pick(best, "id") or 0),
                "name": str(_igdb_pick(best, "name") or title), "year": year,
                "platform": shown, "exact": _norm_title(_igdb_pick(best, "name")) == nt}

    async def _hasheous_igdb_resolve(self, title: str, platform: str):
        """Title -> IGDB game id through Hasheous' proxy with EnhancedGV's app
        key: IGDB's own search, and the first way a game is looked up on IGDB
        (the user's own account is the fallback). It finds the modern console
        games Hasheous' ROM index lacks (Kirby and the Forgotten Land has no
        Switch dump there, but is on IGDB). The proxy searches one IGDB
        platform at a time, so this needs the shortcut's system (`platform`, as
        for _hasheous_resolve). Same result shape as _igdb_resolve."""
        key = _hasheous_app_key()
        wanted = _platforms_from_hint(platform)
        query = _search_title(title)
        if not key or not wanted or not query:
            return {"ok": False, "error": "no IGDB search without the system or the app key"}
        nt = _norm_title(query)
        loop = asyncio.get_running_loop()
        searched = 0
        for system in wanted:
            for pid in _IGDB_PLATFORM_IDS.get(system, ()):
                if searched >= HASHEOUS_IGDB_MAX_SEARCHES:
                    break
                searched += 1
                try:
                    got = await loop.run_in_executor(
                        None, _hasheous_proxy_get_sync, f"Search/Platform/{int(pid)}/Game",
                        {"SearchString": query}, key)
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:     # 404 is how it says "no games found"
                        decky.logger.warning(f"hasheous igdb search failed: HTTP {exc.code}")
                    continue
                except Exception as exc:
                    decky.logger.warning(f"hasheous igdb search failed: {exc}")
                    continue
                games = [_from_hasheous_proxy(g) for g in (got if isinstance(got, list) else [])
                         if isinstance(g, dict)]
                games = [g for g in games if _igdb_pick(g, "id") and _igdb_pick(g, "name")]
                if not games:
                    continue
                # IGDB's search already orders by relevance; pull an exact title
                # forward, and a game ahead of its DLC, bundles and editions.
                # With nothing but add-ons, one that names its game goes first:
                # "Super Smash Bros. Ultimate" came back as only mods of it and
                # a DLC bundle, and the bundle names no game to go on to.
                best = sorted(games, key=lambda g: (
                    _norm_title(_igdb_pick(g, "name")) != nt, _igdb_is_addon(g),
                    (_igdb_parent_id(g) > 0) != _igdb_is_addon(g)))[0]
                # An edition or an add-on stands for its game, whose listing has
                # the screenshots and the description: "Super Smash Bros.
                # Ultimate" on the Switch came back as only its Special Edition
                # (a box with a controller in it, no screenshots).
                parent = _igdb_parent_id(best)
                if parent:
                    found = next((g for g in games if _igdb_parent_id(g) == 0
                                  and str(_igdb_pick(g, "id")) == str(parent)), None)
                    if found is None:
                        try:
                            got = await loop.run_in_executor(
                                None, _hasheous_proxy_get_sync, "Game", {"Id": parent}, key)
                            if isinstance(got, dict) and got:
                                found = _from_hasheous_proxy(got)
                        except Exception as exc:
                            decky.logger.warning(f"hasheous igdb: game {parent} failed: {exc}")
                    if isinstance(found, dict) and _igdb_pick(found, "id") and _igdb_pick(found, "name"):
                        best = found
                year = ""
                ts = _igdb_pick(best, "first_release_date")
                if ts:
                    try:
                        year = time.strftime("%Y", time.gmtime(int(ts)))
                    except Exception:
                        year = ""
                try:
                    gid = int(_igdb_pick(best, "id"))
                except (TypeError, ValueError):
                    continue
                return {"ok": True, "provider": "igdb", "id": gid,
                        "name": str(_igdb_pick(best, "name")), "year": year,
                        "platform": system,
                        "exact": _norm_title(_igdb_pick(best, "name")) == nt}
        return {"ok": False, "error": "no igdb match on " + " or ".join(wanted)}

    async def resolve_game(self, game_appid, is_shortcut: bool = False,
                           title: str = "", lang: str = "english", cc: str = "us",
                           platform: str = "", launch=None):
        """Resolve a library game (Steam or non-Steam shortcut) to the SOURCE to
        fetch content for. A saved match wins. Otherwise a Steam game maps to
        itself, and a non-Steam shortcut is searched on Steam first (best result
        auto-accepted); if Steam has nothing AND non-Steam sources are enabled,
        it falls back to IGDB and Hasheous by title. The match is PERSISTED so
        it's never re-identified — only the user changes it.

        For a shortcut, `launch` is its launch command as Steam stores it
        ({"exe", "args", "dir"}); the system it reveals (see _detect_platform)
        narrows the IGDB and Hasheous lookups, and is returned as `system` for
        the Quick Access panel. `platform` names the system outright instead.
        The command itself stays here: only the system's name is ever sent."""
        hint = ""
        if platform:
            hint = "|".join(_platforms_from_hint(platform))
        elif is_shortcut:
            hint = "|".join(_detect_platform(launch))
        res = await self._resolve_game(game_appid, is_shortcut, title, lang, cc, hint)
        if isinstance(res, dict) and is_shortcut:
            res["system"] = hint.split("|") if hint else []
        return res

    async def _resolve_game(self, game_appid, is_shortcut: bool, title: str,
                            lang: str, cc: str, hint: str):
        """resolve_game's work, with the shortcut's system as a `hint`."""
        try:
            game_appid = int(game_appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        rec = _read_matches().get(str(game_appid))
        if rec is not None and not _match_needs_redo(rec, hint):
            return _rec_to_result(rec)

        if is_shortcut:
            res = await self._search_store(title or "", lang, cc)
            steam_ok = isinstance(res, dict) and bool(res.get("ok"))
            items = res.get("items") if steam_ok else []
            nt = _norm_title(title or "")
            exact = next((it for it in items if _norm_title(it.get("name")) == nt), None) if nt else None
            if exact:
                # An exact Steam title match is the best possible source (full
                # store page, media, reviews) — always prefer it.
                store_appid = int(exact["appid"])
            else:
                # No EXACT Steam match. When non-Steam sources are on, try Hasheous
                # BEFORE accepting Steam's fuzzy guess: a retro/emulated title
                # ("Sonic the Hedgehog" for a Genesis ROM) is usually the wrong
                # Steam hit ("Sonic 4"), but Hasheous has the real entry. With the
                # feature OFF this is byte-identical to the old behavior (Steam's
                # best guess, else unmatched).
                if _feature_non_steam():
                    # IGDB goes first whenever it can be searched. It indexes
                    # GAMES, so it answers with the actual release. Hasheous
                    # indexes ROM DUMPS, and its title search surfaces rom hacks,
                    # bootlegs, soundtracks and wrong-platform entries that look
                    # plausible and are not — so asking it first means sometimes
                    # accepting a worse answer when a better one was available.
                    #
                    # IGDB is searched through Hasheous' proxy on EnhancedGV's
                    # app key, which searches per platform, so once the
                    # shortcut's system is known. The user's own IGDB account is
                    # only the fallback: asked when the proxy can't search (no
                    # system), fails, finds nothing, or finds no exact title
                    # (Hasheous may answer from its own copy of IGDB, a plainer
                    # name search than IGDB's), and then preferred only for an
                    # exact title. Hasheous' ROM index comes last, as before.
                    h = {"ok": False}
                    if hint:
                        h = await self._hasheous_igdb_resolve(title or "", hint)
                    if _igdb_configured() and not (h.get("ok") and h.get("exact")):
                        own = await self._igdb_resolve(title or "", hint)
                        if own.get("ok") and (not h.get("ok") or own.get("exact")):
                            h = own
                    if not h.get("ok"):
                        h = await self._hasheous_resolve(title or "", hint)
                    if h.get("ok"):
                        prov_rec = {
                            "provider": h.get("provider", "hasheous"),
                            "provider_id": int(h["id"]),
                            "platform": h.get("platform", ""), "name": h.get("name", ""),
                            "year": h.get("year", ""), "hint": hint, "source": "auto",
                            "gen": MATCH_GENERATION, "ts": int(time.time())}
                        if not steam_ok:
                            # Steam's search failed (throttled, offline), so it
                            # never got a say. Show this answer but don't save
                            # it, or the next open never asks Steam again.
                            return _rec_to_result(prov_rec)
                        async with self._matches_lock():
                            cur = _read_matches()
                            existing = cur.get(str(game_appid))
                            if existing is not None and not _match_needs_redo(existing, hint):
                                return _rec_to_result(existing)
                            cur[str(game_appid)] = prov_rec
                            _write_matches(cur)
                        return _rec_to_result(prov_rec)
                best = _best_match(title or "", items or [])
                if not best:
                    if steam_ok and rec is not None and _match_needs_redo(rec, hint):
                        # A guess saved before the system was known, and nothing
                        # on that system matches now: drop it, so the wrong game
                        # (a Game Boy dump for a Switch game) stops showing.
                        async with self._matches_lock():
                            cur = _read_matches()
                            existing = cur.get(str(game_appid))
                            if existing is not None and _match_needs_redo(existing, hint):
                                del cur[str(game_appid)]
                                _write_matches(cur)
                    return {"ok": True, "store_appid": None, "matched": False,
                            "name": "", "year": "", "reason": "no store page found for this title"}
                store_appid = int(best["appid"])
        else:
            store_appid = game_appid

        ny = await self._name_year(store_appid, lang, cc)
        if not ny.get("ok"):
            # Don't persist a broken record. A Steam game still points at itself
            # (its panel shows the normal "unavailable" path); a non-Steam guess
            # that has no store page stays unmatched.
            return {"ok": True,
                    "store_appid": None if is_shortcut else store_appid,
                    "provider": None if is_shortcut else "steam",
                    "provider_id": None if is_shortcut else store_appid,
                    "matched": bool(not is_shortcut), "name": "", "year": "",
                    "reason": ny.get("error", "no store data")}
        # Persist atomically. Re-read UNDER THE LOCK (the snapshot from the top of
        # this method is stale after the awaits above): a manual set_match — or
        # another game's resolve — may have written meanwhile. Honor an existing
        # record instead of overwriting, so auto-match can NEVER clobber a user's
        # manual choice or drop another game's entry.
        async with self._matches_lock():
            cur = _read_matches()
            existing = cur.get(str(game_appid))
            if existing is not None and not _match_needs_redo(existing, hint):
                return _rec_to_result(existing)
            cur[str(game_appid)] = {
                "store_appid": store_appid, "name": ny["name"], "year": ny["year"],
                "source": "auto", "gen": MATCH_GENERATION, "ts": int(time.time())}
            _write_matches(cur)
        return {"ok": True, "store_appid": store_appid, "provider": "steam",
                "provider_id": store_appid, "name": ny["name"], "year": ny["year"],
                "source": "auto", "matched": True, "from_cache": False}

    async def lookup_store_app(self, id_or_url, lang: str = "english", cc: str = "us"):
        """Validate a user-entered source reference -> name + year.

        Same field as before: a bare number or a Steam URL still means Steam. A
        `igdb:<id>` / `hasheous:<id>` prefix (or an igdb.com link) points the
        panel at a non-Steam listing instead, which is how a game Hasheous
        mis-identifies, or hasn't got at all, gets corrected by hand.
        """
        provider, ref = _parse_ref(id_or_url)
        if provider is None:
            return {"ok": False,
                    "error": "Enter a Steam app ID or store link, or igdb:ID / hasheous:ID."}

        if provider == "steam":
            ny = await self._name_year(ref, lang, cc)
            if not ny.get("ok"):
                return {"ok": False, "appid": ref,
                        "error": ny.get("error") or "No store data for that ID."}
            return {"ok": True, "provider": "steam", "appid": ref,
                    "name": ny["name"], "year": ny["year"]}

        if not _feature_non_steam():
            return {"ok": False, "error": "Turn on \"Look up emulated games\" first."}

        if provider == "igdb":
            if not ref:                       # an igdb.com/games/<slug> link
                found = await self._igdb_resolve(_igdb_slug(id_or_url))
                if not found.get("ok"):
                    return {"ok": False, "error": "IGDB has no game for that link."}
                return {"ok": True, "provider": "igdb", "appid": found["id"],
                        "name": found.get("name", ""), "year": found.get("year", ""),
                        "platform": found.get("platform", "")}
            if not (_igdb_configured() or _hasheous_app_key()):
                return {"ok": False, "error": "This needs an IGDB account. Add yours under Non-Steam games."}
            name = (await self._igdb_delta(int(ref))).get("name")
            if not name:
                return {"ok": False, "error": "IGDB has no game with that ID."}
            return {"ok": True, "provider": "igdb", "appid": int(ref),
                    "name": str(name), "year": ""}

        # hasheous
        raw = await self._fetch(
            "hasheous", str(int(ref)),
            f"{HASHEOUS_BASE}/DataObjects/Game/{int(ref)}",
            lambda r: _normalize_hasheous(r) if isinstance(r, dict) and r.get("name")
            else {"ok": False, "error": "Hasheous has no data for this game"})
        if not isinstance(raw, dict) or not raw.get("name"):
            return {"ok": False, "error": "Hasheous has no game with that ID."}
        return {"ok": True, "provider": "hasheous", "appid": int(ref),
                "name": raw.get("name", ""), "year": raw.get("year", "")}

    async def set_match(self, game_appid, store_appid, name: str = "",
                        year: str = "", source: str = "manual", provider: str = "steam"):
        """Persist the source this game pulls from.

        `provider` defaults to "steam" so every existing caller is unchanged;
        "igdb"/"hasheous" write the provider record shape that _rec_to_result
        and get_all_provider already understand. The choice is sticky either way
        — resolve_game returns a saved record before doing any detection.
        """
        try:
            game_appid = int(game_appid)
            store_appid = int(store_appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        provider = str(provider or "steam").lower()
        if provider not in ("steam", "igdb", "hasheous"):
            return {"ok": False, "error": f"unknown provider: {provider}"}
        async with self._matches_lock():
            matches = _read_matches()
            if provider == "steam":
                rec = {"store_appid": store_appid}
            else:
                rec = {"provider": provider, "provider_id": store_appid}
            rec.update({"name": name or "", "year": year or "",
                        "source": source or "manual", "ts": int(time.time())})
            matches[str(game_appid)] = rec
            _write_matches(matches)
        return {"ok": True}

    async def blank_match(self, game_appid):
        """Clear to BLANK: write a sticky 'cleared' record so the game stays
        unmatched and is never auto-matched again (until Re-detect deletes it)."""
        try:
            game_appid = int(game_appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        async with self._matches_lock():
            matches = _read_matches()
            matches[str(game_appid)] = {
                "store_appid": 0, "name": "", "year": "",
                "source": "cleared", "ts": int(time.time())}
            _write_matches(matches)
        return {"ok": True}

    async def clear_match(self, game_appid):
        try:
            game_appid = int(game_appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        async with self._matches_lock():
            matches = _read_matches()
            existed = matches.pop(str(game_appid), None) is not None
            _write_matches(matches)
        return {"ok": True, "existed": existed}

    async def clear_cache(self):
        return {"ok": True, "removed": _purge_cache()}

    async def get_backend_info(self):
        """Report which HTML sanitizer engine actually runs on THIS device, plus
        a live self-test. If html.parser is missing (the case on-device), the
        engine is 'regex' and this must still show tags surviving — proving
        descriptions keep their formatting instead of flattening to text."""
        probe = '<b>x</b><br><img src="/a" width="10">'
        try:
            out = _sanitize_html(probe)
        except Exception as exc:
            out = f"ERR {exc}"
        return {
            "ok": True,
            "html_parser": bool(_HAVE_HTMLPARSER),
            "engine": SANITIZER_ENGINE,
            "selftest_tags": {
                "b": out.count("<b>"),
                "br": out.count("<br"),
                "img": out.count("<img"),
            },
            "python": sys.version.split()[0],
        }

    # --- settings ---------------------------------------------------------- #
    async def get_settings(self, user: str = ""):
        """The settings as the Steam account `user` sees them: the device's, with
        that account's own USER_SETTINGS on top. Without a user, the device's."""
        defaults = {
            "sections": {
                "media": True, "about": True, "features": True,
                "reviews": True, "news": True, "deck": True,
                "similar": True,
            },
            # Which sections start expanded (must mirror the frontend
            # DEFAULT_EXPANDED). Previously omitted here, so a saved value was
            # dropped on load and reset to defaults every Steam restart.
            "expanded": {
                "about": True, "features": False, "deck": False,
                "reviews": False, "news": False,
                "similar": True,
            },
            # The order sections show in; empty = the default order. The frontend
            # checks it (sectionOrder in sections.ts).
            "sectionOrder": [],
            # Suggest a never-played game first on the home screen. On unless
            # the user turns it off; the frontend has no default of its own, so
            # it stays off while the settings can't be read.
            "homePick": True,
            # Count Steam Family games as the user's library. Opt-in.
            "familyGames": False,
            # Similar games and the suggestion also use games from the store. Opt-in: it asks the
            # store for more, and not everyone wants to be shown things to buy.
            "storeGames": False,
            # What a game must at least have to be suggested, in percent: likeness
            # to the game it is suggested for, and positive reviews.
            "minMatch": 50,
            "minReviews": 75,
            # "auto" -> the frontend resolves it to the Steam client language /
            # region at fetch time (resolveLanguage/resolveCountry in lang.ts).
            # An explicit language name here would be a manual override.
            "language": "auto",
            "country": "auto",
            # UI language ("auto" | "en" | "pt-BR"): the plugin's own interface
            # text (settings, section titles, empty-state messages) — separate
            # from "language" above, which is the Steam STORE CONTENT language.
            # "auto" follows the same Steam-locale detection as "language".
            "uiLanguage": "auto",
            # Opt in to pre-release "beta" builds in the update check. Default off
            # so risky test builds never reach stable users.
            "beta": False,
            # Opt in to non-Steam / emulated-game metadata via external providers
            # (Hasheous). OFF by default: when off, resolve_game does Steam
            # title-search only and non-Steam misses stay "unmatched".
            "nonSteamSources": False,
            # IGDB (via Twitch) application credentials. Both empty = the
            # keyless baseline (logo + description only). With them, non-Steam
            # games are enriched from IGDB (cover, screenshots, genres,
            # developers). Free and self-serve: a Twitch account with 2FA and an
            # application registered in the Twitch Developer Portal. Stored
            # locally in this file; the secret is sent ONLY to id.twitch.tv to
            # mint an access token, and is never logged or reported by
            # test_igdb.
            "igdbClientId": "",
            "igdbClientSecret": "",
        }
        _sub = ("sections", "expanded")  # merged as sub-dicts, not replaced
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
                saved = json.load(fh)
            own = _users_of(saved).get(_user_key(user), {})
            for layer in (saved, {k: own[k] for k in USER_SETTINGS if k in own}):
                if not isinstance(layer, dict):
                    continue
                defaults.update(
                    {k: v for k, v in layer.items()
                     if k in defaults and k not in _sub}
                )
                for key in _sub:
                    if isinstance(layer.get(key), dict):
                        defaults[key].update(layer[key])
        except Exception:
            pass
        # The client SECRET never leaves the backend. This method is a
        # string-named RPC with no caller check, so ANY code in the Steam UI —
        # including another Decky plugin — can invoke it; returning the secret
        # made it readable by all of them. The UI only ever needs to know
        # whether one is stored, and it never prefills the field.
        defaults.pop(SECRET_KEY, None)
        defaults["igdbClientSecretSet"] = bool(_igdb_creds()[1])
        # Whether this build carries EnhancedGV's Hasheous app key. Never the key.
        defaults["hasheousAppKey"] = bool(_hasheous_app_key())
        return defaults

    async def clear_igdb_credentials(self):
        """Erase the stored IGDB credentials and every record of them.

        set_settings deliberately treats an absent or empty secret (and, since
        the panel sends a stale copy of its settings, an absent or empty client
        id) as "leave it alone". Removal therefore needs its own explicit call —
        this one. It is the only path that erases, and it erases everything:

          * both keys are REMOVED from settings.json, not blanked. Leaving
            "igdbClientSecret": "" behind is still a record that a secret was
            once configured here.
          * the old settings.json contents are overwritten before the file is
            replaced, so the secret is not left sitting in free space. The
            overwrite goes through a handle opened before the swap, so there is
            never a moment where settings.json is a file full of zeroes.
          * the cached access token — itself a live ~60-day credential minted
            from the pair — is overwritten and deleted.
          * a half-written .tmp from an interrupted save is removed; it can hold
            a full copy of both values.
          * IGDB data cached with them is dropped, so nothing fetched with
            those credentials outlives them. Steam and Hasheous data stay:
            neither was fetched with them, and dropping Steam's would make
            every game refetch at once from its most rate-limited endpoint.

        Nothing else holds them: they are read from the file on demand rather
        than cached in memory, and no code path logs or reports either value.
        See _secure_delete for the honest limit of the overwrite.
        """
        try:
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
                    saved = json.load(fh)
            except Exception:
                saved = {}
            if not isinstance(saved, dict):
                saved = {}
            had = bool(str(saved.get("igdbClientId", "") or "").strip()
                       or str(saved.get(SECRET_KEY, "") or "").strip())
            saved.pop("igdbClientId", None)
            saved.pop(SECRET_KEY, None)

            os.makedirs(SETTINGS_DIR, exist_ok=True)
            tmp = SETTINGS_FILE + ".tmp"
            # Before reusing the path: an interrupted save can have left a full
            # copy of both values here. Shred it now — opening with O_TRUNC
            # would free those blocks without overwriting them, and by the time
            # this write has been os.replace'd into place the path is gone.
            stale_removed = _secure_delete(tmp)

            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(saved, fh, indent=2)
                fh.flush()
                os.fsync(fh.fileno())

            # Opened BEFORE the swap so it still refers to the outgoing file
            # after os.replace unlinks it; the zeroes then land on the blocks
            # that hold the secret, and closing the handle frees them. Doing it
            # this way round means a crash mid-wipe loses nothing.
            old = None
            try:
                old = os.open(SETTINGS_FILE, os.O_WRONLY)
                old_size = os.fstat(old).st_size
            except Exception:
                old, old_size = None, 0
            os.replace(tmp, SETTINGS_FILE)
            if old is not None:
                try:
                    if old_size:
                        os.write(old, b"\0" * old_size)
                        os.fsync(old)
                finally:
                    try:
                        os.close(old)
                    except Exception:
                        pass

            token_removed = _secure_delete(IGDB_TOKEN_FILE)

            # Artwork and descriptions fetched with those credentials.
            cached = _purge_cache("igdb")

            return {"ok": True, "hadCredentials": had, "tokenRemoved": token_removed,
                    "staleTempRemoved": stale_removed, "cachedFilesRemoved": cached}
        except Exception as exc:
            decky.logger.error(f"clear_igdb_credentials failed: {exc}")
            return {"ok": False, "error": str(exc)}

    async def set_settings(self, settings: dict, user: str = ""):
        """Save `settings`. What belongs to a person (USER_SETTINGS) is kept under
        the Steam account `user`; everyone else's, and the device's own copy that
        new users start from, stay as they are."""
        try:
            # A cached access token belongs to one client id/secret pair. If
            # either changed, the cached token is either wrong or about to be,
            # so drop it rather than let a stale token mask new credentials.
            prev_id, prev_secret = _igdb_creds()
            new_id = str(settings.get("igdbClientId", "") or "").strip()
            new_secret = str(settings.get(SECRET_KEY, "") or "").strip()
            if ((new_id and new_id != prev_id)
                    or (new_secret and new_secret != prev_secret)):
                _igdb_forget_token()
        except Exception:
            pass
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            try:
                os.chmod(SETTINGS_DIR, 0o700)
            except Exception:
                pass
            # get_settings redacts the secret, and the frontend writes back what
            # it was given — so an incoming payload with no secret means "leave
            # it alone", not "erase it". Only an explicit non-empty value sets a
            # new one, and only clear_igdb_credentials removes it.
            #
            # The SAME rule has to cover the client id, for a different reason:
            # the Quick Access panel loads its settings object once when it
            # mounts and hands that copy to every toggle (QuickAccessSettings
            # .tsx: DEFAULTS -> loaded in a mount effect -> spread by persist()).
            # Saving credentials does not refresh it, so the first toggle flipped
            # after a first-time save writes the EMPTY id it mounted with. That
            # blanked the id while leaving the secret on disk: IGDB silently went
            # back to the keyless baseline, the cached token was dropped, and the
            # "Remove credentials" button hid itself because the panel decides
            # that from the id. An empty id therefore means "leave it alone" too.
            merged = dict(settings)
            kept_id, kept_secret = _igdb_creds()
            if not str(merged.get("igdbClientId", "") or "").strip() and kept_id:
                merged["igdbClientId"] = kept_id
            if not str(merged.get(SECRET_KEY, "") or "").strip() and kept_secret:
                merged[SECRET_KEY] = kept_secret
            merged.pop("igdbClientSecretSet", None)  # a report, not a setting
            merged.pop("hasheousAppKey", None)       # likewise
            merged.pop("users", None)                # only ever written below
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
                    before = json.load(fh)
            except Exception:
                before = {}
            users = _users_of(before)
            key = _user_key(user)
            if key:
                # What wasn't sent stays as it was: a panel that saves before its
                # settings have loaded mustn't turn a user's choice back around.
                users[key] = {**users.get(key, {}),
                              **{k: merged.pop(k) for k in USER_SETTINGS if k in merged}}
                merged.update({k: before[k] for k in USER_SETTINGS if k in before})
            if users:
                merged["users"] = users
            tmp = SETTINGS_FILE + ".tmp"
            # 0600 from the moment of creation. open(tmp, "w") would have used
            # 0666 & ~umask = 0644, and os.replace carries that mode onto the
            # real file — which is how a Twitch client secret ended up
            # world-readable next to a 0600 token file.
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(merged, fh, indent=2)
            os.replace(tmp, SETTINGS_FILE)
            return {"ok": True}
        except Exception as exc:
            decky.logger.error(f"set_settings failed: {exc}")
            return {"ok": False, "error": str(exc)}

    # --- home screen suggestion --------------------------------------------- #
    async def get_home_pick(self, user: str):
        """What has been suggested to the Steam account `user` so far."""
        return _home_pick_state(_read_home_picks().get(_user_key(user)))

    async def set_home_pick(self, user: str, state: dict):
        """Save that for `user`, leaving other accounts' alone. Nothing here waits,
        so two saves can't interleave."""
        key = _user_key(user)
        if not key:
            return {"ok": False, "error": "no Steam user"}
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            picks = {**_read_home_picks(), key: _home_pick_state(state)}
            tmp = HOME_PICKS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(picks, fh)
            os.replace(tmp, HOME_PICKS_FILE)  # atomic
            return {"ok": True}
        except Exception as exc:
            decky.logger.error(f"set_home_pick failed: {exc}")
            return {"ok": False, "error": str(exc)}

    # --- video connectivity self-test --------------------------------------- #
    async def test_video(self, appid: int):
        """Fetch the first 64KB of each trailer candidate FROM THIS DEVICE and
        report status/bytes/ms — splits 'CDN refuses this device' from
        'client-side playback problem' in one press."""
        try:
            appid = int(appid)
        except Exception:
            return {"ok": False, "error": "invalid appid"}
        details = await self.get_appdetails(appid)
        movies = (details or {}).get("movies") or []
        if not movies:
            return {"ok": False, "error": "no trailers for this game"}
        sources = (movies[0].get("sources") or [])[:4]
        if not sources:
            return {"ok": False, "error": "this trailer has no playable source"}

        def probe(url: str) -> dict:
            # Candidates come from appdetails, i.e. from the network. Without a
            # scheme check this diagnostic reads file:// and probes the LAN on
            # behalf of whoever controls that response.
            if urllib.parse.urlsplit(url).scheme != "https":
                return {"url": str(url)[:60], "status": 0, "error": "non-https source"}
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-65535"}
            )
            t0 = time.time()
            try:
                # Verified like every other request: a certificate failure is
                # reported as itself, which is what this probe is for.
                resp = urllib.request.urlopen(req, timeout=12, context=_SSL_CTX)
                with resp:
                    data = resp.read(65536)
                    return {
                        "url": url.split("steamstatic.com")[-1][:60],
                        "status": getattr(resp, "status", 200),
                        "bytes": len(data),
                        "ms": int((time.time() - t0) * 1000),
                    }
            except Exception as exc:
                return {
                    "url": url.split("steamstatic.com")[-1][:60],
                    "status": 0,
                    "error": str(exc)[:120],
                    "ms": int((time.time() - t0) * 1000),
                }

        loop = asyncio.get_running_loop()
        results = await asyncio.gather(
            *[loop.run_in_executor(None, probe, u) for u in sources]
        )
        return {"ok": True, "results": list(results)}

    # --- in-plugin updates -------------------------------------------------- #
    def _installed_version(self) -> str:
        try:
            with open(os.path.join(decky.DECKY_PLUGIN_DIR, "package.json"),
                      "r", encoding="utf-8") as fh:
                return json.load(fh).get("version", "0.0.0")
        except Exception:
            return "0.0.0"

    @staticmethod
    def _ver_tuple(v: str):
        """Order versions with prereleases BELOW the release they precede.

        The old form stripped every non-digit, so "0.19.0-beta" collapsed to
        (0,19,0) — identical to the finished 0.19.0, meaning a beta tester was
        told "up to date" forever and never offered the real release. Worse,
        "0.17.0-beta.1" became (0,17,0,1), which sorts ABOVE (0,17,0) and offered
        a prerelease as an upgrade over the finished version.

        Now: compare the numeric core first, then rank release (1) above
        prerelease (0), tie-broken by the prerelease label so beta.2 > beta.1.
        """
        try:
            core, _, pre = str(v).lstrip("vV").partition("-")
            nums = tuple(int(x) for x in re.sub(r"[^0-9.]", "", core).split(".") if x)
            if not nums:
                return ((0,), 1, ())
            # Natural order for the label: "beta.10" must beat "beta.9", which
            # plain string comparison gets wrong.
            label = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split(".") if p)
            return (nums, 0 if pre else 1, label)
        except Exception:
            return ((0,), 1, ())

    async def check_update(self, beta: bool = False):
        """Newest GitHub release vs the installed version (+ notes + download URL).

        Stable channel uses the `releases/latest` endpoint, which EXCLUDES
        pre-releases — so a `-beta` build is invisible to stable users. The beta
        channel looks at all releases (pre-releases included) and takes the
        highest version, so opting in is the ONLY way to be offered a beta, and
        a beta tester is still offered the stable release once it ships.
        """
        current = self._installed_version()
        try:
            loop = asyncio.get_running_loop()
            if beta:
                # Beta channel: consider pre-releases too, and take the HIGHEST
                # version rather than the most recently created — a stable
                # release cut after a beta must still win over it.
                rels = await loop.run_in_executor(
                    None, _http_get_json,
                    "https://api.github.com/repos/Featherwolf/EnhancedGV/releases?per_page=20")
                # Only tags this plugin knows how to read and install: an
                # oddly named pre-release must not become "the latest beta".
                cands = [r for r in (rels if isinstance(rels, list) else [])
                         if isinstance(r, dict) and not r.get("draft")
                         and _RELEASE_TAG_RE.fullmatch(str(r.get("tag_name", "")))]
                raw = max(cands, key=lambda r: self._ver_tuple(str(r.get("tag_name", ""))),
                          default={})
            else:
                raw = await loop.run_in_executor(
                    None, _http_get_json,
                    "https://api.github.com/repos/Featherwolf/EnhancedGV/releases/latest")
            tag = str(raw.get("tag_name", ""))
            latest = tag.lstrip("v")
            zip_url = ""
            for a in raw.get("assets") or []:
                if a.get("name") == "EnhancedGV.zip":
                    zip_url = _github_url(a.get("browser_download_url", ""))
                    break
            return {
                "ok": True,
                "current": current,
                "latest": latest,
                "tag": tag,
                "installable": self._installable(raw, tag),
                "notes": raw.get("body") or "",
                "has_update": bool(latest) and self._ver_tuple(latest) > self._ver_tuple(current),
                "prerelease": bool(raw.get("prerelease")),
                "channel": "beta" if beta else "stable",
                "url": _github_url(raw.get("html_url", "")),
                "zip_url": zip_url,
            }
        except Exception as exc:
            decky.logger.error(f"check_update failed: {exc}")
            return {"ok": False, "error": str(exc), "current": current,
                    "channel": "beta" if beta else "stable"}

    def _installable(self, rel, tag: str) -> bool:
        return (bool(_RELEASE_TAG_RE.fullmatch(tag))
                and self._ver_tuple(tag) >= self._ver_tuple(RELEASE_MIN_INSTALLABLE)
                and _release_asset(rel, tag) is not None)

    async def list_releases(self):
        """Every published release this panel can install, newest first: the
        current stable, any beta, and the stable builds before them."""
        current = self._installed_version()
        try:
            loop = asyncio.get_running_loop()
            rels = await loop.run_in_executor(
                None, _http_get_json, f"{RELEASES_API}?per_page=30")
        except Exception as exc:
            decky.logger.error(f"list_releases failed: {exc}")
            return {"ok": False, "error": str(exc), "current": current, "releases": []}
        out = []
        for rel in rels if isinstance(rels, list) else []:
            if not isinstance(rel, dict) or rel.get("draft"):
                continue
            tag = str(rel.get("tag_name") or "")
            if not _RELEASE_TAG_RE.fullmatch(tag):
                continue
            version = tag[1:]
            if self._ver_tuple(version) < self._ver_tuple(RELEASE_MIN_INSTALLABLE):
                continue
            out.append({
                "tag": tag,
                "version": version,
                "prerelease": bool(rel.get("prerelease")),
                "published": str(rel.get("published_at") or "")[:10],
                "url": _github_url(rel.get("html_url", "")),
                "installable": self._installable(rel, tag),
                "installed": self._ver_tuple(version) == self._ver_tuple(current),
                "newer": self._ver_tuple(version) > self._ver_tuple(current),
                "self_update": self._ver_tuple(version) >= self._ver_tuple(RELEASE_FIRST_SELF_UPDATE),
            })
        out.sort(key=lambda r: self._ver_tuple(r["version"]), reverse=True)
        return {"ok": True, "current": current, "releases": out[:12]}

    async def prepare_update(self, tag: str = ""):
        """Download and check one release, then return what the frontend hands
        to Decky's installer: a local file, its SHA-256 and the install type.
        Decky then asks the user to confirm before it changes anything."""
        tag = str(tag or "").strip()
        if not _RELEASE_TAG_RE.fullmatch(tag):
            return {"ok": False, "error": "That isn't an EnhancedGV release tag."}
        version = tag[1:]
        if self._ver_tuple(version) < self._ver_tuple(RELEASE_MIN_INSTALLABLE):
            return {"ok": False, "error": f"Versions before {RELEASE_MIN_INSTALLABLE} "
                                          "no longer work with the Steam store."}
        try:
            loop = asyncio.get_running_loop()
            res = await loop.run_in_executor(None, _prepare_release_sync, tag)
        except urllib.error.HTTPError as exc:
            decky.logger.error(f"prepare_update {tag}: HTTP {exc.code}")
            if exc.code == 404:
                return {"ok": False, "error": f"{tag} isn't a published release."}
            return {"ok": False, "error": f"GitHub answered with an error (HTTP {exc.code}). "
                                          "Try again in a minute."}
        except Exception as exc:
            decky.logger.error(f"prepare_update {tag} failed: {exc}")
            return {"ok": False, "error": f"Couldn't download {tag}: {exc}"}
        if not res.get("ok"):
            decky.logger.warning(f"prepare_update {tag}: {res.get('error')}")
            return res
        current = self._ver_tuple(self._installed_version())
        wanted = self._ver_tuple(version)
        kind = (INSTALL_UPDATE if wanted > current
                else INSTALL_DOWNGRADE if wanted < current else INSTALL_REINSTALL)
        decky.logger.info(f"prepared {tag} for Decky's installer (type {kind})")
        return {"ok": True, "artifact": "file://" + res["path"], "name": PLUGIN_NAME,
                "version": version, "hash": res["hash"], "install_type": kind}

    async def get_patch_notes(self, version: str = ""):
        """Return the CHANGELOG section for a version (default: the installed one).
        CHANGELOG.md is bundled in the plugin, so this works offline."""
        version = (version or self._installed_version()).lstrip("v")
        try:
            with open(os.path.join(decky.DECKY_PLUGIN_DIR, "CHANGELOG.md"),
                      "r", encoding="utf-8") as fh:
                text = fh.read()
        except Exception as exc:
            return {"ok": False, "version": version, "error": str(exc)}
        base = version.split("-", 1)[0]
        m = (re.search(rf"^## v{re.escape(version)}\s*?\n(.*?)(?=^## |\Z)",
                       text, re.S | re.M)
             # A beta build is stamped "X.Y.Z-beta" but its notes live under
             # "## vX.Y.Z" — a beta carries the version it becomes.
             or re.search(rf"^## v{re.escape(base)}\s*?\n(.*?)(?=^## |\Z)",
                          text, re.S | re.M))
        return {"ok": True, "version": version,
                "notes": m.group(1).strip() if m else ""}

