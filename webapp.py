"""The unlock mini app: one small HTTPS page plus two JSON endpoints.

Flow (and the rules that make it safe):
  1. The bot hits the daily cap and creates a single-use session token bound
     to the user's Telegram id, then shows a web_app button pointing here.
  2. The page posts Telegram's initData and the token to /api/unlock/start.
     We validate initData with the bot token (HMAC-SHA256, per Telegram's
     spec) and reject anything with an auth_date older than 10 minutes.
  3. The page plays one AdsGram rewarded ad. On completion it posts the token
     to /api/unlock/complete. We re-validate initData, check the token is the
     same user's, that at least UNLOCK_MIN_COMPLETE_SEC passed since start,
     that it was not already used, and that the user has no live window.
  4. Only then: token -> used, users.access_until = now + UNLOCK_HOURS, one
     row in `unlocks` for reconciliation against AdsGram's impressions.

Nothing is shareable: the window is a column on the user's own row and the
token is single-use and bound to the id that started it.
"""

import hashlib
import hmac
import json
import logging
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import config

log = logging.getLogger("tgbot.webapp")


# ---------------------------------------------------------------- initData
class InitDataError(Exception):
    pass


def parse_init_data(init_data: str) -> dict:
    pairs = urllib.parse.parse_qsl(init_data, keep_blank_values=True, strict_parsing=False)
    return dict(pairs)


def validate_init_data(init_data: str, bot_token: str, max_age_sec: int | None = None) -> dict:
    """Return the parsed fields when the signature and age check out."""
    if not init_data:
        raise InitDataError("empty init data")
    fields = parse_init_data(init_data)
    received_hash = fields.pop("hash", None)
    if not received_hash:
        raise InitDataError("no hash")
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        raise InitDataError("bad signature")

    try:
        auth_date = int(fields.get("auth_date", "0"))
    except ValueError:
        raise InitDataError("bad auth_date") from None
    age = time.time() - auth_date
    limit = config.INITDATA_MAX_AGE_SEC if max_age_sec is None else max_age_sec
    if age > limit:
        raise InitDataError(f"auth_date too old ({int(age)}s)")
    if age < -120:
        raise InitDataError("auth_date in the future")

    user_json = fields.get("user")
    if not user_json:
        raise InitDataError("no user")
    try:
        user = json.loads(user_json)
    except ValueError:
        raise InitDataError("bad user json") from None
    if not isinstance(user, dict) or not user.get("id"):
        raise InitDataError("no user id")
    fields["user_obj"] = user
    return fields


# ---------------------------------------------------------------- the flow
def begin(store, init_data: str, session: str, bot_token: str) -> dict:
    """Validate everything and mark the session started."""
    if config.AD_GATE_MODE == "off":
        raise InitDataError("ads are switched off")
    fields = validate_init_data(init_data, bot_token)
    uid = int(fields["user_obj"]["id"])
    row = store.get_session(session)
    if not row:
        raise InitDataError("unknown session")
    if int(row["telegram_id"]) != uid:
        raise InitDataError("session belongs to another user")
    if row["status"] != "created":
        raise InitDataError("session already used")
    if row["expires_ts"] <= datetime.now(timezone.utc).isoformat(timespec="seconds"):
        raise InitDataError("session expired")
    if not store.start_session(session):
        raise InitDataError("session already used")
    return {"ok": True, "session": session}


def complete(store, init_data: str, session: str, bot_token: str) -> dict:
    """Second check, then grant the window."""
    fields = validate_init_data(init_data, bot_token)
    uid = int(fields["user_obj"]["id"])
    row = store.get_session(session)
    if not row:
        raise InitDataError("unknown session")
    if int(row["telegram_id"]) != uid:
        raise InitDataError("session belongs to another user")
    if row["status"] == "used":
        raise InitDataError("already completed")
    if row["status"] != "started":
        raise InitDataError("session was not started")
    if not row.get("started_ts"):
        raise InitDataError("no start time")
    started = datetime.fromisoformat(row["started_ts"])
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    if elapsed < config.UNLOCK_MIN_COMPLETE_SEC:
        raise InitDataError("too fast")

    mode = config.AD_GATE_MODE
    if mode == "off":
        raise InitDataError("ads are switched off")

    if mode == "every_3_from_start":
        last = store.last_unlock(uid)
        if last and last.get("ts"):
            try:
                last_dt = datetime.fromisoformat(last["ts"])
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                last_dt = None
            if last_dt and (
                datetime.now(timezone.utc) - last_dt
            ).total_seconds() < config.AD_CREDITS_COOLDOWN_SEC:
                raise InitDataError("cooling down")
        if not store.use_session(session):
            raise InitDataError("already completed")
        credits = store.add_ad_credits(uid, config.AD_CREDITS_PER_AD)
        store.log_unlock(uid, session, config.ADSGRAM_BLOCK_ID or None, "")
        log.info("ad completed for %s: %s credits (session %s)", uid, credits, session[:8])
        return {"ok": True, "credits": credits, "uid": uid}

    current = store.access_until(uid)
    if current:
        try:
            until_dt = datetime.fromisoformat(current)
            if until_dt.tzinfo is None:
                until_dt = until_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            until_dt = None
        if until_dt and until_dt > datetime.now(timezone.utc):
            raise InitDataError("already unlocked")

    if not store.use_session(session):
        raise InitDataError("already completed")
    until = (datetime.now(timezone.utc) + timedelta(hours=config.UNLOCK_HOURS)).isoformat(
        timespec="seconds"
    )
    store.set_access_until(uid, until)
    store.log_unlock(uid, session, config.ADSGRAM_BLOCK_ID or None, until)
    log.info("unlock completed for %s until %s (session %s)", uid, until, session[:8])
    return {"ok": True, "access_until": until, "uid": uid}


