"""HTTP-level smoke test of the unlock endpoints (no Telegram network calls)."""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot as bot_mod  # noqa: E402
import config  # noqa: E402
import store as store_mod  # noqa: E402

TOKEN = "999:TEST"
UID = 777


class FakeTelegram:
    def __init__(self):
        self.sent = []

    def send_message(self, chat_id, text, reply_to=None, reply_markup=None):
        self.sent.append((chat_id, text))
        return 1


def init_data(age=0, uid=UID):
    fields = {
        "auth_date": str(int(time.time()) - age),
        "query_id": "Q",
        "user": json.dumps({"id": uid, "first_name": "T"}, separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode({**fields, "hash": digest})


def call(base, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def main():
    config.BOT_TOKEN = TOKEN
    config.ADSGRAM_BLOCK_ID = "block-123"
    config.AD_GATE_MODE = "every_3_from_start"
    path = os.path.join(tempfile.mkdtemp(), "bot.db")
    st = store_mod.Store(path)
    st.touch_user(UID, "t", "free")
    fake = FakeTelegram()
    bot_mod.WEB["store"] = st
    bot_mod.WEB["tg"] = fake

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), bot_mod.AppHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    failures = []

    def check(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    status, body = call(base, "/health")
    check("health 200 ok", status == 200 and body.strip() == "ok", f"{status} {body[:40]}")

    status, body = call(base, "/unlock?s=x")
    check("unlock page served", status == 200 and "Adsgram" in body and "block-123" in body, str(status))

    status, _ = call(base, "/nope")
    check("unknown path 404", status == 404, str(status))

    token = "tok-smoke"
    st.create_session(UID, token, config.UNLOCK_SESSION_TTL_SEC)
    status, body = call(base, "/api/unlock/start", {"init_data": init_data(), "session": token})
    check("start accepted", status == 200 and json.loads(body)["ok"] is True, f"{status} {body[:80]}")

    status, body = call(base, "/api/unlock/complete", {"init_data": init_data(), "session": token})
    check("instant completion refused", status == 403 and "too fast" in body, f"{status} {body[:80]}")

    with st._connect() as conn:  # noqa: SLF001
        conn.execute(
            "UPDATE unlock_sessions SET started_ts = ? WHERE token = ?",
            ((datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat(timespec="seconds"), token),
        )
    status, body = call(base, "/api/unlock/complete", {"init_data": init_data(), "session": token})
    check("completion accepted", status == 200 and json.loads(body)["ok"] is True, f"{status} {body[:80]}")
    check("bot told the user", any("تم" in text for _, text in fake.sent), str(fake.sent))
    # The user starts with AD_CREDITS_PER_AD free credits, so one completed ad
    # leaves exactly that many more in the purse.
    check("credits granted", st.ad_credits(UID) == 2 * config.AD_CREDITS_PER_AD, str(st.ad_credits(UID)))

    status, body = call(base, "/api/unlock/complete", {"init_data": init_data(), "session": token})
    check("replay refused", status == 403, f"{status} {body[:80]}")

    # No ad could be served (declined placement, no fill, stuck SDK): the page
    # posts fallback=true and the user still gets the credits, never a dead end.
    st.set_kv("cooldown_bypass_for_test", "1")
    before = st.ad_credits(UID)
    st.create_session(UID, "tok-fb", config.UNLOCK_SESSION_TTL_SEC)
    call(base, "/api/unlock/start", {"init_data": init_data(), "session": "tok-fb"})
    with st._connect() as conn:  # noqa: SLF001
        conn.execute(
            "UPDATE unlock_sessions SET started_ts = ? WHERE token = ?",
            ((datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat(timespec="seconds"), "tok-fb"),
        )
    config.AD_CREDITS_COOLDOWN_SEC = 0
    status, body = call(
        base, "/api/unlock/complete", {"init_data": init_data(), "session": "tok-fb", "fallback": True}
    )
    check("no-ad fallback still grants", status == 200 and json.loads(body).get("fallback") is True, f"{status} {body[:80]}")
    check("fallback credits landed", st.ad_credits(UID) == before + config.AD_CREDITS_PER_AD, str(st.ad_credits(UID)))
    last = st.last_unlock(UID)
    check("fallback is marked in the data", (last or {}).get("source") == "fallback", str(last))

    st.create_session(UID, "tok-bad", config.UNLOCK_SESSION_TTL_SEC)
    status, body = call(base, "/api/unlock/start", {"init_data": init_data(age=999), "session": "tok-bad"})
    check("stale initData refused", status == 403, f"{status} {body[:80]}")

    status, body = call(base, "/api/unlock/start", {"init_data": init_data(uid=1), "session": "tok-bad"})
    check("wrong user refused", status == 403, f"{status} {body[:80]}")

    httpd.shutdown()
    print()
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        return 1
    print("all endpoint tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
