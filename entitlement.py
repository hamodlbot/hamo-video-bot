"""Who may download what, and how much.

Free tier: FREE_DAILY_LIMIT downloads a day, capped at FREE_MAX_HEIGHT pixels.
Watching one rewarded ad buys UNLOCK_BONUS_DOWNLOADS more for UNLOCK_HOURS
hours (the window lives on the user row, keyed by Telegram id, so it cannot
be shared). The bot is never locked: without the bonus the user still gets
the normal daily allowance, commands, and the offer.
"""

from datetime import datetime, timezone

import config


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def plan_of(user: dict | None) -> str:
    if not user:
        return config.DEFAULT_PLAN
    plan = (user.get("plan") or config.DEFAULT_PLAN).lower()
    return plan if plan in config.PLAN_DAILY_LIMIT else config.DEFAULT_PLAN


def unlocked_until(user: dict | None) -> datetime | None:
    """End of the rewarded-ad window, if it is still running."""
    dt = _parse((user or {}).get("access_until"))
    if dt and dt > datetime.now(timezone.utc):
        return dt
    return None


def is_unlocked(user: dict | None) -> bool:
    return unlocked_until(user) is not None


def daily_limit(user: dict | None) -> int:
    """0 means unlimited."""
    plan = plan_of(user)
    limit = config.PLAN_DAILY_LIMIT.get(plan, 0)
    if plan == "free" and is_unlocked(user):
        limit = (limit or config.FREE_DAILY_LIMIT) + config.UNLOCK_BONUS_DOWNLOADS
    return limit


def max_height(user: dict | None) -> int:
    """Highest resolution this user may ask for."""
    plan = plan_of(user)
    if plan == "free":
        return config.FREE_MAX_HEIGHT
    return 4320


def status(user: dict | None, used_today: int) -> dict:
    limit = daily_limit(user)
    remaining = max(0, limit - used_today) if limit else 10 ** 6
    until = unlocked_until(user)
    return {
        "plan": plan_of(user),
        "limit": limit,
        "used": used_today,
        "remaining": remaining,
        "max_height": max_height(user),
        "unlocked_until": until.isoformat(timespec="seconds") if until else None,
        "can_download": remaining > 0,
        "can_unlock": until is None,
    }


def gate_status(user: dict | None, used_today: int) -> dict:
    """Where the user stands under the configured ad gate.

    One config value (config.AD_GATE_MODE) decides the whole policy:
      every_3_from_start - credits bought with ads; zero credits = show the ad
      free_first_3       - daily allowance first, then the ad for a 24h window
      off                - no gate at all
    """
    mode = config.AD_GATE_MODE
    st = status(user, used_today)
    credits = int((user or {}).get("ad_credits") or 0)
    out = dict(st)
    out["mode"] = mode
    out["credits"] = credits
    uid = (user or {}).get("telegram_id")
    if uid is not None and int(uid) in config.ADMIN_IDS:
        # The owner tests the bot without ever hitting an ad wall.
        out.update(needs_ad=False, can_download=True, can_unlock=False)
        return out
    if mode == "off":
        out.update(needs_ad=False, can_download=True, limit=0, remaining=10 ** 6, can_unlock=False)
    elif mode == "free_first_3":
        out.update(
            needs_ad=(not st["can_download"]) and st["can_unlock"],
            can_download=st["can_download"],
        )
    else:  # every_3_from_start
        out.update(
            needs_ad=credits <= 0,
            can_download=credits > 0,
            limit=0,
            remaining=credits,
            can_unlock=credits <= 0,
        )
    return out


def check(user: dict | None, used_today: int) -> tuple[bool, str | None]:
    """Return (allowed, reason). Reason is "ad" when the gate wants an ad."""
    st = gate_status(user, used_today)
    if st["can_download"]:
        return True, None
    return False, "ad" if st["needs_ad"] else "cap"
