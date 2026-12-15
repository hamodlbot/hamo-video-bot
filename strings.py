"""Every word the user reads lives here, in Egyptian Arabic.
Keep it warm and short, the way Hamo writes.

Nothing here mentions cookies in the delivered build: the cookie import is
dormant (config.ALLOW_COOKIE_UPLOAD) and its strings are only used if someone
turns that on for a server deployment.
"""


def welcome(bot_name: str) -> str:
    return (
        "أهلاً بيك 👋\n"
        f"أنا {bot_name}، بوت التحميل بتاعك.\n\n"
        "ابعتلي أي لينك فيديو وأنا أنزّله وأبعتهولك جاهز ترفعه تاني:\n"
        "يوتيوب • شورتس • فيسبوك • انستجرام • تيك توك • X • وأي حاجة تانية\n\n"
        "/help — كل الأوامر"
    )


HELP = (
    "الأوامر:\n"
    "/plan — حصتك النهاردة وفتحات الإعلان\n"
    "/id — يقولك الـ ID بتاعك على تيليجرام\n"
    "/stats — استهلاكك (عدد الفيديوهات والحجم)\n"
    "/cancel — يوقف التحميل اللي شغال\n"
    "/help — الرسالة دي\n\n"
    "وابعت أي لينك على طول، مش محتاج أي أمر."
)

NOT_ALLOWED = (
    "البوت ده خاص، ومش مسموح لك تستخدمه.\n"
    "الـ ID بتاعك على تيليجرام: {uid}"
)

ASK_FOR_LINK = "ابعتلي لينك الفيديو وأنا أتصرّف 😄"

QUEUED = "استلمت اللينك، بدأت التحميل…"
BUSY = "في تحميل شغال عندك بالفعل. استنى يخلص أو ابعت /cancel."

PROGRESS = (
    "⏬ بنزّل: {pct}%\n"
    "{done} من {total}\n"
    "السرعة: {speed}\n"
    "باقي: {eta}"
)
PROGRESS_UNKNOWN = "⏬ بنزّل… {done} نزلوا لحد دلوقتي"

PROCESSING = "🔧 بجهّز الملف…"
UPLOADING = "📤 بأبعتلك الملف…"

DONE_CAPTION = "{title}\n{quality} • {size}"

TOO_BIG = (
    "نزّلت الفيديو، بس حجمه {size} — وتيليجرام بيسمح للبوتات بـ {limit} ميجا بس.\n\n"
    "أقدر أعملك إيه؟"
)
BTN_LOWER = "أرسله بجودة أقل ({quality})"
BTN_AUDIO = "أرسل الصوت بس (M4A)"
BTN_CANCEL = "خلاص، بلاش"

DOWNLOADING_LOWER = "بنزّل نسخة أخف ({quality})…"

ERR_GENERIC = "معلش، التحميل فشل.\n\nالسبب: {reason}"
ERR_BOT_CHECK = (
    "يوتيوب رفض التحميل من الشبكة دي (بيقول: «تأكد إنك مش بوت»).\n\n"
    "جرّب تاني بعد شوية. لو بتستخدم VPN أو شبكة شركة، اقفلها وجرّب."
)
ERR_LOGIN = (
    "الموقع ده عايز تسجيل دخول عشان يديك الفيديو، ومش بيرضى يديه لبوت.\n\n"
    "جرّب لينك تاني، أو نزّله من المتصفح على جهازك."
)
ERR_PRIVATE = "الفيديو ده خاص أو محذوف، مش قادر أوصله."
ERR_UNSUPPORTED = "اللينك ده مش مدعوم، أو مش فيه فيديو."
ERR_LIVE = "ده بث مباشر، مش هينفع أحمّله كملف."
ERR_TOO_LONG = "الفيديو طويل جداً ({minutes} دقيقة). الحد الأقصى {limit} دقيقة."
ERR_TIMEOUT = "التحميل خد وقت أطول من اللازم ووقف. جرّب تاني أو بجودة أقل."
ERR_CANCELLED = "اتلغى التحميل."
ERR_TOO_BIG_EVEN_LOW = (
    "حتى أقل جودة طلعت {size}، أكبر من حد تيليجرام ({limit} ميجا).\n"
    "الفيديو ده طويل جداً على البوت."
)

