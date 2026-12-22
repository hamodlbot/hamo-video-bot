"""Files over Telegram's 50 MB cap become a one-time link. Run: python3 tests/test_link_download.py"""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot as bot_mod  # noqa: E402
import config  # noqa: E402
import store as store_mod  # noqa: E402

UID = 991001


class FakeTG:
    def __init__(self):
        self.sent = []

    def send_message(self, chat_id, text, reply_to=None, reply_markup=None):
        self.sent.append((chat_id, text))
        return {"message_id": len(self.sent)}

    def call(self, method, params=None, timeout=60):
        self.sent.append((method, params))
        return True

    def edit_message(self, *a, **k):
        return True


def info_with(heights, tbr_per_height=1.0):
    """A fake yt-dlp info dict: one video format per height."""
    formats = [
        {"height": h, "vcodec": "avc1", "acodec": "none", "tbr": h * tbr_per_height}
        for h in heights
    ]
    formats.append({"height": None, "vcodec": "none", "acodec": "mp4a", "tbr": 128})
    return {"formats": formats, "duration": 600, "title": "Test video"}


def run():
    fails = []

    def check(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
        if not cond:
            fails.append(name)

    config.LINK_ENABLED = True
    config.LINK_MAX_ACTIVE = 1
    config.MAX_UPLOAD_MB = 50
    config.SAFE_TARGET_MB = 46
    config.LINK_MAX_HEIGHT = 2160
    data_dir = tempfile.mkdtemp()
    config.DATA_DIR = data_dir
    config.LINK_DIR = os.path.join(data_dir, "links")
    os.makedirs(config.LINK_DIR, exist_ok=True)
    config.PUBLIC_URL = "https://example.test"

    st = store_mod.Store(os.path.join(data_dir, "bot.db"))
    st.touch_user(UID, "t", "free")
    tg = FakeTG()
    bot = bot_mod.Bot(tg, st)

    # --- the decision: what fits in the chat stays in the chat -----------
    # tbr is kbit/s: at 0.05 a 10-minute 1080p clip is a few MB, so it fits.
    small = info_with([1080, 720, 480], tbr_per_height=0.05)
    check("short clip stays a chat upload", bot._plan_link(UID, UID, small, 1080) is None)

    # --- a long video takes the link path, at the best quality -----------
    big = info_with([2160, 1440, 1080, 720, 480])
    big["formats"][0]["tbr"] = 12000  # 4K is huge
    plan = bot._plan_link(UID, UID, big, 1080)
    check("long video takes the link path", isinstance(plan, dict), str(plan))
    check("link path asks for the best available up to the link cap",
          plan and plan["height"] == 1080, str(plan))
    config.LINK_MAX_HEIGHT = 2160
    plan4k = bot._plan_link(UID, UID, big, 4320)
    check("with a 4K cap the link path asks for 2160p", plan4k and plan4k["height"] == 2160, str(plan4k))

    # --- one big file at a time -----------------------------------------
    token = "busy-token"
    path = os.path.join(config.LINK_DIR, token, "a.mp4")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * 1024)
    st.create_link_file(token, UID, path, "a.mp4", 1024, 720, config.LINK_TTL_SEC)
    tg.sent.clear()
    out = bot._plan_link(UID, UID, big, 1080)
    check("a second big file is told to wait", out == "wait", str(out))
    check("and gets the wait message", any("ملف كبير" in t for _, t in tg.sent if isinstance(t, str)), str(tg.sent))
    st.delete_link_file(token)

    # --- not enough disk --------------------------------------------------
    real_usage = bot_mod.shutil.disk_usage
    bot_mod.shutil.disk_usage = lambda p: type("U", (), {"free": 10 * 1024 * 1024})()
    tg.sent.clear()
    out = bot._plan_link(UID, UID, big, 1080)
    bot_mod.shutil.disk_usage = real_usage
    check("a full disk is refused before downloading", out == "wait", str(out))
    check("and says why", any("مساحة" in t for _, t in tg.sent if isinstance(t, str)), str(tg.sent))

    # --- serving: one time, then gone ------------------------------------
    served = os.path.join(config.LINK_DIR, "serve-token", "v.mp4")
    os.makedirs(os.path.dirname(served), exist_ok=True)
    payload = b"0123456789" * 5000
    with open(served, "wb") as fh:
        fh.write(payload)
    st.create_link_file("serve-token", UID, served, "v.mp4", len(payload), 1080, config.LINK_TTL_SEC)
    bot_mod.WEB["store"] = st
    bot_mod.WEB["tg"] = tg
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), bot_mod.AppHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/d/serve-token")
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    check("link serves the file", resp.status == 200 and body == payload, f"{resp.status} {len(body)}")
    time.sleep(0.4)  # the handler cleans up just after the last byte
    check("file deleted after the download", not os.path.exists(served))
    check("row deleted after the download", st.get_link_file("serve-token") is None)

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/d/serve-token")
    resp2 = conn.getresponse()
    resp2.read()
    conn.close()
    check("second fetch is refused", resp2.status == 410, str(resp2.status))

    # --- expiry -----------------------------------------------------------
    old = os.path.join(config.LINK_DIR, "old-token", "v.mp4")
    os.makedirs(os.path.dirname(old), exist_ok=True)
    with open(old, "wb") as fh:
        fh.write(b"old")
    row = st.create_link_file("old-token", UID, old, "v.mp4", 3, 720, config.LINK_TTL_SEC)
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
    with st._connect() as c:  # noqa: SLF001
        c.execute("UPDATE link_files SET expires_ts = ? WHERE token = 'old-token'", (past,))
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/d/old-token")
    resp3 = conn.getresponse()
    resp3.read()
    conn.close()
    check("expired link is refused", resp3.status == 410, str(resp3.status))
    bot_mod.sweep_links(st)
    check("sweeper removes the expired file", not os.path.exists(old))
    check("sweeper removes the expired row", st.get_link_file("old-token") is None)

    # --- the chat path is untouched for files that fit -------------------
    config.LINK_ENABLED = False
    check("link path can be switched off", bot._plan_link(UID, UID, big, 1080) is None)

    httpd.shutdown()
    print()
    if fails:
        print(f"{len(fails)} FAILED: {fails}")
        return 1
    print("all link tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(run())
