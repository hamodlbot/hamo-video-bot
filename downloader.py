"""Downloading, via yt-dlp used as a library.

Two things matter here:

1. Telegram bots may upload 50 MB at most, so the downloader plans a quality
   that fits *before* it starts, and steps down if the real file is bigger
   than the estimate. It never silently drops a video.
2. A datacenter IP gets refused by YouTube ("Sign in to confirm you're not a
   bot") and by Instagram/TikTok/facebook. yt-dlp's own fix is a cookies file
   from a real browser, so the bot accepts one and uses it for every download.
"""

import logging
import os
import re
import time

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError, ExtractorError, UnsupportedError

import config

log = logging.getLogger(__name__)

# Highest first. The bot picks the tallest one whose file still fits.
LADDER = (1080, 720, 480, 360, 240)

try:  # curl_cffi is optional; without it TikTok and friends refuse us
    from yt_dlp.networking.impersonate import ImpersonateTarget
except Exception:  # pragma: no cover - older yt-dlp
    ImpersonateTarget = None


class DownloadFailed(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


class Cancelled(Exception):
    pass


class TooBig(Exception):
    def __init__(self, path: str, size: int, height: int | None):
        super().__init__(f"{size} bytes")
        self.path = path
        self.size = size
        self.height = height


class _YdlLogger:
    """yt-dlp is noisy; keep it in our log at debug level."""

    def debug(self, msg):
        if msg.startswith("[debug] "):
            log.debug(msg)

    def info(self, msg):
        log.debug(msg)

    def warning(self, msg):
        log.debug("yt-dlp warning: %s", msg)

    def error(self, msg):
        log.warning("yt-dlp error: %s", msg)


def _impersonate_target():
    if ImpersonateTarget is None:
        return None
    try:
        return ImpersonateTarget(client="chrome")
    except Exception:
        return None


def base_opts(cookies_file: str | None = None) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
        "cachedir": os.path.join(config.DATA_DIR, "yt-dlp-cache"),
        "windowsfilenames": True,
        "js_runtimes": {"deno": {}, "node": {}},
        "logger": _YdlLogger(),
    }
    if config.PROXY_URL:
        opts["proxy"] = config.PROXY_URL
    if config.FFMPEG_DIR and os.path.isdir(config.FFMPEG_DIR):
        opts["ffmpeg_location"] = config.FFMPEG_DIR
    if cookies_file and os.path.exists(cookies_file) and os.path.getsize(cookies_file) > 0:
        opts["cookiefile"] = cookies_file
    target = _impersonate_target()
    if target is not None:
        opts["impersonate"] = target
    return opts


# ---------------------------------------------------------------- helpers
def _has_video(fmt: dict) -> bool:
    return (fmt.get("vcodec") or "none") != "none"


def _has_audio(fmt: dict) -> bool:
    return (fmt.get("acodec") or "none") != "none"


def _size_of(fmt: dict, duration: float) -> float | None:
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if size:
        return float(size)
    tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
    if tbr and duration:
        return float(tbr) * 1000 / 8 * float(duration)
    return None


def _quality_rank(fmt: dict) -> tuple:
    """Prefer mp4/h264: Telegram previews it and every platform re-accepts it."""
    ext = (fmt.get("ext") or "").lower()
    vcodec = (fmt.get("vcodec") or "").lower()
    friendly = 1 if ext == "mp4" else 0
    h264 = 1 if vcodec.startswith("avc") or vcodec.startswith("h264") else 0
    return (friendly, h264, fmt.get("height") or 0, fmt.get("tbr") or 0)


def _first_video(info: dict) -> dict:
    if info is None:
        raise DownloadFailed("unsupported", "empty info")
    if info.get("entries") is not None:
        entries = [e for e in info["entries"] if e]
        if not entries:
            raise DownloadFailed("unsupported", "empty playlist")
        info = entries[0]
    return info


def estimate_size(info: dict, height: int) -> float | None:
    """Rough total bytes for a video capped at `height`, or None if unknown."""
    formats = info.get("formats") or []
    duration = info.get("duration") or 0
    videos = [f for f in formats if _has_video(f) and (f.get("height") or 0) <= height]
    if not videos:
        videos = [f for f in formats if _has_video(f)]
    if not videos:
        return None
    video = max(videos, key=_quality_rank)
    total = _size_of(video, duration)
    if total is None:
        return None
    if not _has_audio(video):
        audios = [f for f in formats if _has_audio(f) and not _has_video(f)]
        if audios:
            audio_size = _size_of(max(audios, key=_quality_rank), duration)
            if audio_size is None:
                return None
            total += audio_size
    return total


