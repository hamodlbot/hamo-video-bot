"""Tests for the Telegram Stars subscription. Run: python3 tests/test_subscription.py

No network: a fake Telegram records every call, so the checks are about what
the bot would send and what it stores.
"""

import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot as bot_mod  # noqa: E402
import config  # noqa: E402
import entitlement  # noqa: E402
import store as store_mod  # noqa: E402

UID = 777001
OTHER = 777002
LINK = "https://t.me/$test-invoice-link"


class FakeTG:
    def __init__(self):
        self.calls = []

    def call(self, method, params=None, timeout=60):
        self.calls.append((method, params or {}))
        if method == "createInvoiceLink":
            return LINK
        return True

    def send_message(self, chat_id, text, reply_to=None, reply_markup=None):
        self.calls.append(
            ("sendMessage", {"chat_id": chat_id, "text": text, "reply_markup": reply_markup})
        )
        return {"message_id": len(self.calls)}

    def edit_message(self, chat_id, message_id, text, reply_markup=None):
        self.calls.append(("editMessageText", {"text": text}))
        return True

    def answer_callback(self, callback_id, text=None, show_alert=False):
        return True

    def get_updates(self, **kwargs):
        return []

    def get_me(self):
        return {"id": 1, "username": "testbot"}

    def upload(self, *args, **kwargs):
        return {}


def fresh(uid=UID):
    path = os.path.join(tempfile.mkdtemp(), "bot.db")
    st = store_mod.Store(path)
    st.touch_user(uid, "tester", "free")
    return st


def find(calls, method):
    return [params for name, params in calls if name == method]


def iso(dt):
    return dt.isoformat(timespec="seconds")


def payment(uid, stars, charge="charge-1", first=True, recurring=True, days=30):
    now = datetime.now(timezone.utc)
    body = {
        "currency": "XTR",
        "total_amount": stars,
        "invoice_payload": f"sub:{stars}:{int(now.timestamp())}",
        "telegram_payment_charge_id": charge,
        "provider_payment_charge_id": "prov-" + charge,
        "is_recurring": recurring,
        "is_first_recurring": first,
    }
    if recurring:
        body["subscription_expiration_date"] = int(
            (now + timedelta(days=days)).timestamp()
        )
    return body


