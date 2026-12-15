"""Who may download what, and how much.

Two ways to get more than the free tier:

  * a Telegram Stars subscription (30 days, plan "pro"): no daily cap, and
    the full height ladder. The paid window lives in users.plan_expires_at,
    so an expired subscription drops back to the free tier by itself - there
    is no job to run and nothing can "break" when it lapses.
  * a rewarded ad (only while config.AD_GATE_MODE is not "off"): the dormant
    AdsGram path, kept so the policy can be re-armed with one value.

The bot is never locked out: without either, the user keeps the free daily
allowance, every command, and the offer.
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


def _now() -> datetime:
    return datetime.now(timezone.utc)


def subscription_expiry(user: dict | None) -> datetime | None:
    """End of the paid window, if it is still running."""
    dt = _parse((user or {}).get("plan_expires_at"))
    if dt and dt > _now():
        return dt
    return None


def is_subscriber(user: dict | None) -> bool:
    if not user:
        return False
    plan = (user.get("plan") or "").lower()
    return plan == config.SUB_PLAN and subscription_expiry(user) is not None


def is_owner(user: dict | None) -> bool:
    """The owner (and anyone on the admin list) is never capped."""
    if not user:
        return False
    uid = user.get("telegram_id")
    return uid is not None and int(uid) in config.ADMIN_IDS


def plan_of(user: dict | None) -> str:
    if not user:
        return config.DEFAULT_PLAN
    plan = (user.get("plan") or config.DEFAULT_PLAN).lower()
    if plan not in config.PLAN_DAILY_LIMIT:
        plan = config.DEFAULT_PLAN
    # The paid period ran out: back to the free tier, no crash, no manual step.
    if plan == config.SUB_PLAN and subscription_expiry(user) is None:
        plan = "free"
    return plan


def unlimited(user: dict | None) -> bool:
    return is_owner(user) or plan_of(user) == config.SUB_PLAN


def unlocked_until(user: dict | None) -> datetime | None:
    """End of the rewarded-ad window, if it is still running."""
    dt = _parse((user or {}).get("access_until"))
    if dt and dt > _now():
        return dt
    return None


def is_unlocked(user: dict | None) -> bool:
    return unlocked_until(user) is not None


def daily_limit(user: dict | None) -> int:
    """0 means unlimited."""
    if unlimited(user):
        return 0
    plan = plan_of(user)
    limit = config.PLAN_DAILY_LIMIT.get(plan, 0)
    if plan == "free" and is_unlocked(user):
        limit = (limit or config.FREE_DAILY_LIMIT) + config.UNLOCK_BONUS_DOWNLOADS
    return limit


def max_height(user: dict | None) -> int:
    """Highest resolution this user may ask for."""
    if unlimited(user):
        return config.SUB_MAX_HEIGHT
    return config.FREE_MAX_HEIGHT


def status(user: dict | None, used_today: int) -> dict:
    limit = daily_limit(user)
    remaining = max(0, limit - used_today) if limit else 10 ** 6
    until = unlocked_until(user)
    expires = subscription_expiry(user)
    return {
        "plan": plan_of(user),
        "limit": limit,
        "used": used_today,
        "remaining": remaining,
        "max_height": max_height(user),
        "unlocked_until": until.isoformat(timespec="seconds") if until else None,
        "subscribed": is_subscriber(user),
        "owner": is_owner(user),
        "expires_at": expires.isoformat(timespec="seconds") if expires else None,
        "can_download": remaining > 0,
        "can_unlock": until is None,
    }


def gate_status(user: dict | None, used_today: int) -> dict:
    """Where the user stands: the plan allowance, plus the ad gate if armed.

    One config value (config.AD_GATE_MODE) decides the ad policy:
      every_3_from_start - credits bought with ads; zero credits = show the ad
      free_first_3       - daily allowance first, then the ad for a 24h window
      off                - no ad gate: the plan allowance is the whole story
    A subscriber or the owner never needs an ad in any mode.
    """
    mode = config.AD_GATE_MODE
    st = status(user, used_today)
    credits = int((user or {}).get("ad_credits") or 0)
    out = dict(st)
    out["mode"] = mode
    out["credits"] = credits
    if st["subscribed"] or st["owner"] or mode == "off":
        out.update(needs_ad=False, can_unlock=False)
        return out
    if mode == "free_first_3":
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
