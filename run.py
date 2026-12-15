#!/usr/bin/env python3
"""Starter for the laptop.

On Windows you never run this directly: double-click start.bat, which finds
Python, installs the two things the bot needs, and then runs this file.

This file does the rest, all of it automatic:
  * asks for the bot token once and remembers it in config.env
  * checks the token with Telegram before going further
  * downloads ffmpeg the first time (Windows does not ship one)
  * prints a one-time pairing code and starts the bot in this window

The pairing code is what makes the bot private: until a message carrying it
arrives, the bot answers nobody at all. That first message becomes the owner.
"""

import os
import secrets
import shutil
import sqlite3
import sys
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
BIN_DIR = os.path.join(HERE, "bin")
CONFIG_PATH = os.path.join(HERE, "config.env")

FFMPEG_URLS = (
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/latest/download/ffmpeg-master-latest-win64-gpl.zip",
)
PORT = "8099"
# No 0/O/1/I: the code gets typed off a screen by a human.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def say(text: str = ""):
    print(text, flush=True)


def banner():
    say("")
    say("  ==========================================")
    say("    HAMO VIDEO BOT")
    say("  ==========================================")
    say("")


# ------------------------------------------------------------------ config
def load_config() -> dict:
    config = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                config[key.strip()] = value.strip()
    return config


def save_config(config: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as handle:
        handle.write("# Settings for your bot. Keep this file to yourself:\n")
        handle.write("# anyone who has the token can control the bot.\n")
        for key, value in config.items():
            handle.write(f"{key}={value}\n")


def looks_like_token(token: str) -> bool:
    if ":" not in token:
        return False
    head, _, tail = token.partition(":")
    return head.isdigit() and len(tail) >= 30


def ask_token(config: dict) -> str:
    token = config.get("BOT_TOKEN", "")
    if looks_like_token(token):
        return token

    say("  Open Telegram, talk to BotFather, and create your bot if you have")
    say("  not already. Then copy the token it gives you and paste it here.")
    say("")
    say("  Paste your bot token and press Enter")
    say("  (it looks like 1234567890:AAE...xyz - one line, nothing else)")
    say("")
    for _ in range(5):
        token = input("  > ").strip().strip('"').strip("'")
        if looks_like_token(token):
            config["BOT_TOKEN"] = token
            save_config(config)
            say("  Saved to config.env")
            return token
        say("  That does not look like a bot token. Try again (Ctrl+C to quit).")
    raise SystemExit("No usable token.")


def check_token(token: str) -> str:
    """Returns the bot username, or raises with a readable message."""
    sys.path.insert(0, HERE)
    from telegram_api import Telegram, TelegramError

    base = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org")
    try:
        me = Telegram(token, base).get_me()
    except TelegramError as exc:
        raise SystemExit(
            f"\n  Telegram refused this token: {exc.description}\n"
            "  Copy it again from BotFather (/mybots -> your bot -> API Token)."
        ) from None
    return me.get("username") or ""


# ------------------------------------------------------------------ pairing
def paired_owner() -> str | None:
    db_path = os.path.join(DATA_DIR, "bot.db")
    if not os.path.exists(db_path):
        return None
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT value FROM kv WHERE key = 'owner_id'").fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None


def ensure_code(config: dict) -> str:
    code = config.get("PAIRING_CODE", "")
    if len(code) >= 6 and code.isalnum():
        return code.upper()
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
    config["PAIRING_CODE"] = code
    save_config(config)
    return code


# ------------------------------------------------------------------ ffmpeg
def have_ffmpeg() -> bool:
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    return os.path.exists(os.path.join(BIN_DIR, exe)) or shutil.which("ffmpeg") is not None


def download(url: str, dest: str):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response, open(dest, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last = 0.0
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total and time.time() - last > 1:
                last = time.time()
                pct = done * 100 // total
                say(f"\r  {pct}%  ({done // 1048576} / {total // 1048576} MB)")
    say("")


def ensure_ffmpeg():
    if have_ffmpeg():
        return
    say("  Downloading ffmpeg (about 120 MB, only the first time)...")
    os.makedirs(BIN_DIR, exist_ok=True)
    zip_path = os.path.join(HERE, "ffmpeg.zip")
    errors = []
    for url in FFMPEG_URLS:
        try:
            download(url, zip_path)
            break
        except Exception as exc:  # try the next mirror
            errors.append(f"{url}: {exc}")
    else:
        raise SystemExit(
            "  Could not download ffmpeg. Check the internet connection and run start.bat again.\n"
            + "\n".join(errors)
        )

    say("  Unpacking ffmpeg...")
    wanted = {"ffmpeg.exe", "ffprobe.exe"} if os.name == "nt" else {"ffmpeg", "ffprobe"}
    found = set()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            name = os.path.basename(member)
            if name in wanted:
                with archive.open(member) as src, open(os.path.join(BIN_DIR, name), "wb") as dst:
                    shutil.copyfileobj(src, dst)
                found.add(name)
    os.remove(zip_path)
    if not found:
        raise SystemExit("  The ffmpeg download did not contain ffmpeg. Try running start.bat again.")
    say("  ffmpeg is ready.")


# ------------------------------------------------------------------ main
def main() -> int:
    banner()
    os.makedirs(DATA_DIR, exist_ok=True)
    config = load_config()

    username = ""
    for attempt in range(3):
        token = ask_token(config)
        say("")
        say("  Checking the token with Telegram...")
        try:
            username = check_token(token)
        except SystemExit:
            config.pop("BOT_TOKEN", None)
            save_config(config)
            if attempt == 2:
                raise
            say("")
            say("  Let's try that again.")
            continue
        break
    say(f"  OK - your bot is @{username}")

    ensure_ffmpeg()

    if os.path.isdir(BIN_DIR):
        os.environ["PATH"] = BIN_DIR + os.pathsep + os.environ.get("PATH", "")

    owner = paired_owner()
    code = ""
    if owner:
        say("")
        say(f"  This bot is already paired to Telegram id {owner}.")
    else:
        code = ensure_code(config)

    os.environ.update(
        {
            "BOT_TOKEN": token,
            "DATA_DIR": DATA_DIR,
            "PAIRING_MODE": "1",
            "PAIRING_CODE": code,
            "HEALTH_HOST": "127.0.0.1",
            "PORT": PORT,
            "FFMPEG_DIR": BIN_DIR,
            "LOG_LEVEL": "INFO",
        }
    )

    say("")
    if not owner:
        say("  ==========================================")
        say(f"    PAIRING CODE:   {code}")
        say("  ==========================================")
        say("")
        say(f"  In Telegram, open @{username} and send this one message:")
        say("")
        say(f"      {code}")
        say("")
        say("  That message makes you the owner. Until it arrives the bot")
        say("  answers nobody, and no other message gets any reply at all.")
    else:
        say("  ------------------------------------------")
        say(f"  Bot is starting: @{username}")
        say("")
        say("  Open Telegram and send your bot a video link.")
    say("")
    say("  Keep this window open. Closing it stops the bot.")
    say("  ------------------------------------------")
    say("")

    sys.path.insert(0, HERE)
    import bot  # imported late so the settings above are already in place

    try:
        return bot.main()
    except KeyboardInterrupt:
        say("")
        say("  Stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
