"""The "file is bigger than Telegram allows" branch, with yt-dlp stubbed out.

Real 60 MB downloads would make this test slow and depend on a particular
video, so the downloader is replaced with one that just writes a file of a
given size. Everything else - the size planning, the step-down, the choice
buttons, the callback handling, the upload - is the real bot code.

    python tests/test_too_big_stub.py
"""

import os
import shutil
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import mock_telegram_e2e as mock  # noqa: E402

DATA_DIR = "/tmp/e2e/stub"
os.environ.update({
    "BOT_TOKEN": "123456:STUB",
    "ALLOWED_USER_IDS": "42",
    "DATA_DIR": DATA_DIR,
    "PORT": str(mock.free_port()),
    "PAIRING_MODE": "0",
    "LOG_LEVEL": "INFO",
})

MB = 1024 * 1024
INFO = {
    "title": "Test video",
    "duration": 120,
    "width": 1280,
    "height": 720,
    "id": "stub123",
    "formats": [
        {"format_id": "137", "ext": "mp4", "vcodec": "avc1", "acodec": "none",
         "height": 720, "tbr": 4000, "filesize": 60 * MB},
        {"format_id": "134", "ext": "mp4", "vcodec": "avc1", "acodec": "none",
         "height": 360, "tbr": 1500, "filesize": 20 * MB},
        {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a",
         "tbr": 128, "filesize": 2 * MB},
    ],
}


def main():
    import config  # noqa: F401  (imported so the env above is read)
    import downloader
    import bot as botmod
    from store import Store
    from telegram_api import Telegram

    attempts = []

    def fake_probe(url, cookies_file=None):
        return dict(INFO)

    def fake_download(url, height, cookies_file, workdir, mode="video",
                      on_progress=None, on_stage=None, cancel=None):
        os.makedirs(workdir, exist_ok=True)
        attempts.append((height, mode))
        if mode == "audio":
            size, path = 2 * MB, os.path.join(workdir, "audio.m4a")
        else:
            size, path = 60 * MB, os.path.join(workdir, f"v{height}.mp4")
        with open(path, "wb") as handle:
            handle.truncate(size)
        if on_progress:
            on_progress({"status": "downloading", "downloaded_bytes": size // 2,
                         "total_bytes": size, "speed": 2 * MB, "eta": 10})
        return path, dict(INFO)

    downloader.probe = fake_probe
    downloader.download = fake_download

    shutil.rmtree(DATA_DIR, ignore_errors=True)  # fresh update offsets each run
    state = mock.State()
    httpd, port = mock.start_mock(state)
    tg = Telegram("123456:STUB", f"http://127.0.0.1:{port}")
    store = Store(os.path.join(DATA_DIR, "bot.db"))
    bot = botmod.Bot(tg, store)
    bot.username = "stub_bot"
    threading.Thread(target=bot.poll_forever, daemon=True).start()
    time.sleep(1)

    try:
        state.push(mock.message(42, 42, "https://example.com/video"))
        state.wait_for(lambda s: any("تيليجرام" in t for _, t in s.texts), 60, "too-big offer")
        assert attempts, "downloader was never called"
        print(f"PASS  tried {len(attempts)} qualities, all too big, then offered a choice")
        print("      tried:", ", ".join(f"{h}p/{m}" for h, m in attempts))

        with state.lock:
            message_id = state.next_message_id - 1

        state.push({"callback_query": {
            "id": "cb-audio", "from": {"id": 42, "is_bot": False}, "data": "audio",
            "message": {"message_id": message_id, "chat": {"id": 42}},
        }})
        audio = state.wait_for(
            lambda s: next((u for u in s.uploads if u["method"] == "sendAudio"), None),
            60, "sendAudio",
        )
        print(f"PASS  audio choice uploaded {audio['size'] // MB} MB")
        assert ("audio", "audio") in [(m, m) for h, m in attempts], attempts
    finally:
        httpd.shutdown()
    print("\nTOO-BIG BRANCH PASSED")


if __name__ == "__main__":
    main()
