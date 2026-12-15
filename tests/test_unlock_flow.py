"""Tests for the free tier and the rewarded-ad unlock. Run: python3 tests/test_unlock_flow.py"""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import entitlement  # noqa: E402
import store as store_mod  # noqa: E402
import webapp  # noqa: E402

TOKEN = "123456:TEST-TOKEN"
UID = 4242


def make_init_data(uid=UID, age=0, token=TOKEN, tamper=False):
    fields = {
        "auth_date": str(int(time.time()) - age),
        "query_id": "AAF",
        "user": json.dumps({"id": uid, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if tamper:
        digest = "0" * len(digest)
    return urllib.parse.urlencode({**fields, "hash": digest})


def fresh_store():
    path = os.path.join(tempfile.mkdtemp(), "bot.db")
    st = store_mod.Store(path)
    st.touch_user(UID, "tester", "free")
    return st


def rewind_start(st, token, seconds):
    with st._connect() as conn:  # noqa: SLF001 - test helper
        conn.execute(
            "UPDATE unlock_sessions SET started_ts = ? WHERE token = ?",
            (
                (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(
                    timespec="seconds"
                ),
                token,
            ),
        )


def run():
    failures = []
    config.AD_GATE_MODE = "free_first_3"  # the mode these first checks describe

    def check(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    # --- entitlement -----------------------------------------------------
    check("free limit is 3", entitlement.status(None, 0)["limit"] == 3)
    check("720p cap", entitlement.status(None, 0)["max_height"] == 720)
    check("third download allowed", entitlement.check(None, 2)[0] is True)
    check("fourth download blocked", entitlement.check(None, 3)[0] is False)
    unlocked = {"plan": "free", "access_until": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()}
    check("unlocked limit is 6", entitlement.status(unlocked, 3)["limit"] == 6)
    check("unlocked allows the 4th", entitlement.check(unlocked, 3)[0] is True)
    check("unlocked still blocks the 7th", entitlement.check(unlocked, 6)[0] is False)
    expired = {"plan": "free", "access_until": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}
    check("expired window is free again", entitlement.status(expired, 3)["limit"] == 3)

    # --- initData --------------------------------------------------------
    fields = webapp.validate_init_data(make_init_data(), TOKEN)
    check("initData accepted", fields["user_obj"]["id"] == UID)
    for name, kw in (("bad signature", {"tamper": True}), ("stale auth_date", {"age": 900})):
        try:
            webapp.validate_init_data(make_init_data(**kw), TOKEN)
            check(f"initData rejects {name}", False)
        except webapp.InitDataError:
            check(f"initData rejects {name}", True)

    # --- happy path ------------------------------------------------------
    st = fresh_store()
    token = "session-happy"
    st.create_session(UID, token, config.UNLOCK_SESSION_TTL_SEC)
    webapp.begin(st, make_init_data(), token, TOKEN)
    try:
        webapp.complete(st, make_init_data(), token, TOKEN)
        check("15s guard blocks instant completion", False)
    except webapp.InitDataError as exc:
        check("15s guard blocks instant completion", "too fast" in str(exc), str(exc))
    rewind_start(st, token, config.UNLOCK_MIN_COMPLETE_SEC + 5)
    result = webapp.complete(st, make_init_data(), token, TOKEN)
    check("completion grants a window", bool(result.get("access_until")))
    check("unlock logged", st.unlock_count_today(UID) == 1)
    check("user row carries the window", bool(st.access_until(UID)))
    try:
        webapp.complete(st, make_init_data(), token, TOKEN)
        check("token is single use", False)
    except webapp.InitDataError:
        check("token is single use", True)

    # --- one unlock per window ------------------------------------------
    token2 = "session-second"
    st.create_session(UID, token2, config.UNLOCK_SESSION_TTL_SEC)
    webapp.begin(st, make_init_data(), token2, TOKEN)
    rewind_start(st, token2, 30)
    try:
        webapp.complete(st, make_init_data(), token2, TOKEN)
        check("second unlock inside 24h refused", False)
    except webapp.InitDataError as exc:
        check("second unlock inside 24h refused", "already unlocked" in str(exc), str(exc))

    # --- wrong user / expired / unstarted --------------------------------
    st2 = fresh_store()
    st2.create_session(UID, "session-other", config.UNLOCK_SESSION_TTL_SEC)
    try:
        webapp.begin(st2, make_init_data(uid=999), "session-other", TOKEN)
        check("other user's session refused", False)
    except webapp.InitDataError:
        check("other user's session refused", True)

    st3 = fresh_store()
    st3.create_session(UID, "session-expired", 1)
    with st3._connect() as conn:  # noqa: SLF001
        conn.execute(
            "UPDATE unlock_sessions SET expires_ts = ? WHERE token = ?",
            ((datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec="seconds"), "session-expired"),
        )
    try:
        webapp.begin(st3, make_init_data(), "session-expired", TOKEN)
        check("expired session refused", False)
    except webapp.InitDataError:
        check("expired session refused", True)

    st4 = fresh_store()
    st4.create_session(UID, "session-unstarted", config.UNLOCK_SESSION_TTL_SEC)
    try:
        webapp.complete(st4, make_init_data(), "session-unstarted", TOKEN)
        check("completion without start refused", False)
    except webapp.InitDataError:
        check("completion without start refused", True)

    # --- gate modes ------------------------------------------------------
    config.AD_GATE_MODE = "every_3_from_start"
    st5 = fresh_store()
    st5.touch_user(UID, "tester", "free")
    check("mode: no credits means an ad", entitlement.check(st5.get_user(UID), 0)[0] is False)
    tok = "s-gate"
    st5.create_session(UID, tok, config.UNLOCK_SESSION_TTL_SEC)
    webapp.begin(st5, make_init_data(), tok, TOKEN)
    rewind_start(st5, tok, config.UNLOCK_MIN_COMPLETE_SEC + 2)
    out = webapp.complete(st5, make_init_data(), tok, TOKEN)
    check("mode: ad grants 3 credits", out.get("credits") == 3, str(out))
    check("mode: credit allows a download", entitlement.check(st5.get_user(UID), 0)[0] is True)
    for _ in range(3):
        st5.consume_ad_credit(UID)
    check("mode: credits run out", entitlement.check(st5.get_user(UID), 0)[0] is False)
    check("mode: cooldown blocks an instant second ad", st5.last_unlock(UID) is not None)
    tok2 = "s-gate-2"
    st5.create_session(UID, tok2, config.UNLOCK_SESSION_TTL_SEC)
    webapp.begin(st5, make_init_data(), tok2, TOKEN)
    rewind_start(st5, tok2, 30)
    try:
        webapp.complete(st5, make_init_data(), tok2, TOKEN)
        check("mode: cooldown enforced", False)
    except webapp.InitDataError as exc:
        check("mode: cooldown enforced", "cooling" in str(exc), str(exc))

    # Gate off is not "unlimited for everyone" any more: the plan allowance is
    # the whole story, and the subscription is what lifts it.
    config.AD_GATE_MODE = "off"
    off = entitlement.gate_status(st5.get_user(UID), 99)
    check("mode off: free tier still caps", entitlement.check(st5.get_user(UID), 99)[0] is False)
    check("mode off: no ad is offered", off["needs_ad"] is False and off["can_unlock"] is False)
    check("mode off: cap reason is cap", entitlement.check(st5.get_user(UID), 99)[1] == "cap")
    config.AD_GATE_MODE = "free_first_3"

    print()
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        return 1
    print("all unlock tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(run())
