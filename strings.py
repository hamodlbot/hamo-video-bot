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
    "فتحات النهاردة: {unlocks_today}\n"
    "فتحات إجمالي: {unlocks_total}\n"
    "مفتوح دلوقتي: {unlocked_now}"
)
ADMIN_USER_ROW = "• {uid} {name} — {downloads} تحميل، {unlocks} فتح"
ADMIN_NO_USERS = "مفيش مستخدمين لسه."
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

# --- files over Telegram's 50 MB cap: a one-time link ----------------------
LINK_READY = (
    "{title}\n"
    "الجودة: {height}p • الحجم: {size}\n\n"
    "الحجم أكبر من حد تيليجرام ({limit} ميجا)، فده لينك تحميل مباشر:\n"
    "{url}\n\n"
    "اللينك يشتغل مرة واحدة، وصالح {minutes} دقيقة، وبعدها الملف بيتشال."
)
LINK_BUSY = (
    "في ملف كبير بيتجهّز لد حد تاني دلوقتي.\n"
    "استنى دقيقة وجرّب تاني — بنحمّل ملف واحد كبير في المرة عشان السيرفر يفضل سليم."
)
LINK_NO_SPACE = (
    "مساحة السيرفر مش كفاية للملف ده دلوقتي.\n"
    "جرّب تاني بعد شوية، أو ابعت لينك أقصر."
)
LINK_FAILED = "مش قادر أجهّز اللينك دلوقتي. جرّب تاني."
LINK_GONE = "اللينك ده انتهى أو استخدم قبل كده. ابعت اللينك تاني للبوت."
