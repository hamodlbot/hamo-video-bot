"""Hamo's Telegram video bot.

One process, two jobs:
  * long-polls Telegram for messages and runs downloads in worker threads
  * serves a tiny HTTP endpoint on $PORT, which web hosts need and which a
    free uptime pinger can hit to keep a sleeping free instance awake

Run: BOT_TOKEN=... ALLOWED_USER_IDS=123 python bot.py
"""

import json
import logging
import os
import re
import secrets
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

try:  # 3.9+
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - very old python
    ZoneInfo = None
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import downloader
import strings
import webapp
from entitlement import (
    check as entitlement_check,
    plan_of,
    status as plan_status,
    subscription_expiry as entitlement_expiry,
)
from store import Store
from telegram_api import Telegram, TelegramError

log = logging.getLogger("tgbot")

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
# No 0/O/1/I: the code gets typed off a screen by a human.
PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
THROTTLE_SEC = 4.0


# ---------------------------------------------------------------- helpers
def mb(n_bytes: int) -> float:
    return n_bytes / (1024 * 1024)


def fmt_when(iso_ts: str | None) -> str:
    """A stored UTC timestamp, shown in the zone the user thinks in."""
    try:
        dt = datetime.fromisoformat(iso_ts)
    except (TypeError, ValueError):
        return iso_ts or "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if ZoneInfo is not None:
        try:
            dt = dt.astimezone(ZoneInfo(config.DISPLAY_TZ))
        except Exception:  # unknown zone name: show UTC rather than fail
            pass
    return dt.strftime("%Y-%m-%d %H:%M")


def site_of(url: str) -> str:
    host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    return host.removeprefix("www.")


class UserState:
    __slots__ = ("cancel", "busy")

    def __init__(self):
        self.cancel = threading.Event()
        self.busy = False