def plan_height(info: dict, target_bytes: int) -> int:
    """Tallest quality whose estimated file fits under target_bytes."""
    known = {h: estimate_size(info, h) for h in LADDER}
    fitting = [h for h, size in known.items() if size is not None and size <= target_bytes]
    if fitting:
        return max(fitting)
    if all(size is None for size in known.values()):
        # Nothing to estimate from: start at 720p and verify after download.
        return 720
    return min(LADDER)


def format_selector(height: int) -> str:
    return (
        f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
        f"bv*[height<={height}]+ba/b[height<={height}]/b"
    )


def probe(url: str, cookies_file: str | None = None) -> dict:
    try:
        with YoutubeDL(base_opts(cookies_file)) as ydl:
            info = ydl.extract_info(url, download=False)
    except (DownloadError, ExtractorError, UnsupportedError) as exc:
        raise DownloadFailed(classify(exc), str(exc)) from None
    return _first_video(info)


def download(
    url: str,
    height: int | None,
    cookies_file: str | None,
    workdir: str,
    mode: str = "video",
    on_progress=None,
    on_stage=None,
    cancel=None,
) -> tuple[str, dict]:
    """Download into workdir. Returns (file path, info dict)."""
    os.makedirs(workdir, exist_ok=True)
    started = time.time()

    def hook(status: dict):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if time.time() - started > config.DOWNLOAD_TIMEOUT_SEC:
            raise DownloadFailed("timeout", "download exceeded time budget")
        if on_progress is not None:
            on_progress(status)

    def pp_hook(status: dict):
        if on_stage is not None and status.get("status") == "started":
            on_stage(status.get("postprocessor") or "merge")

    if mode == "audio":
        selector = "ba[ext=m4a]/ba/b"
    else:
        selector = format_selector(height or 720)

    opts = base_opts(cookies_file)
    opts.update(
        {
            "format": selector,
            "outtmpl": os.path.join(workdir, "%(title).70B-%(id)s.%(ext)s"),
            "merge_output_format": "mp4",
            "progress_hooks": [hook],
            "postprocessor_hooks": [pp_hook],
        }
    )

    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            info = _first_video(info)
            path = None
            requested = info.get("requested_downloads") or []
            if requested:
                path = requested[0].get("filepath") or requested[0].get("_filename")
            if not path:
                path = ydl.prepare_filename(info)
    except Cancelled:
        raise
    except DownloadFailed:
        raise
    except (DownloadError, ExtractorError, UnsupportedError) as exc:
        raise DownloadFailed(classify(exc), str(exc)) from None

    if not path or not os.path.exists(path):
        raise DownloadFailed("other", "file was not written")
    return path, info


def classify(exc: Exception) -> str:
    msg = str(exc).lower()
    if "sign in to confirm" in msg or "not a bot" in msg or "confirm you" in msg:
        return "bot_check"
    if "private video" in msg or "has been removed" in msg or "no longer available" in msg:
        return "private"
    if (
        "login" in msg
        or "logged-in" in msg
        or "cookies" in msg
        or "empty media response" in msg
        or "rate-limit" in msg
        or "account" in msg
    ):
        return "login"
    if "unsupported url" in msg:
        return "unsupported"
    if "is live" in msg or "live event" in msg:
        return "live"
    if "requested format not available" in msg:
        return "format"
    if "timed out" in msg or "timeout" in msg:
        return "timeout"
    return "other"


# ---------------------------------------------------------------- display
def human_size(num: float | None) -> str:
    if not num:
        return "؟"
    num = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit in ("B", "KB") else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} GB"


def human_eta(seconds: float | None) -> str:
    if not seconds or seconds < 0:
        return "؟"
    seconds = int(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def safe_filename(title: str, fallback: str = "video") -> str:
    name = re.sub(r"[\r\n\t]+", " ", title or "").strip()
    name = re.sub(r'[\\/:*?"<>|]+', "-", name)
    name = name.strip(" .-")
    if not name:
        name = fallback
    return name[:90]