STATS = (
    "استهلاكك:\n"
    "الفيديوهات: {count}\n"
    "الحجم الكلي: {size}\n"
    "الخطة: {plan}"
)

UNKNOWN_COMMAND = "مش فاهم الأمر ده. اكتب /help."
NO_URL_IN_MESSAGE = "مفيش لينك في الرسالة. ابعتلي لينك الفيديو."
CANCELLED_NOTHING = "مفيش تحميل شغال أصلاً."

QUALITY_LINE = "{height}p"
QUALITY_AUDIO = "صوت"

OWNER_CLAIMED = (
    "تم ✅\n"
    "البوت بقى بتاعك انت بس، ومحدش تاني يقدر يستخدمه.\n\n"
    "ابعتلي أي لينك فيديو وأنا أنزّله وأبعتهولك."
)

PAIRING_NEEDED = "البوت لسه مش متفعّل. اكتب الكود اللي ظهر في الشاشة السودا."

SITE_LINE = "الموقع: {site}\n\n"

# --- dormant: only used when config.ALLOW_COOKIE_UPLOAD is switched on -----
COOKIES_HELP = (
    "ابعت ملف cookies.txt كـ Document وأنا هستخدمه في التحميلات."
)
ERR_COOKIES_OK = "تمام، حفظت الملف ✅"
ERR_COOKIES_BAD = "الملف ده مش شكله ملف كوكيز (Netscape cookies.txt)."
COOKIES_CLEARED = "مسحت ملف الكوكيز."
ERR_NO_COOKIES = "مفيش ملف كوكيز محفوظ."

# --- free tier, rewarded ad, plan, admin ----------------------------------
CAP_MESSAGE = (
    "خلصت الـ {limit} تحميلات المجانية النهاردة 🙂\n"
    "تحب تفتح 3 تحميلات زيادة لمدة 24 ساعة؟ إعلان واحد بس."
)
CAP_NO_OFFER = (
    "خلصت الـ {limit} تحميلات المجانية النهاردة 🙂\n"
    "الحصتك بتترجع تاني بكرة."
)
UNLOCK_BTN = "اتفرّج على إعلان وافتح 3 تحميلات 🎬"
UNLOCK_START_FAILED = "مش قادر أفتح صفحة الإعلان دلوقتي. جرّب تاني بعد شوية."

UNLOCK_CONFIRMED = (
    "تم ✅\n"
    "فتحتلك 3 تحميلات زيادة، شغالين لحد {until}.\n"
    "ابعت اللينك اللي انت عايزه."
)

PLAN_LINE = (
    "خطتك: {plan}\n"
    "النهاردة: {used} من {limit} تحميل\n"
    "أقصى جودة: {height}p"
)
PLAN_UNLOCKED = "\nالفتحات الزيادة شغالة لحد: {until}"
PLAN_CAN_UNLOCK = "\nممكن تفتح 3 تحميلات زيادة بإعلان واحد: /plan"
PLAN_NO_MORE_TODAY = "\nالحصة خلصت النهاردة، وبترجع بكرة."

ADMIN_HEADER = (
    "لوحة المتابعة:\n"
    "المستخدمين: {users}\n"
    "تحميلات النهاردة: {downloads_today}\n"
    "تحميلات إجمالي: {downloads_total}\n"
    "مشتركين دلوقتي: {subscribers}\n"
    "نجوم الشهر: {stars_month}\n"
    "نجوم إجمالي: {stars_total}\n"
    "فتحات إعلان النهاردة: {unlocks_today}\n"
    "مفتوح بإعلان دلوقتي: {unlocked_now}"
)
ADMIN_USER_ROW = "• {uid} {name} — {downloads} تحميل، {unlocks} فتح"
ADMIN_NO_USERS = "مفيش مستخدمين لسه."
ADMIN_SUBS_HEADER = "\n\nالمشتركين:"
ADMIN_SUB_ROW = "• {uid} {name} — لحد {until}{renew}"
ADMIN_SUB_RENEW_ON = "، بيتجدد"
ADMIN_SUB_RENEW_OFF = "، مش هيتجدد"
ADMIN_NO_SUBS = "\n\nمفيش مشتركين لسه."
ADMIN_REFUND_OK = "تم الاسترجاع ✅ رجعت {uid} للحصة المجانية."
ADMIN_REFUND_NONE = "مفيش دفعة مسجلة للمستخدم ده."
ADMIN_REFUND_USAGE = "استخدمه كده: /refund 123456789"
NOT_ADMIN = "الأمر ده لصاحب البوت بس."
MENU_BUTTON_TEXT = "فتح البوت"