# ---------------------------------------------------------------- the page
PAGE = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>فتح 3 تحميلات إضافية</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<script src="https://sdk.adsgram.ai/js/sdk-adsgram.js"></script>
<style>
  :root { color-scheme: light dark; }
  body { margin:0; padding:24px 18px 32px; font-family: system-ui, -apple-system, "Segoe UI", Tahoma, sans-serif;
         background: var(--tg-theme-bg-color, #ffffff); color: var(--tg-theme-text-color, #101010); }
  h1 { font-size: 20px; margin: 8px 0 12px; }
  p { line-height: 1.6; font-size: 15px; color: var(--tg-theme-hint-color, #555); margin: 0 0 14px; }
  .card { border: 1px solid rgba(127,127,127,.25); border-radius: 16px; padding: 18px; margin-bottom: 16px; }
  button { width: 100%; padding: 15px; font-size: 16px; font-weight: 600; border: 0; border-radius: 12px;
           background: var(--tg-theme-button-color, #2ea6ff); color: var(--tg-theme-button-text-color, #fff); }
  button:disabled { opacity: .55; }
  .ok { font-weight: 700; font-size: 17px; }
  .muted { font-size: 13px; color: var(--tg-theme-hint-color, #777); }
  .hidden { display: none; }
</style>
</head>
<body>
  <h1>3 تحميلات زيادة لمدة 24 ساعة</h1>
  <div class="card">
    <p>اتفرّج على إعلان واحد بس، وهيفتحلك 3 تحميلات إضافية لمدة 24 ساعة.</p>
    <p class="muted">التحميلات المجانية اليومية بتاعتك شغالة عادي، الإعلان ده اختياري.</p>
  </div>
  <button id="watch">اتفرّج على الإعلان</button>
  <p id="msg" class="muted" style="margin-top:14px"></p>
  <div id="done" class="card hidden">
    <div class="ok">تم ✅</div>
    <p id="doneText">3 تحميلات إضافية اتفعّلت لمدة 24 ساعة.</p>
  </div>
<script>
(function () {
  const tg = window.Telegram && window.Telegram.WebApp;
  if (tg) { tg.ready(); tg.expand(); }
  const session = new URLSearchParams(location.search).get("s") || "";
  const blockId = "%BLOCK_ID%";
  const watch = document.getElementById("watch");
  const msg = document.getElementById("msg");
  const done = document.getElementById("done");
  const doneText = document.getElementById("doneText");
  let started = false;

  function say(text) { msg.textContent = text; }
  function fail(text) { say(text); watch.disabled = false; }

  async function post(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    let data = {};
    try { data = await res.json(); } catch (e) {}
    if (!res.ok || !data.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  }

  if (!tg || !tg.initData) { fail("افتح الصفحة من جوه تيليجرام."); return; }
  if (!session) { fail("اللينك ناقص. ارجع للبوت واطلب الفتح من جديد."); return; }
  if (!blockId) { fail("مساحة الإعلان لسه مش متظبطة. كلّم صاحب البوت."); return; }

  watch.addEventListener("click", async function () {
    if (started) return;
    started = true;
    watch.disabled = true;
    say("بنجهّز الإعلان…");
    try {
      await post("/api/unlock/start", { init_data: tg.initData, session: session });
    } catch (e) {
      started = false;
      return fail("مش قادر أبدأ الجلسة: " + e.message);
    }
    let result = null;
    try {
      const controller = window.Adsgram.init({ blockId: blockId });
      result = await controller.show();
    } catch (e) {
      started = false;
      return fail("الإعلان مقفل أو مش متاح دلوقتي. جرّب تاني بعد شوية.");
    }
    if (!result || result.done !== true) {
      started = false;
      return fail("الإعلان ما اتفرجش لآخره، فمفيش فتح.");
    }
    say("بنتأكد من الإعلان…");
    try {
      const data = await post("/api/unlock/complete", { init_data: tg.initData, session: session });
      done.classList.remove("hidden");
      watch.classList.add("hidden");
      say("");
      doneText.textContent = "3 تحميلات إضافية اتفعّلت لحد " + new Date(data.access_until).toLocaleString("ar-EG");
      setTimeout(function () { if (tg) tg.close(); }, 2500);
    } catch (e) {
      started = false;
      watch.disabled = false;
      return fail("مش قادر أفعّل الفتح: " + e.message);
    }
  });
})();
</script>
</body>
</html>
"""


OFF_PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>body{margin:0;padding:28px 20px;font-family:system-ui,Tahoma,sans-serif;background:var(--tg-theme-bg-color,#fff);color:var(--tg-theme-text-color,#111)}
h1{font-size:19px;margin:0 0 10px}p{line-height:1.7;color:var(--tg-theme-hint-color,#555)}</style>
</head><body>
<h1>الإعلانات مقفولة دلوقتي</h1>
<p>مفيش إعلانات في البوت خالص.</p>
<p>الحصة المجانية 3 تحميلات في اليوم بجودة 720p، والاشتراك بيفتح تحميلات غير محدودة.</p>
<p>ارجع للشات وابعت /subscribe أو ابعت اللينك على طول.</p>
<script>if(window.Telegram&&Telegram.WebApp){Telegram.WebApp.ready();Telegram.WebApp.expand();}</script>
</body></html>"""


def page_html(block_id: str, enabled: bool = True) -> str:
    if not enabled:
        return OFF_PAGE
    return PAGE.replace("%BLOCK_ID%", block_id or "")
