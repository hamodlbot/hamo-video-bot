# بوت تحميل الفيديوهات بتاعك 🎬

بوت تيليجرام خاص بيك: تبعتله أي لينك فيديو، ينزّله ويرجّعهولك جاهز ترفعه على قنواتك.

شغّال 24 ساعة على سيرفر، مش محتاج جهازك يفضل مفتوح.

---

## إزاي تستخدمه

1. افتح تيليجرام على البوت بتاعك.
2. ابعتله أي لينك فيديو.
3. هيوريك نسبة التحميل والسرعة والوقت الباقي.
4. لما يخلص، الفيديو هيوصلك في الشات — نزّله وارفعه على قناتك.

### الأوامر

| الأمر | بيعمل إيه |
|---|---|
| `/start` | رسالة الترحيب |
| `/id` | يقولك الـ ID بتاعك |
| `/stats` | عدد الفيديوهات والحجم اللي نزّلته |
| `/cancel` | يوقف التحميل اللي شغال |
| `/help` | كل الأوامر |

### أول مرة بس: كود التفعيل

أول مرة السيرفر يشتغل، بيطلّع كود من 6 حروف في اللوجز (زي `K7P4QM`). ابعت الكود ده للبوت في تيليجرام — أول رسالة فيها الكود بتربط البوت بيك انت وبس، وبتفضل مربوطة بيك للأبد.

**قبل ما تبعت الكود، البوت مش بيرد على أي حد خالص** — ولا حتى برسالة رفض.

---

## حاجات لازم تعرفها

- **حد تيليجرام 50 ميجا** للبوتات. لو الفيديو أكبر، البوت بيجرّب جودة أقل لوحده. لو لسه أكبر، بيقولك الحجم ويسألك: جودة أقل، ولا الصوت بس.
- **تيك توك وX وفيسبوك وانستجرام**: بيشتغلوا من السيرفر.
- **يوتيوب من السيرفر**: يوتيوب بيرفض التحميل من IP سيرفر («تأكد إنك مش بوت»). دي حقيقة مش عيب في البوت، ومحتاجة بروكسي مدفوع (تفاصيل في DEPLOY_RENDER.md). على نت البيت يوتيوب بيشتغل عادي.
- **عدّاد الاستخدام**: ممكن يتصفّر لو السيرفر اتعمل له تحديث — البوت نفسه بيفضل مربوط بيك.

---

## لو موقع رفض التحميل

البوت هيقولك اسم الموقع والسبب. لو يوتيوب، ده معناه إن السيرفر محتاج بروكسي — مش حاجة انت تعملها.

## Not active: the Telegram Stars subscription (2026-12-15)

`bot.py`, `store.py`, `entitlement.py` and `strings.py` in this repo contain a
complete Telegram Stars subscription: `/subscribe` (30-day invoice in Stars),
pre-checkout validation, `successful_payment` handling that extends rather than
double-charges, Telegram's own canceled/active/failed subscription updates,
`/plan` for subscribers and free users, subscriber and Stars totals in
`/admin`, an owner-only `/refund`, plus `/terms` and `/paysupport`.

**It is committed but never deployed, and it is switched off by design.** The
running service is the previous build (`1c8a631`): private to the owner, ad gate
off, unlimited downloads. Nothing needs to be done to keep it that way.

What would change if it were ever turned on:

- With the ad gate off, "off" would mean *free tier only* (3 downloads a day at
  720p) instead of unlimited for everyone. The owner stays unlimited either way.
- `SUB_PRICE_STARS` (default 250) sets the price; 250 Stars nets about 3.25 USD
  at Telegram's published reward rate of 0.013 USD per Star (Bot Platform
  Developer Terms 6.2.4).
- `PUBLIC_MODE=1` opens the bot beyond `ALLOWED_USER_IDS`; without it only the
  allowlisted owner can use the bot.

Tests for it live in `tests/test_subscription.py` (41 checks) and pass; they
touch no network.

**Status after the revert:** the subscription work is no longer on `main` - it
lives in commit `011f977` (recoverable with `git revert` of this revert) and was
never deployed. `main` carries only the public-mode switch below.