# ---------------------------------------------------------------- bot
class Bot:
    def __init__(self, tg: Telegram, store: Store):
        self.tg = tg
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="worker")
        self.slots = threading.Semaphore(config.MAX_CONCURRENT_DOWNLOADS)
        self.states: dict[int, UserState] = {}
        self.pending: dict[tuple[int, int], dict] = {}
        self.lock = threading.Lock()
        self.username = ""

    # -- small utilities -------------------------------------------------
    def state(self, uid: int) -> UserState:
        with self.lock:
            if uid not in self.states:
                self.states[uid] = UserState()
            return self.states[uid]

    def access(self, uid: int, text: str) -> str:
        """Decide what to do with a message: ok, refuse, silent, or claim.

        The laptop build fails closed. Until somebody sends the pairing code
        printed in the terminal, every message is ignored completely - no
        reply at all, so a stranger cannot even learn that the bot exists.
        """
        if config.PUBLIC_MODE:
            return "ok"
        if config.ALLOWED_IDS:
            return "ok" if uid in config.ALLOWED_IDS else "refuse"
        owner = self.store.get_kv("owner_id")
        if owner:
            return "ok" if str(uid) == owner else "refuse"
        if not config.PAIRING_MODE:
            return "refuse"
        code = (config.PAIRING_CODE or "").strip().lower()
        if code and code in (text or "").lower():
            return "claim"
        return "silent"

    def claim(self, chat_id: int, uid: int):
        """Bind the bot to this Telegram id, once and for good."""
        self.store.set_kv("owner_id", str(uid))
        self.store.touch_user(uid, None, config.DEFAULT_PLAN)
        log.info("bot paired to telegram id %s", uid)
        self._quiet(self.tg.send_message, chat_id, strings.OWNER_CLAIMED)

    # -- free tier, rewarded ad, plan, admin ------------------------------
    def register_menu_button(self):
        """Point the chat menu button at the unlock mini app (gate on only)."""
        if config.AD_GATE_MODE == "off":
            try:
                self.tg.call("setChatMenuButton", {"menu_button": {"type": "commands"}})
                log.info("ad gate is off; menu button reset to commands")
            except TelegramError as exc:
                log.warning("could not reset the menu button: %s", exc)
            return
        if not config.PUBLIC_URL:
            log.info("PUBLIC_URL is empty; menu button left alone")
            return
        try:
            self.tg.call(
                "setChatMenuButton",
                {
                    "menu_button": {
                        "type": "web_app",
                        "text": strings.MENU_BUTTON_TEXT,
                        "web_app": {"url": config.PUBLIC_URL + "/unlock"},
                    }
                },
            )
            log.info("menu button set to %s/unlock", config.PUBLIC_URL)
        except TelegramError as exc:
            log.warning("could not set the menu button: %s", exc)

    def offer_unlock(self, chat_id: int, uid: int, used_today: int, reply_to=None):
        """Ask for one rewarded ad, in whatever way the gate mode needs."""
        st = plan_status(self.store.get_user(uid), used_today)
        credits = config.AD_CREDITS_PER_AD
        if not config.PUBLIC_URL:
            self._quiet(self.tg.send_message, chat_id, strings.UNLOCK_START_FAILED, reply_to)
            return
        if not st["can_unlock"]:
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.CAP_NO_OFFER.format(limit=st["limit"]),
                reply_to,
            )
            return
        token = secrets.token_urlsafe(24)
        self.store.create_session(uid, token, config.UNLOCK_SESSION_TTL_SEC)
        url = f"{config.PUBLIC_URL}/unlock?s={token}"
        if config.AD_GATE_MODE == "every_3_from_start":
            body = (strings.GATE_FIRST_AD if st["used"] == 0 else strings.GATE_MORE_AD).format(
                credits=credits
            )
        else:
            body = strings.CAP_MESSAGE.format(limit=st["limit"])
        markup = {
            "inline_keyboard": [
                [{"text": strings.GATE_BTN.format(credits=credits), "web_app": {"url": url}}]
            ]
        }
        self._quiet(self.tg.send_message, chat_id, body, reply_to, markup)

    def pin_reward_notice(self, chat_id: int, uid: int):
        """Pin one short message explaining what the reward is, once per user."""
        key = f"reward_notice:{uid}"
        if self.store.get_kv(key):
            return
        if config.AD_GATE_MODE == "every_3_from_start":
            body = strings.REWARD_NOTICE_CREDITS.format(credits=config.AD_CREDITS_PER_AD)
        elif config.AD_GATE_MODE == "free_first_3":
            body = strings.REWARD_NOTICE_WINDOW.format(
                limit=config.FREE_DAILY_LIMIT,
                height=config.FREE_MAX_HEIGHT,
                credits=config.UNLOCK_BONUS_DOWNLOADS,
            )
        else:
            return
        sent = self._send(chat_id, body)
        if not sent:
            return
        try:
            self.tg.call(
                "pinChatMessage",
                {"chat_id": chat_id, "message_id": sent, "disable_notification": True},
            )
            self.store.set_kv(key, "1")
            log.info("pinned the reward notice for %s", uid)
        except TelegramError as exc:
            log.warning("could not pin the reward notice: %s", exc)

    def on_plan(self, chat_id: int, uid: int):
        user = self.store.get_user(uid)
        st = plan_status(user, self.store.count_today(uid))
        sub = self.store.get_subscription(uid) or {}
        if st["owner"]:
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.PLAN_OWNER.format(used=st["used"], height=st["max_height"]),
            )
            return
        if st["subscribed"]:
            body = strings.PLAN_SUB.format(
                used=st["used"],
                height=st["max_height"],
                until=fmt_when(st["expires_at"]),
            )
            if sub and not sub.get("auto_renew"):
                body += strings.PLAN_SUB_NO_RENEW
            body += strings.PLAN_SUB_EXTEND.format(days=config.SUB_DAYS)
            self._quiet(
                self.tg.send_message, chat_id, body, None, self.subscribe_markup(renew=True)
            )
            return
        if config.AD_GATE_MODE == "every_3_from_start":
            credits = self.store.ad_credits(uid)
            body = strings.PLAN_LINE.format(
                plan=st["plan"], used=st["used"], limit=st["limit"] or "—", height=st["max_height"]
            )
            body += strings.PLAN_CREDITS.format(credits=credits)
            if credits <= 0:
                body += strings.PLAN_NEEDS_AD
            self._quiet(self.tg.send_message, chat_id, body)
            return
        body = strings.PLAN_FREE.format(
            used=st["used"],
            limit=st["limit"],
            height=st["max_height"],
            price=config.SUB_PRICE_STARS,
            days=config.SUB_DAYS,
        )
        if st["unlocked_until"]:
            body += strings.PLAN_UNLOCKED.format(
                until=fmt_when(st["unlocked_until"])
            )
        if st["remaining"] <= 0:
            body += strings.PLAN_FREE_CAP
        self._quiet(self.tg.send_message, chat_id, body, None, self.subscribe_markup())

    def on_admin(self, chat_id: int, uid: int):
        if uid not in config.ADMIN_IDS:
            self._quiet(self.tg.send_message, chat_id, strings.NOT_ADMIN)
            return
        stats = self.store.admin_stats()
        body = strings.ADMIN_HEADER.format(**stats)
        subs = self.store.subscriptions_live(10)
        if subs:
            body += strings.ADMIN_SUBS_HEADER + "\n" + "\n".join(
                strings.ADMIN_SUB_ROW.format(
                    uid=r["telegram_id"],
                    name=("@" + r["username"]) if r.get("username") else "—",
                    until=fmt_when(r["expires_ts"]),
                    renew=strings.ADMIN_SUB_RENEW_ON
                    if r.get("auto_renew")
                    else strings.ADMIN_SUB_RENEW_OFF,
                )
                for r in subs
            )
        else:
            body += strings.ADMIN_NO_SUBS
        rows = self.store.admin_recent_users(8)
        if rows:
            body += "\n\nآخر المستخدمين:\n" + "\n".join(
                strings.ADMIN_USER_ROW.format(
                    uid=r["telegram_id"],
                    name=("@" + r["username"]) if r["username"] else "—",
                    downloads=r["ok_downloads"],
                    unlocks=r["unlocks"],
                )
                for r in rows
            )
        else:
            body += "\n\n" + strings.ADMIN_NO_USERS
        self._quiet(self.tg.send_message, chat_id, body)

    # -- Telegram Stars subscription --------------------------------------
    def invoice_link(self) -> str | None:
        """A 30-day Stars subscription invoice, as a shareable payment link.

        createInvoiceLink is the only method that takes subscription_period,
        so the bot sends the link as a button instead of sendInvoice.
        """
        payload = f"sub:{config.SUB_PRICE_STARS}:{int(time.time())}"
        try:
            link = self.tg.call(
                "createInvoiceLink",
                {
                    "title": strings.SUB_INVOICE_TITLE.format(days=config.SUB_DAYS),
                    "description": strings.SUB_INVOICE_DESC.format(days=config.SUB_DAYS),
                    "payload": payload,
                    "provider_token": "",
                    "currency": "XTR",
                    "prices": [
                        {
                            "label": strings.SUB_INVOICE_LABEL.format(days=config.SUB_DAYS),
                            "amount": config.SUB_PRICE_STARS,
                        }
                    ],
                    "subscription_period": config.SUB_PERIOD_SEC,
                },
            )
        except TelegramError as exc:
            log.warning("createInvoiceLink failed: %s", exc)
            return None
        return link if isinstance(link, str) else None

    def subscribe_markup(self, renew: bool = False):
        link = self.invoice_link()
        if not link:
            return None
        if renew:
            text = strings.SUB_RENEW_BTN.format(
                days=config.SUB_DAYS, price=config.SUB_PRICE_STARS
            )
        else:
            text = strings.SUB_BTN.format(price=config.SUB_PRICE_STARS)
        return {"inline_keyboard": [[{"text": text, "url": link}]]}

    def on_subscribe(self, chat_id: int, uid: int, reply_to=None):
        st = plan_status(self.store.get_user(uid), self.store.count_today(uid))
        if st["subscribed"]:
            body = strings.SUB_ALREADY.format(
                until=fmt_when(st["expires_at"]), days=config.SUB_DAYS
            )
            markup = self.subscribe_markup(renew=True)
        else:
            body = strings.SUB_OFFER.format(
                free=config.FREE_DAILY_LIMIT,
                height=config.FREE_MAX_HEIGHT,
                price=config.SUB_PRICE_STARS,
                days=config.SUB_DAYS,
            )
            markup = self.subscribe_markup()
        if not markup:
            self._quiet(self.tg.send_message, chat_id, strings.SUB_FAILED, reply_to)
            return
        self._quiet(self.tg.send_message, chat_id, body, reply_to, markup)

    def offer_subscribe(self, chat_id: int, uid: int, used_today: int):
        """The free allowance is spent and there is no ad to buy more with."""
        st = plan_status(self.store.get_user(uid), used_today)
        body = strings.CAP_SUB.format(
            limit=st["limit"], price=config.SUB_PRICE_STARS, days=config.SUB_DAYS
        )
        self._quiet(self.tg.send_message, chat_id, body, None, self.subscribe_markup())

    def on_pre_checkout(self, query: dict):
        """Answer inside 10 seconds or Telegram cancels the payment."""
        payload = query.get("invoice_payload") or ""
        ok, why = True, None
        if not payload.startswith("sub:"):
            ok, why = False, strings.SUB_PRECHECK_BAD
        elif (query.get("currency") or "").upper() != "XTR":
            ok, why = False, strings.SUB_PRECHECK_BAD
        elif int(query.get("total_amount") or 0) != config.SUB_PRICE_STARS:
            # The price changed between opening the invoice and paying it.
            ok, why = False, strings.SUB_PRICE_CHANGED
        params = {"pre_checkout_query_id": query.get("id"), "ok": ok}
        if not ok:
            params["error_message"] = why
        log.info("pre-checkout %s for %s stars: %s", payload, query.get("total_amount"), ok)
        self._quiet(self.tg.call, "answerPreCheckoutQuery", params)

    def on_successful_payment(self, chat_id: int, uid: int, payment: dict):
        """Grant the paid window. Telegram's dates win wherever they exist."""
        now = datetime.now(timezone.utc)
        stars = int(payment.get("total_amount") or 0)
        charge = payment.get("telegram_payment_charge_id")
        payload = payment.get("invoice_payload") or ""
        first = bool(payment.get("is_first_recurring"))
        tg_exp = payment.get("subscription_expiration_date")
        user = self.store.get_user(uid)
        cur = entitlement_expiry(user)
        sub = self.store.get_subscription(uid) or {}
        stacked = False
        if first and cur:
            # Already subscribed and paid again: add a period on top instead of
            # charging twice for the same days, and stop this second chain from
            # renewing on its own.
            new_exp = cur + timedelta(days=config.SUB_DAYS)
            stacked = True
        elif tg_exp:
            new_exp = datetime.fromtimestamp(int(tg_exp), timezone.utc)
            if cur and new_exp < cur:
                new_exp = cur
        else:
            new_exp = (cur or now) + timedelta(days=config.SUB_DAYS)
        expires_iso = new_exp.isoformat(timespec="seconds")
        chain = None if stacked else (sub.get("charge_id") or charge)
        self.store.grant_subscription(
            uid,
            expires_iso,
            charge_id=chain,
            last_charge_id=charge,
            stars=stars,
            auto_renew=True,
        )
        self.store.record_payment(
            uid,
            kind="subscription" if not payment.get("is_recurring") else "subscription_renewal",
            stars=stars,
            charge_id=charge,
            provider_charge_id=payment.get("provider_payment_charge_id"),
            payload=payload,
            expires_ts=expires_iso,
        )
        log.info(
            "stars payment: %s paid %s stars (first=%s stacked=%s), access until %s",
            uid, stars, first, stacked, expires_iso,
        )
        if stacked and charge:
            self._quiet(
                self.tg.call,
                "editUserStarSubscription",
                {
                    "user_id": uid,
                    "telegram_payment_charge_id": charge,
                    "is_canceled": True,
                },
            )
            body = strings.SUB_EXTENDED.format(
                days=config.SUB_DAYS, until=fmt_when(expires_iso)
            )
        else:
            body = strings.SUB_ACTIVE.format(until=fmt_when(expires_iso))
        self._quiet(self.tg.send_message, chat_id, body)

    def on_subscription_update(self, sub: dict):
        """Telegram's own word on a subscription: canceled, active or failed."""
        uid = (sub.get("user") or {}).get("id")
        state = (sub.get("state") or "").lower()
        if uid is None or not state:
            return
        row = self.store.get_subscription(uid) or {}
        until = fmt_when(row.get("expires_ts"))
        if state == "canceled":
            self.store.set_subscription_state(uid, status="canceled", auto_renew=False)
            body = strings.SUB_CANCELED_NOTE.format(until=until)
        elif state == "active":
            self.store.set_subscription_state(uid, status="active", auto_renew=True)
            body = strings.SUB_REENABLED
        elif state == "failed":
            self.store.set_subscription_state(uid, status="failed", auto_renew=False)
            body = strings.SUB_FAILED_RENEWAL.format(until=until)
        else:
            log.info("subscription update %s for %s ignored", state, uid)
            return
        log.info("subscription %s for %s (access until %s)", state, uid, until)
        self._quiet(self.tg.send_message, uid, body)

    def on_refund(self, chat_id: int, uid: int, text: str, reply_to=None):
        """Owner-only: refund the last Stars payment and cut access now."""
        if uid not in config.ADMIN_IDS:
            self._quiet(self.tg.send_message, chat_id, strings.NOT_ADMIN, reply_to)
            return
        parts = text.split()
        if len(parts) < 2 or not parts[1].lstrip("-").isdigit():
            self._quiet(self.tg.send_message, chat_id, strings.ADMIN_REFUND_USAGE, reply_to)
            return
        target = int(parts[1])
        sub = self.store.get_subscription(target) or {}
        charge = sub.get("last_charge_id") or sub.get("charge_id")
        if not charge:
            self._quiet(self.tg.send_message, chat_id, strings.ADMIN_REFUND_NONE, reply_to)
            return
        last = self.store.last_payment(target)
        try:
            self.tg.call(
                "refundStarPayment",
                {"user_id": target, "telegram_payment_charge_id": charge},
            )
        except TelegramError as exc:
            log.warning("refundStarPayment failed: %s", exc)
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.ERR_GENERIC.format(reason=exc.description),
                reply_to,
            )
            return
        self.store.revoke_subscription(target, status="refunded")
        self.store.record_payment(
            target,
            kind="refund",
            stars=-int((last or {}).get("stars") or 0),
            charge_id=charge,
            note="admin refund",
        )
        self._quiet(self.tg.send_message, chat_id, strings.ADMIN_REFUND_OK.format(uid=target))
        self._quiet(self.tg.send_message, target, strings.SUB_REFUNDED)

    def register_commands(self):
        """Fill Telegram's command menu, and give admins their extra commands."""
        base = [{"command": c, "description": d} for c, d in strings.COMMANDS]
        try:
            self.tg.call("setMyCommands", {"commands": base})
            for admin_id in sorted(config.ADMIN_IDS):
                self.tg.call(
                    "setMyCommands",
                    {
                        "commands": base
                        + [{"command": c, "description": d} for c, d in strings.ADMIN_COMMANDS],
                        "scope": {"type": "chat", "chat_id": admin_id},
                    },
                )
            log.info("registered %s commands in the menu", len(base))
        except TelegramError as exc:
            log.warning("setMyCommands failed: %s", exc)

    def _quiet(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except TelegramError as exc:
            if "not modified" in (exc.description or "").lower():
                return None
            if exc.code == 429:
                time.sleep(2)
                return None
            log.warning("telegram call failed: %s", exc)
            return None

    # -- polling ---------------------------------------------------------
    def poll_forever(self):
        offset = self.store.get_kv("last_update_id")
        offset = int(offset) + 1 if offset and offset.isdigit() else None
        log.info("polling Telegram%s", "" if offset is None else f" from update {offset}")
        while True:
            try:
                updates = self.tg.get_updates(offset=offset, timeout=50)
            except TelegramError as exc:
                log.warning("getUpdates failed: %s", exc)
                time.sleep(3)
                continue
            except Exception as exc:  # network hiccup
                log.warning("getUpdates crashed: %s", exc)
                time.sleep(3)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                self.store.set_kv("last_update_id", str(update["update_id"]))
                self.pool.submit(self._handle_safely, update)

    def _handle_safely(self, update: dict):
        try:
            self.handle(update)
        except Exception:
            log.exception("update %s failed", update.get("update_id"))

    # -- dispatch --------------------------------------------------------
    def handle(self, update: dict):
        if "pre_checkout_query" in update:
            self.on_pre_checkout(update["pre_checkout_query"])
            return
        if "subscription" in update:
            self.on_subscription_update(update["subscription"])
            return
        if "callback_query" in update:
            self.on_callback(update["callback_query"])
            return
        message = update.get("message") or update.get("edited_message")
        if not message:
            return

        chat_id = message["chat"]["id"]
        sender = message.get("from") or {}
        uid = sender.get("id")
        if uid is None:
            return
        text = (message.get("text") or "").strip()
        verdict = self.access(uid, text)

        if verdict == "silent":
            log.info("ignored a message from unpaired telegram id %s", uid)
            return
        if verdict == "refuse":
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.NOT_ALLOWED.format(uid=uid),
                message.get("message_id"),
            )
            return

        self.store.touch_user(uid, sender.get("username"), config.DEFAULT_PLAN)

        payment = message.get("successful_payment")
        if payment:
            self.on_successful_payment(chat_id, uid, payment)
            return

        if verdict == "claim":
            self.claim(chat_id, uid)
            return

        document = message.get("document")
        if document:
            if config.ALLOW_COOKIE_UPLOAD:
                self.on_document(chat_id, uid, document, message.get("message_id"))
            else:
                self._quiet(self.tg.send_message, chat_id, strings.ASK_FOR_LINK)
            return
        if text.startswith("/"):
            self.on_command(chat_id, uid, text, message.get("message_id"))
            return

        urls = URL_RE.findall(text)
        if not urls:
            self._quiet(self.tg.send_message, chat_id, strings.NO_URL_IN_MESSAGE)
            return
        self.start_job(chat_id, uid, urls[0])

    # -- commands --------------------------------------------------------
    def on_command(self, chat_id: int, uid: int, text: str, reply_to):
        command = text.split()[0].split("@")[0].lower()
        if command == "/start":
            self._quiet(self.tg.send_message, chat_id, strings.welcome(self.username or "بوتك"))
            self.pin_reward_notice(chat_id, uid)
        elif command == "/help":
            self._quiet(self.tg.send_message, chat_id, strings.HELP)
        elif command == "/id":
            self._quiet(self.tg.send_message, chat_id, f"الـ ID بتاعك: {uid}")
        elif command == "/stats":
            user = self.store.get_user(uid) or {}
            body = strings.STATS.format(
                count=user.get("downloads", 0),
                size=downloader.human_size(user.get("bytes_total", 0)),
                plan=plan_of(user),
            )
            self._quiet(self.tg.send_message, chat_id, body)
        elif command == "/plan":
            self.on_plan(chat_id, uid)
        elif command == "/subscribe":
            self.on_subscribe(chat_id, uid, reply_to)
        elif command == "/terms":
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.TERMS.format(days=config.SUB_DAYS),
                reply_to,
            )
        elif command == "/paysupport":
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.PAYSUPPORT.format(owner=config.OWNER_USERNAME),
                reply_to,
            )
        elif command == "/refund":
            self.on_refund(chat_id, uid, text, reply_to)
        elif command == "/admin":
            self.on_admin(chat_id, uid)
        elif command == "/cancel":
            state = self.state(uid)
            if state.busy:
                state.cancel.set()
                self._quiet(self.tg.send_message, chat_id, "تمام، بوقف التحميل…")
            else:
                self._quiet(self.tg.send_message, chat_id, strings.CANCELLED_NOTHING)
        elif command == "/cookies" and not config.ALLOW_COOKIE_UPLOAD:
            self._quiet(self.tg.send_message, chat_id, strings.UNKNOWN_COMMAND)
        elif command == "/cookies":
            self._quiet(self.tg.send_message, chat_id, strings.COOKIES_HELP)
        elif command == "/nocookies" and not config.ALLOW_COOKIE_UPLOAD:
            self._quiet(self.tg.send_message, chat_id, strings.UNKNOWN_COMMAND)
        elif command == "/nocookies":
            removed = False
            if os.path.exists(config.COOKIES_FILE):
                os.remove(config.COOKIES_FILE)
                removed = True
            self._quiet(
                self.tg.send_message,
                chat_id,
                strings.COOKIES_CLEARED if removed else strings.ERR_NO_COOKIES,
            )
        else:
            self._quiet(self.tg.send_message, chat_id, strings.UNKNOWN_COMMAND)

    # -- cookies upload --------------------------------------------------
    def on_document(self, chat_id: int, uid: int, document: dict, reply_to):
        name = (document.get("file_name") or "").lower()
        if not (name.endswith(".txt") or (document.get("mime_type") or "") == "text/plain"):
            self._quiet(self.tg.send_message, chat_id, strings.ERR_COOKIES_BAD)
            return
        if int(document.get("file_size") or 0) > 2 * 1024 * 1024:
            self._quiet(self.tg.send_message, chat_id, strings.ERR_COOKIES_BAD)
            return
        os.makedirs(config.DATA_DIR, exist_ok=True)
        tmp_path = os.path.join(config.DATA_DIR, "cookies.incoming")
        try:
            self.tg.download_file(document["file_id"], tmp_path)
        except TelegramError as exc:
            log.warning("cookies download failed: %s", exc)
            self._quiet(self.tg.send_message, chat_id, strings.ERR_GENERIC.format(reason=exc.description))
            return

        with open(tmp_path, "rb") as handle:
            head = handle.read(4096)
        looks_like_cookies = b"Netscape HTTP Cookie File" in head or (
            head.count(b"\t") >= 6 and b".youtube.com" in head
        ) or head.count(b"\t") >= 12
        if not looks_like_cookies:
            os.remove(tmp_path)
            self._quiet(self.tg.send_message, chat_id, strings.ERR_COOKIES_BAD)
            return

        shutil.move(tmp_path, config.COOKIES_FILE)
        os.chmod(config.COOKIES_FILE, 0o600)
        log.info("cookies file updated by %s", uid)
        self._quiet(self.tg.send_message, chat_id, strings.ERR_COOKIES_OK)

    # -- download job ----------------------------------------------------
    def start_job(self, chat_id: int, uid: int, url: str, mode: str = "video", height: int | None = None):
        state = self.state(uid)
        if state.busy:
            self._quiet(self.tg.send_message, chat_id, strings.BUSY)
            return
        state.busy = True
        state.cancel.clear()
        self.pool.submit(self._job_safely, chat_id, uid, url, mode, height)

    def _job_safely(self, chat_id, uid, url, mode, height):
        try:
            self.run_job(chat_id, uid, url, mode, height)
        except Exception:
            log.exception("job failed")
        finally:
            self.state(uid).busy = False

    def run_job(self, chat_id: int, uid: int, url: str, mode: str = "video", height: int | None = None):
        state = self.state(uid)
        started = time.time()
        progress_id = None
        workdir = os.path.join(config.DATA_DIR, "tmp", f"{uid}-{int(started)}")
        path = None
        try:
            user = self.store.get_user(uid)
            used_today = self.store.count_today(uid)
            allowed, _reason = entitlement_check(user, used_today)
            if not allowed:
                if config.AD_GATE_MODE == "off":
                    self.offer_subscribe(chat_id, uid, used_today)
                else:
                    self.offer_unlock(chat_id, uid, used_today)
                return
            cap = plan_status(user, used_today)["max_height"]
            if height and height > cap:
                height = cap

            progress_id = self._send(chat_id, strings.QUEUED)
            info = downloader.probe(url, config.COOKIES_FILE)

            if info.get("is_live"):
                self._edit(chat_id, progress_id, strings.ERR_LIVE)
                return
            duration = info.get("duration") or 0
            if duration and duration > config.MAX_DURATION_SEC:
                self._edit(
                    chat_id,
                    progress_id,
                    strings.ERR_TOO_LONG.format(
                        minutes=int(duration // 60), limit=config.MAX_DURATION_SEC // 60
                    ),
                )
                return

            target = config.SAFE_TARGET_MB * 1024 * 1024
            chosen = height or downloader.plan_height(info, target)
            with self.slots:
                path, info, used_height = self._download_with_fallbacks(
                    chat_id, uid, url, info, chosen, mode, progress_id, state, workdir
                )

            size = os.path.getsize(path)
            if mode == "video" and size > config.MAX_UPLOAD_MB * 1024 * 1024:
                self._offer_choices(chat_id, progress_id, url, size, used_height, info)
                self.store.log_download(uid, url, site_of(url), False, size, time.time() - started, used_height, "too_big")
                os.remove(path)
                path = None
                return

            self._edit(chat_id, progress_id, strings.UPLOADING)
            self._upload(chat_id, path, info, mode, used_height, size)
            self._quiet(self.tg.call, "deleteMessage", {"chat_id": chat_id, "message_id": progress_id})
            self.store.add_usage(uid, size)
            self.store.log_download(uid, url, site_of(url), True, size, time.time() - started, used_height)
            if config.AD_GATE_MODE == "every_3_from_start":
                self.store.consume_ad_credit(uid)
            log.info("sent %s (%s) to %s in %.1fs", downloader.human_size(size), used_height, uid, time.time() - started)
        except downloader.Cancelled:
            if progress_id:
                self._edit(chat_id, progress_id, strings.ERR_CANCELLED)
        except downloader.TooBig as exc:
            self._offer_choices(chat_id, progress_id, url, exc.size, exc.height, {})
        except downloader.DownloadFailed as exc:
            self._report_failure(chat_id, progress_id, exc, url)
            self.store.log_download(uid, url, site_of(url), False, 0, time.time() - started, height, exc.kind)
        finally:
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:  # Windows can still hold the handle for a moment
                    pass
            shutil.rmtree(workdir, ignore_errors=True)

    def _download_with_fallbacks(self, chat_id, uid, url, info, chosen, mode, progress_id, state, workdir):
        # Never spend more than three downloads chasing a size that fits.
        heights = ([h for h in downloader.LADDER if h <= chosen] or [chosen])[:3]
        last_error = None
        for height in heights:
            path, fresh = self._download_one(chat_id, uid, url, height, mode, progress_id, state, workdir)
            size = os.path.getsize(path)
            if mode == "audio" or size <= config.MAX_UPLOAD_MB * 1024 * 1024:
                return path, fresh, height
            log.info("file %s over limit at %sp, stepping down", downloader.human_size(size), height)
            os.remove(path)
            last_error = (size, height)
        raise downloader.TooBig("", last_error[0], last_error[1])

    def _download_one(self, chat_id, uid, url, height, mode, progress_id, state, workdir):
        attempt_dir = os.path.join(workdir, f"h{height}-{mode}")
        last_edit = [0.0]

        def on_progress(status: dict):
            if status.get("status") != "downloading":
                return
            now = time.time()
            if now - last_edit[0] < THROTTLE_SEC:
                return
            last_edit[0] = now
            done = status.get("downloaded_bytes") or 0
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            if total:
                pct = int(done * 100 / total)
                body = strings.PROGRESS.format(
                    pct=pct,
                    done=downloader.human_size(done),
                    total=downloader.human_size(total),
                    speed=downloader.human_size(status.get("speed")) + "/s",
                    eta=downloader.human_eta(status.get("eta")),
                )
            else:
                body = strings.PROGRESS_UNKNOWN.format(done=downloader.human_size(done))
            self._edit(chat_id, progress_id, body)

        def on_stage(_name):
            self._edit(chat_id, progress_id, strings.PROCESSING)

        path, info = downloader.download(
            url,
            height,
            config.COOKIES_FILE,
            attempt_dir,
            mode=mode,
            on_progress=on_progress,
            on_stage=on_stage,
            cancel=state.cancel,
        )
        return path, info

    # -- upload ----------------------------------------------------------
    def _upload(self, chat_id: int, path: str, info: dict, mode: str, height: int | None, size: int):
        ext = os.path.splitext(path)[1].lower() or ".mp4"
        title = info.get("title") or "video"
        caption = strings.DONE_CAPTION.format(
            title=title[:180],
            quality=strings.QUALITY_AUDIO if mode == "audio" else strings.QUALITY_LINE.format(height=height or 0),
            size=downloader.human_size(size),
        )[:1000]

        if mode == "audio":
            filename = downloader.safe_filename(title) + ext
            if ext in (".m4a", ".mp3", ".ogg", ".opus", ".aac"):
                self.tg.upload(
                    "sendAudio",
                    {"chat_id": chat_id, "caption": caption, "title": title[:120]},
                    "audio",
                    path,
                    filename,
                    "audio/mp4" if ext == ".m4a" else "audio/mpeg",
                )
            else:
                self.tg.upload(
                    "sendDocument",
                    {"chat_id": chat_id, "caption": caption},
                    "document",
                    path,
                    filename,
                    "application/octet-stream",
                )
            return

        filename = downloader.safe_filename(title) + ".mp4"
        params = {
            "chat_id": chat_id,
            "caption": caption,
            "supports_streaming": "true",
        }
        if info.get("duration"):
            params["duration"] = int(info["duration"])
        if info.get("width"):
            params["width"] = int(info["width"])
        if info.get("height"):
            params["height"] = int(info["height"])
        try:
            self.tg.upload("sendVideo", params, "video", path, filename, "video/mp4")
        except TelegramError as exc:
            # Some encodings (odd aspect ratios, h265) get refused as a video.
            log.warning("sendVideo refused (%s), sending as document", exc.description)
            self.tg.upload(
                "sendDocument",
                {"chat_id": chat_id, "caption": caption},
                "document",
                path,
                filename,
                "video/mp4",
            )

    # -- choices when the file is too big ---------------------------------
    def _offer_choices(self, chat_id: int, progress_id, url: str, size: int, height: int | None, info: dict):
        remaining = [h for h in downloader.LADDER if height and h < height] or [h for h in downloader.LADDER if h < 240]
        rows = []
        if remaining:
            rows.append([{"text": strings.BTN_LOWER.format(quality=f"{remaining[0]}p"),
                          "callback_data": f"lower:{remaining[0]}"}])
        rows.append([{"text": strings.BTN_AUDIO, "callback_data": "audio"}])
        rows.append([{"text": strings.BTN_CANCEL, "callback_data": "drop"}])
        body = strings.TOO_BIG.format(
            size=downloader.human_size(size), limit=config.MAX_UPLOAD_MB
        )
        with self.lock:
            self.pending[(chat_id, progress_id)] = {
                "url": url,
                "height": height,
                "size": size,
                "remaining": remaining,
            }
        self._edit(chat_id, progress_id, body, {"inline_keyboard": rows})

    def on_callback(self, callback: dict):
        data = callback.get("data") or ""
        message = callback.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        message_id = message.get("message_id")
        uid = (callback.get("from") or {}).get("id")
        if uid is None or self.access(uid, "") != "ok":
            return
        self._quiet(self.tg.answer_callback, callback.get("id"))
        with self.lock:
            job = self.pending.pop((chat_id, message_id), None)
        if not job:
            self._quiet(self.tg.send_message, chat_id, "الطلب ده قديم، ابعت اللينك تاني.")
            return

        if data == "drop":
            self._quiet(self.tg.call, "deleteMessage", {"chat_id": chat_id, "message_id": message_id})
            return
        if data == "audio":
            self._edit(chat_id, message_id, strings.DOWNLOADING_LOWER.format(quality=strings.QUALITY_AUDIO))
            self.start_job(chat_id, uid, job["url"], mode="audio")
            return
        if data.startswith("lower:"):
            try:
                height = int(data.split(":", 1)[1])
            except ValueError:
                return
            self._edit(chat_id, message_id, strings.DOWNLOADING_LOWER.format(quality=f"{height}p"))
            self.start_job(chat_id, uid, job["url"], mode="video", height=height)

    # -- failure reporting -------------------------------------------------
    def _report_failure(self, chat_id: int, progress_id, exc: downloader.DownloadFailed, url: str = ""):
        body = {
            "bot_check": strings.ERR_BOT_CHECK,
            "login": strings.ERR_LOGIN,
            "private": strings.ERR_PRIVATE,
            "unsupported": strings.ERR_UNSUPPORTED,
            "live": strings.ERR_LIVE,
            "timeout": strings.ERR_TIMEOUT,
        }.get(exc.kind) or strings.ERR_GENERIC.format(reason=(exc.detail or "مش معروف")[:300])
        if url:
            body = strings.SITE_LINE.format(site=site_of(url)) + body
        if progress_id:
            self._edit(chat_id, progress_id, body)
        else:
            self._quiet(self.tg.send_message, chat_id, body)

    # -- message helpers --------------------------------------------------
    def _send(self, chat_id: int, text: str, markup=None) -> int | None:
        result = self._quiet(self.tg.send_message, chat_id, text, None, markup)
        return (result or {}).get("message_id")

    def _edit(self, chat_id: int, message_id, text: str, markup=None):
        if not message_id:
            return
        self._quiet(self.tg.edit_message, chat_id, message_id, text, markup)


# ---------------------------------------------------------------- web server
WEB = {"store": None, "tg": None}


class AppHandler(BaseHTTPRequestHandler):
    """Health check, the unlock page, and the two unlock endpoints."""

    server_version = "tgbot"
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        path = urlsplit(self.path).path
        if path in ("/health", "/"):
            return self._send(200, "ok")
        if path == "/unlock":
            return self._send(
                200,
                webapp.page_html(config.ADSGRAM_BLOCK_ID, enabled=config.AD_GATE_MODE != "off"),
                "text/html; charset=utf-8",
            )
        return self._send(404, "not found")

    do_HEAD = do_GET

    def do_POST(self):  # noqa: N802
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return self._send(
                400, json.dumps({"ok": False, "error": "bad body"}), "application/json"
            )
        init_data = str(body.get("init_data") or "")
        session = str(body.get("session") or "")
        try:
            if path == "/api/unlock/start":
                result = webapp.begin(WEB["store"], init_data, session, config.BOT_TOKEN)
                return self._send(200, json.dumps(result), "application/json")
            if path == "/api/unlock/complete":
                result = webapp.complete(WEB["store"], init_data, session, config.BOT_TOKEN)
                self._notify(result)
                payload = {"ok": True}
                for key in ("access_until", "credits"):
                    if key in result:
                        payload[key] = result[key]
                return self._send(200, json.dumps(payload), "application/json")
            return self._send(
                404, json.dumps({"ok": False, "error": "not found"}), "application/json"
            )
        except webapp.InitDataError as exc:
            log.warning("unlock refused on %s: %s", path, exc)
            return self._send(
                403, json.dumps({"ok": False, "error": str(exc)}), "application/json"
            )
        except Exception:
            log.exception("unlock endpoint failed")
            return self._send(
                500, json.dumps({"ok": False, "error": "server error"}), "application/json"
            )

    def _notify(self, result: dict):
        tg = WEB["tg"]
        if not tg:
            return
        uid = result["uid"]
        if "credits" in result:
            text = strings.GATE_CONFIRMED.format(credits=result["credits"])
        else:
            until_iso = result.get("access_until", "")
            try:
                when = datetime.fromisoformat(until_iso).astimezone().strftime("%Y-%m-%d %H:%M")
            except ValueError:
                when = until_iso
            text = strings.UNLOCK_CONFIRMED.format(until=when)
        try:
            tg.send_message(uid, text)
        except TelegramError as exc:
            log.warning("could not send unlock confirmation: %s", exc)

    def log_message(self, *_args):
        return


def start_web_server(store: Store, tg: Telegram):
    WEB["store"] = store
    WEB["tg"] = tg
    try:
        httpd = ThreadingHTTPServer((config.HEALTH_HOST, config.PORT), AppHandler)
    except OSError as exc:
        log.warning("web server could not start on port %s: %s", config.PORT, exc)
        return
    thread = threading.Thread(target=httpd.serve_forever, name="web", daemon=True)
    thread.start()
    log.info("health endpoint listening on %s:%s", config.HEALTH_HOST, config.PORT)


def cleanup_tmp():
    tmp_root = os.path.join(config.DATA_DIR, "tmp")
    if not os.path.isdir(tmp_root):
        os.makedirs(tmp_root, exist_ok=True)
        return
    cutoff = time.time() - config.TMP_MAX_AGE_SEC
    for name in os.listdir(tmp_root):
        path = os.path.join(tmp_root, name)
        try:
            if os.path.getmtime(path) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def main() -> int:
    logging.basicConfig(
        level=getattr(logging, config.LOG_LEVEL, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not config.BOT_TOKEN:
        log.error("BOT_TOKEN is empty - set it to the token BotFather gave you")
        return 2
    os.makedirs(config.DATA_DIR, exist_ok=True)
    cleanup_tmp()

    tg = Telegram(config.BOT_TOKEN, config.API_BASE)
    try:
        me = tg.get_me()
    except TelegramError as exc:
        log.error("Telegram rejected the token: %s", exc)
        return 3

    bot = Bot(tg, Store(config.DB_PATH))
    bot.username = me.get("username") or ""
    start_web_server(bot.store, tg)
    bot.register_menu_button()
    bot.register_commands()

    if config.PUBLIC_MODE:
        who = "public - anyone may use it, free tier applies"
    elif config.ALLOWED_IDS:
        who = f"allowlist {sorted(config.ALLOWED_IDS)}"
    elif config.PAIRING_MODE and not bot.store.get_kv("owner_id"):
        if not config.PAIRING_CODE:
            config.PAIRING_CODE = "".join(
                secrets.choice(PAIRING_ALPHABET) for _ in range(6)
            )
            log.warning("no pairing code was set; using %s", config.PAIRING_CODE)
        who = f"waiting for the pairing code ({config.PAIRING_CODE})"
    elif config.PAIRING_MODE:
        who = f"paired to telegram id {bot.store.get_kv('owner_id')}"
    else:
        who = "EMPTY - nobody may use the bot yet"
    log.info("running as @%s (id %s), %s", bot.username, me.get("id"), who)
    try:
        bot.poll_forever()
    except KeyboardInterrupt:
        log.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
