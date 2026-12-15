"""The subscription seam.

Right now nothing is charged and every allowed user gets the same treatment.
When you decide to sell access, this is the only file that has to change:
set `plan` on the user's row (and `plan_expires_at`), and the checks below
start doing real work. No payment code is included on purpose - it is not
built yet, so the bot does not pretend it is.
"""

import config


def plan_of(user: dict | None) -> str:
    if not user:
        return config.DEFAULT_PLAN
    plan = (user.get("plan") or config.DEFAULT_PLAN).lower()
    return plan if plan in config.PLAN_DAILY_LIMIT else config.DEFAULT_PLAN


def daily_limit(plan: str) -> int:
    """0 means unlimited."""
    return config.PLAN_DAILY_LIMIT.get(plan, 0)


def check(user: dict | None, used_today: int) -> tuple[bool, str | None]:
    """Return (allowed, reason). Reason is Arabic, shown to the user."""
    plan = plan_of(user)
    limit = daily_limit(plan)

    # --- future subscription gate -------------------------------------
    # if plan == "free" and used_today >= config.FREE_TRIAL_DOWNLOADS:
    #     return False, "خلصت حصتك المجانية النهاردة. اشترك في الخطة المدفوعة عشان تكمّل."
    # if user and user.get("plan_expires_at") and expired(user["plan_expires_at"]):
    #     return False, "اشتراكك خلص. جرّد الاشتراك عشان تكمّل."

    if limit and used_today >= limit:
        return False, f"وصلت لحد النهاردة ({limit} فيديو). جرّب تاني بكرة."
    return True, None