# --- ad gate messages (mode aware) ----------------------------------------
GATE_FIRST_AD = (
    "عشان تنزّل أول فيديو، اتفرّج على إعلان واحد قصير 🎬\n"
    "بعد كده هتفتحلك {credits} تحميلات."
)
GATE_MORE_AD = (
    "خلصت الـ {credits} تحميلات بتوعك 🙂\n"
    "اتفرّج على إعلان واحد وهيفتحلك {credits} تحميلات كمان."
)
GATE_BTN = "اتفرّج على إعلان وافتح {credits} تحميلات 🎬"
GATE_CONFIRMED = "تم ✅ فتحتلك {credits} تحميلات. ابعت اللينك اللي عايزه."
GATE_COOLING = "استنى شوية صغيرة قبل ما تفتح تاني."
PLAN_CREDITS = "\nعندك {credits} تحميلات متاحة"
PLAN_NEEDS_AD = "\nمحتاج إعلان واحد عشان تكمّل"

# --- pinned reward notice -------------------------------------------------
REWARD_NOTICE_CREDITS = (
    "🎬 إزاي البوت بيمشي:\n"
    "كل إعلان تتفرّج عليه بيديك {credits} تحميلات، وبعدها تنزّل براحتك.\n"
    "تقدر تشوف حصتك في أي وقت بأمر /plan."
)
REWARD_NOTICE_WINDOW = (
    "🎬 إزاي البوت بيمشي:\n"
    "عندك {limit} تحميلات مجانية كل يوم بجودة {height}p.\n"
    "لو خلصوا، إعلان واحد يفتحلك {credits} تحميلات زيادة لمدة 24 ساعة.\n"
    "تقدر تشوف حصتك في أي وقت بأمر /plan."
)
PLAN_REMAINING = "\nباقي لك النهاردة: {remaining} تحميل"

# --- Telegram Stars subscription ------------------------------------------
SUB_OFFER = (
    "اشتراك الشهر في البوت ⭐\n"
    "• تحميلات غير محدودة (بدل {free} في اليوم)\n"
    "• جودة لحد 4K (المجاني {height}p)\n"
    "• تحميل واحد في المرة عشان السيرفر يفضل سريع\n\n"
    "{price} نجمة تيليجرام لـ {days} يوم، وبيتجدد تلقائيًا إلا لو قفلته."
)
SUB_ALREADY = (
    "اشتراكك شغال لحد {until} 🙂\n\n"
    "لو دفعت تاني، الـ {days} يوم هيتضافوا على آخر الاشتراك الحالي، "
    "ومش هيتخصم منك مرتين."
)
SUB_BTN = "اشترك بـ {price} نجمة ⭐"
SUB_RENEW_BTN = "زوّد {days} يوم ({price} نجمة)"
SUB_ACTIVE = (
    "تم ✅\n"
    "الاشتراك شغال لحد {until}، والتحميلات بقت غير محدودة.\n"
    "ابعت أي لينك وهنزّله."
)
SUB_EXTENDED = "تم ✅ زوّدتلك {days} يوم. اشتراكك بقى شغال لحد {until}."
SUB_FAILED = "مش قادر أفتح صفحة الدفع دلوقتي. جرّب تاني بعد شوية."
SUB_PRECHECK_BAD = "الفاتورة دي مش متطابقة مع حسابك. ابعت /subscribe وجرّب تاني."
SUB_PRICE_CHANGED = "السعر اتغير من وقت ما الفاتورة اتفتحت. ابعت /subscribe تاني بالسعر الجديد."
SUB_CANCELED_NOTE = "تمام، اشتراكك مش هيتجدد. هيفضل شغال لحد {until}."
SUB_FAILED_RENEWAL = (
    "الدفع التلقائي للاشتراك فشل.\n"
    "اشتراكك لسه شغال لحد {until}. لو عايز تكمّل، ابعت /subscribe."
)
SUB_REENABLED = "تمام، التجديد التلقائي رجع شغال ✅"
SUB_REFUNDED = "اتعمل استرجاع لاشتراكك، والرجوع للحصة المجانية بقى ساري."

