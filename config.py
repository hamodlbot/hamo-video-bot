"""All settings come from environment variables so the same code runs
locally, in Docker, and on the hosting platform without edits."""

import os


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw)
    except ValueError:
        return default


def _ids(name: str) -> set:
    raw = os.environ.get(name, "")
    out = set()
    for piece in raw.replace(" ", "").split(","):
        if piece.lstrip("-").isdigit():
            out.add(int(piece))
    return out


# --- Telegram ---------------------------------------------------------------
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()

# Override only if you run your own Bot API server (that is what lifts the
# 50 MB upload limit to 2 GB). Left alone, it talks to Telegram directly.
API_BASE = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")

# Only these Telegram user ids may use the bot. Empty = the bot answers
# everyone with their own id and refuses to download (safe first boot).
ALLOWED_IDS = _ids("ALLOWED_USER_IDS")

# Running on your own laptop: the bot stays inert until someone sends the
# pairing code printed in the terminal window. That first message binds the
# bot to that numeric Telegram id for good. Off by default, and never used
# together with ALLOWED_USER_IDS.
PAIRING_MODE = os.environ.get("PAIRING_MODE", "").strip().lower() in ("1", "true", "yes")
PAIRING_CODE = os.environ.get("PAIRING_CODE", "").strip()

# Dormant switch for a future server deployment, where a datacenter IP makes
# YouTube and Instagram refuse anonymous downloads. Nothing in the delivered
# laptop build turns this on, and no user-facing text mentions it.
ALLOW_COOKIE_UPLOAD = os.environ.get("ALLOW_COOKIE_UPLOAD", "").strip().lower() in ("1", "true", "yes")

# --- Files and limits -------------------------------------------------------
DATA_DIR = os.environ.get("DATA_DIR", "/data")
COOKIES_FILE = os.path.join(DATA_DIR, "cookies.txt")
DB_PATH = os.path.join(DATA_DIR, "bot.db")

# Telegram's hard cap for files a bot uploads is 50 MB.
MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 50)
# Over that cap the bot hands out a one-time download link from its own web
# server instead of shrinking the video.
LINK_ENABLED = os.environ.get("LINK_ENABLED", "1").strip().lower() in ("1", "true", "yes")
LINK_DIR = os.path.join(DATA_DIR, "links")
LINK_TTL_SEC = _int("LINK_TTL_SEC", 1800)
# Above the cap there is no reason to stay at 1080p, so the link path asks for
# the best the source offers up to this height (4K), merged without re-encode.
LINK_MAX_HEIGHT = _int("LINK_MAX_HEIGHT", 2160)
# One big file on the volume at a time, and never fill the disk.
LINK_MAX_ACTIVE = _int("LINK_MAX_ACTIVE", 1)
LINK_MIN_FREE_MB = _int("LINK_MIN_FREE_MB", 60)
# What we aim for, so the upload does not fail at the last second.
SAFE_TARGET_MB = _int("SAFE_TARGET_MB", 46)
# Refuse absurdly long videos (2 hours by default).
MAX_DURATION_SEC = _int("MAX_DURATION_SEC", 7200)
# One download may not run longer than this.
DOWNLOAD_TIMEOUT_SEC = _int("DOWNLOAD_TIMEOUT_SEC", 900)
# How many downloads run at the same time (free hosts have ~0.1 CPU).
MAX_CONCURRENT_DOWNLOADS = _int("MAX_CONCURRENT_DOWNLOADS", 2)
# Delete leftovers older than this on boot.
TMP_MAX_AGE_SEC = _int("TMP_MAX_AGE_SEC", 6 * 3600)

# --- Web server (needed by Render and other web hosts) ----------------------
PORT = _int("PORT", 8080)
# 0.0.0.0 on a host; 127.0.0.1 on a laptop so Windows does not ask about the
# firewall every time.
HEALTH_HOST = os.environ.get("HEALTH_HOST", "0.0.0.0").strip() or "0.0.0.0"

# --- proxy (dormant) ------------------------------------------------------
# A datacenter IP is refused by YouTube at the page level, so a server
# deployment needs a residential/mobile proxy to download from YouTube.
# Set PROXY_URL (http://user:pass@host:port or socks5://...) to route yt-dlp
# through it. Empty = direct connection.
PROXY_URL = os.environ.get("PROXY_URL", "").strip()