def run():
    failures = []

    def check(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    config.AD_GATE_MODE = "off"
    config.SUB_PRICE_STARS = 250
    config.ADMIN_IDS = {UID}

    # --- the invoice the user is offered ---------------------------------
    st = fresh()
    tg = FakeTG()
    bot = bot_mod.Bot(tg, st)
    bot.on_subscribe(UID, UID)
    invoices = find(tg.calls, "createInvoiceLink")
    check("invoice created", len(invoices) == 1, str(tg.calls))
    inv = invoices[0] if invoices else {}
    check("invoice is in Stars", inv.get("currency") == "XTR", str(inv))
    check("invoice is a subscription", inv.get("subscription_period") == 2592000, str(inv))
    check("invoice price is the config value",
          inv.get("prices") == [{"label": "30 يوم", "amount": 250}], str(inv.get("prices")))
    check("invoice payload is ours", str(inv.get("payload", "")).startswith("sub:"))
    check("provider token empty for Stars", inv.get("provider_token") == "", str(inv.get("provider_token")))
    sent = find(tg.calls, "sendMessage")
    check("offer sent with the pay button", bool(sent) and sent[0]["reply_markup"]["inline_keyboard"][0][0]["url"] == LINK, str(sent[:1]))

    # --- pre-checkout ----------------------------------------------------
    tg.calls.clear()
    bot.on_pre_checkout(
        {"id": "q1", "invoice_payload": "sub:250:1", "currency": "XTR", "total_amount": 250}
    )
    answers = find(tg.calls, "answerPreCheckoutQuery")
    check("pre-checkout approved", answers and answers[0]["ok"] is True, str(answers))

    tg.calls.clear()
    bot.on_pre_checkout(
        {"id": "q2", "invoice_payload": "sub:250:1", "currency": "XTR", "total_amount": 9}
    )
    answers = find(tg.calls, "answerPreCheckoutQuery")
    check("wrong amount refused", answers and answers[0]["ok"] is False, str(answers))
    check("refusal explains itself", bool(answers and answers[0].get("error_message")))

    tg.calls.clear()
    bot.on_pre_checkout(
        {"id": "q3", "invoice_payload": "tip:1", "currency": "XTR", "total_amount": 250}
    )
    answers = find(tg.calls, "answerPreCheckoutQuery")
    check("foreign payload refused", answers and answers[0]["ok"] is False, str(answers))

    # --- first payment grants 30 days ------------------------------------
    tg.calls.clear()
    bot.on_successful_payment(UID, UID, payment(UID, 250, charge="charge-A"))
    user = st.get_user(UID)
    check("plan is pro", user["plan"] == config.SUB_PLAN, str(user["plan"]))
    exp = datetime.fromisoformat(user["plan_expires_at"])
    check("expiry is about 30 days out",
          abs((exp - datetime.now(timezone.utc)) - timedelta(days=30)) < timedelta(minutes=5),
          str(exp))
    sub = st.get_subscription(UID)
    check("subscription row stored", sub and sub["charge_id"] == "charge-A", str(sub))
    check("payment recorded", (st.last_payment(UID) or {}).get("stars") == 250)
    check("user told access is live", any("تم" in m["text"] for m in find(tg.calls, "sendMessage")))
    check("subscriber is unlimited", entitlement.daily_limit(user) == 0)
    check("subscriber gets the full ladder", entitlement.max_height(user) == config.SUB_MAX_HEIGHT)

    # --- buying again extends instead of double-charging ------------------
    before = datetime.fromisoformat(st.get_user(UID)["plan_expires_at"])
    tg.calls.clear()
    bot.on_successful_payment(UID, UID, payment(UID, 250, charge="charge-B"))
    after = datetime.fromisoformat(st.get_user(UID)["plan_expires_at"])
    check("second purchase adds 30 days", after - before == timedelta(days=config.SUB_DAYS),
          f"{before} -> {after}")
    cancels = find(tg.calls, "editUserStarSubscription")
    check("the second chain is stopped from renewing",
          cancels and cancels[0]["is_canceled"] is True and cancels[0]["telegram_payment_charge_id"] == "charge-B",
          str(cancels))
    check("the running chain keeps its id", st.get_subscription(UID)["charge_id"] == "charge-A")
    check("renewal flag stays on", st.get_subscription(UID)["auto_renew"] == 1)

    # --- a renewal follows Telegram's own date ---------------------------
    now = datetime.now(timezone.utc)
    st.grant_subscription(UID, iso(now + timedelta(days=1)), charge_id="charge-A",
                          last_charge_id="charge-B", stars=250)
    tg.calls.clear()
    renew = payment(UID, 250, charge="charge-C", first=False, recurring=True, days=31)
    bot.on_successful_payment(UID, UID, renew)
    exp = datetime.fromisoformat(st.get_user(UID)["plan_expires_at"])
    check("renewal takes Telegram's date",
          abs(exp - datetime.fromtimestamp(renew["subscription_expiration_date"], timezone.utc)) < timedelta(seconds=2),
          str(exp))
    check("renewal is logged as a renewal", st.last_payment(UID)["kind"] == "subscription_renewal")

    # --- expiry drops back to the free tier ------------------------------
    # Checked on a plain user: the owner (UID here) is never capped.
    st.touch_user(OTHER, "other", "free")
    st.grant_subscription(OTHER, iso(datetime.now(timezone.utc) - timedelta(days=1)))
    user = st.get_user(OTHER)
    check("expired subscription reads as free", entitlement.plan_of(user) == "free", str(user["plan"]))
    check("expired gets the free allowance", entitlement.daily_limit(user) == config.FREE_DAILY_LIMIT)
    check("expired gets 720p", entitlement.max_height(user) == config.FREE_MAX_HEIGHT)
    check("expired blocked at the cap", entitlement.check(user, config.FREE_DAILY_LIMIT)[0] is False)
    check("expired user keeps the free plan", user["plan"] == config.SUB_PLAN and entitlement.plan_of(user) == "free")
    check("expired user is not offered an ad", entitlement.gate_status(user, 99)["needs_ad"] is False)

    # --- the cap offer is the subscription, not an ad --------------------
    tg.calls.clear()
    bot.offer_subscribe(UID, UID, config.FREE_DAILY_LIMIT)
    sent = find(tg.calls, "sendMessage")
    check("cap message offers the subscription",
          bool(sent) and "نجمة" in sent[0]["text"] and sent[0]["reply_markup"] is not None,
          str(sent[:1]))

    # --- cancellation and failed renewal keep the paid days --------------
    st.grant_subscription(UID, iso(datetime.now(timezone.utc) + timedelta(days=12)),
                          charge_id="charge-A", last_charge_id="charge-C", stars=250)
    bot.on_subscription_update({"user": {"id": UID}, "state": "canceled", "invoice_payload": "sub:250:1"})
    sub = st.get_subscription(UID)
    check("cancelled turns auto-renew off", sub["auto_renew"] == 0, str(sub))
    check("cancelled keeps access", entitlement.is_subscriber(st.get_user(UID)) is True)
    bot.on_subscription_update({"user": {"id": UID}, "state": "active", "invoice_payload": "sub:250:1"})
    check("re-enabled turns auto-renew back on", st.get_subscription(UID)["auto_renew"] == 1)
    bot.on_subscription_update({"user": {"id": UID}, "state": "failed", "invoice_payload": "sub:250:1"})
    sub = st.get_subscription(UID)
    check("failed renewal is recorded", sub["status"] == "failed", str(sub))
    check("failed renewal keeps the days already paid", entitlement.is_subscriber(st.get_user(UID)) is True)

    # --- admin sees the money, and a refund cuts access ------------------
    st.grant_subscription(OTHER, iso(datetime.now(timezone.utc) + timedelta(days=20)),
                          charge_id="charge-X", last_charge_id="charge-X", stars=250)
    st.record_payment(OTHER, kind="subscription", stars=250, charge_id="charge-X")
    stats = st.admin_stats()
    check("admin counts subscribers", stats["subscribers"] >= 2, str(stats))
    check("admin sees stars this month", stats["stars_month"] >= 500, str(stats))
    check("admin sees stars total", stats["stars_total"] >= 500, str(stats))

    tg.calls.clear()
    bot.on_refund(UID, UID, f"/refund {OTHER}")
    refunds = find(tg.calls, "refundStarPayment")
    check("refund sent to Telegram",
          refunds and refunds[0]["user_id"] == OTHER and refunds[0]["telegram_payment_charge_id"] == "charge-X",
          str(refunds))
    check("refunded user is back on free", st.get_user(OTHER)["plan"] == "free")
    check("refunded user loses access", entitlement.is_subscriber(st.get_user(OTHER)) is False)
    check("refund subtracts from the Stars total",
          st.admin_stats()["stars_total"] == stats["stars_total"] - 250, str(st.admin_stats()))

    tg.calls.clear()
    bot.on_refund(OTHER, OTHER, f"/refund {UID}")
    check("refund is owner only", not find(tg.calls, "refundStarPayment"))

    # --- the owner is never capped, and commands are registered ----------
    owner = st.get_user(UID)
    check("owner is unlimited", entitlement.daily_limit(owner) == 0 and entitlement.is_owner(owner))
    tg.calls.clear()
    bot.register_commands()
    cmds = find(tg.calls, "setMyCommands")
    names = [c["command"] for c in (cmds[0]["commands"] if cmds else [])]
    check("command menu registered", "subscribe" in names and "plan" in names, str(names))
    check("admin gets its own scoped list",
          len(cmds) > 1 and any(c["command"] == "admin" for c in cmds[-1]["commands"]), str(len(cmds)))

    print()
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        return 1
    print("all subscription tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(run())