PLAN_SUB = (
    "خطتك: مشترك ⭐\n"
    "النهاردة: {used} تحميل (من غير حد)\n"
    "أقصى جودة: {height}p\n"
    "الاشتراك لحد: {until}"
)
PLAN_SUB_NO_RENEW = "\nالتجديد التلقائي مقفول، وهيشتغل لحد آخر المدة."
PLAN_SUB_EXTEND = "\nعايز تزوّد {days} يوم؟ /subscribe"
PLAN_FREE = (
    "خطتك: مجانية\n"
    "النهاردة: {used} من {limit} تحميل\n"
    "أقصى جودة: {height}p\n\n"
    "الاشتراك: {price} نجمة لـ {days} يوم — تحميلات غير محدودة وجودة لحد 4K."
)
PLAN_FREE_CAP = "\nخلصت حصتك النهاردة، وبترجع بكرة. أو اشترك وخلاص."
PLAN_OWNER = (
    "خطتك: صاحب البوت 👑\n"
    "النهاردة: {used} تحميل (من غير حد)\n"
    "أقصى جودة: {height}p"
)
CAP_SUB = (
    "خلصت الـ {limit} تحميلات المجانية النهاردة 🙂\n\n"
    "الاشتراك بـ {price} نجمة يفتحلك تحميلات غير محدودة لمدة {days} يوم.\n"
    "أو استنى بكرة والحصة ترجع."
)

TERMS = (
    "الشروط باختصار:\n"
    "• الاشتراك بيتم بـ Telegram Stars، {days} يوم، وبيتجدد تلقائيًا لحد ما تقفله.\n"
    "• تقدر تقفله في أي وقت من /plan، وهيفضل شغال لحد آخر المدة المدفوعة.\n"
    "• الاشتراك ليك انت بس، ومينفعش تشاركه.\n"
    "• لو حصلت مشكلة في الدفع أو التحميل، ابعت /paysupport."
)
PAYSUPPORT = (
    "لو في مشكلة في الدفع أو الاشتراك، ابعت رسالة لصاحب البوت على @{owner}\n"
    "ودوّر على الفاتورة في تيليجرام: Settings ← My Stars ← Transactions.\n"
    "دعم تيليجرام مش بيتعامل مع مشاكل الاشتراكات دي."
)

# --- command list registered with Telegram --------------------------------
COMMANDS = [
    ("start", "ابدأ من هنا"),
    ("plan", "حصتك وحالة اشتراكك"),
    ("subscribe", "اشتراك الشهر بـ Stars"),
    ("stats", "استهلاكك"),
    ("id", "الـ ID بتاعك"),
    ("cancel", "اوقف التحميل"),
    ("terms", "شروط الاشتراك"),
    ("paysupport", "مساعدة في الدفع"),
    ("help", "كل الأوامر"),
]
ADMIN_COMMANDS = [
    ("admin", "لوحة المتابعة"),
    ("refund", "استرجع اشتراك: /refund ID"),
]

# --- invoice wording (Telegram limits: title 32 chars, description 255) ---
SUB_INVOICE_TITLE = "اشتراك بوت التحميل {days} يوم"
SUB_INVOICE_DESC = (
    "تحميلات غير محدودة وجودة لحد 4K لمدة {days} يوم. "
    "بيتجدد تلقائيًا، وتقدر تقفله في أي وقت من /plan."
)
SUB_INVOICE_LABEL = "{days} يوم"