# --- ffmpeg ---------------------------------------------------------------
# Only needed on Windows, where ffmpeg is not already installed: run.py puts
# it in ./bin and points here.
FFMPEG_DIR = os.environ.get("FFMPEG_DIR", "").strip()

# --- Logging ----------------------------------------------------------------
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

# --- Product seams (see entitlement.py) -------------------------------------
# Every user starts on this plan. Nothing here charges money.
DEFAULT_PLAN = os.environ.get("DEFAULT_PLAN", "free")
# Per-plan daily download allowance. 0 = unlimited.
PLAN_DAILY_LIMIT = {
    "free": _int("FREE_DAILY_LIMIT", 0),
    "pro": 0,
}

BOT_VERSION = "1.0.0"

# --- free tier and rewarded-ad unlock --------------------------------------
# Free tier: this many downloads a day, capped at FREE_MAX_HEIGHT pixels.
FREE_DAILY_LIMIT = _int("FREE_DAILY_LIMIT", 3)
FREE_MAX_HEIGHT = _int("FREE_MAX_HEIGHT", 1080)
# Watching one rewarded ad adds this many downloads for UNLOCK_HOURS hours.
UNLOCK_BONUS_DOWNLOADS = _int("UNLOCK_BONUS_DOWNLOADS", 3)
# The free plan's daily allowance is the free tier, not "unlimited".
PLAN_DAILY_LIMIT["free"] = FREE_DAILY_LIMIT
UNLOCK_HOURS = _int("UNLOCK_HOURS", 24)

# --- how the ad gate behaves (one value flips the whole policy) ------------
# every_3_from_start: one rewarded ad before the first download, then one ad
#                     for every AD_CREDITS_PER_AD downloads after that.
# free_first_3:       FREE_DAILY_LIMIT free downloads a day, then an ad buys
#                     AD_CREDITS_PER_AD more for UNLOCK_HOURS hours.
# off:                no ad gate at all.
AD_GATE_MODE = os.environ.get("AD_GATE_MODE", "every_3_from_start").strip().lower()
AD_GATE_MODES = ("every_3_from_start", "free_first_3", "off")
if AD_GATE_MODE not in AD_GATE_MODES:
    AD_GATE_MODE = "every_3_from_start"

# Downloads bought by one completed ad, and the pause between two ads so the
# same person cannot farm the slot. A new user starts with this many free
# downloads, so in every_3_from_start mode the first ad lands on download
# AD_CREDITS_PER_AD + 1 (10 by default), then one ad per AD_CREDITS_PER_AD.
AD_CREDITS_PER_AD = _int("AD_CREDITS_PER_AD", 10)
AD_CREDITS_COOLDOWN_SEC = _int("AD_CREDITS_COOLDOWN_SEC", 60)

# --- mini app (the unlock page) -------------------------------------------
# Public HTTPS base URL of this service, e.g. https://bot.up.railway.app.
# Railway sets RAILWAY_PUBLIC_DOMAIN, so it works without extra setup.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
if not PUBLIC_URL:
    _domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
    PUBLIC_URL = f"https://{_domain}" if _domain else ""

# AdsGram reward block id from the publisher dashboard. Empty = the unlock
# button is shown but the page says the ad slot is not configured yet.
ADSGRAM_BLOCK_ID = os.environ.get("ADSGRAM_BLOCK_ID", "").strip()

# A session token the bot hands to the mini app, and the guard rails around it.
UNLOCK_SESSION_TTL_SEC = _int("UNLOCK_SESSION_TTL_SEC", 600)
UNLOCK_MIN_COMPLETE_SEC = _int("UNLOCK_MIN_COMPLETE_SEC", 15)
INITDATA_MAX_AGE_SEC = _int("INITDATA_MAX_AGE_SEC", 600)

# Telegram ids allowed to see /admin. Defaults to the bot's allowlist.
ADMIN_IDS = _ids("ADMIN_IDS") or ALLOWED_IDS

# --- public mode -----------------------------------------------------------
# On: anyone who finds the bot may use it. The owner keeps the admin commands
# and the allowlist stays in place for /admin, but it no longer gates access.
PUBLIC_MODE = os.environ.get("PUBLIC_MODE", "").strip().lower() in ("1", "true", "yes")
