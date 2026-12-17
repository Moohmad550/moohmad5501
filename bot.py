import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import os
import re
import threading
import requests
from telegram import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME", "@Termux550").strip()
CONTACT_HANDLE = os.getenv("CONTACT_HANDLE", "@W_7_8_9").strip()
OWNER_ID = 5704987418

ENV_ADMIN_IDS = [
    int(item.strip())
    for item in os.getenv("ADMIN_IDS", "").split(",")
    if item.strip().isdigit()
]

MONITOR_GROUP_ID = int(os.getenv("MONITOR_GROUP_ID", "-1005749884647"))
SIGNATURE = "تم برمجة البوت بواسطة محمد — أمن سيبراني"

CHANNELS_FILE = "channels.txt"
ADMINS_FILE = "admins.txt"
WARNINGS_FILE = "warnings.txt"
BANNED_FILE = "banned_users.txt"
RESTRICTED_FILE = "restricted_users.txt"
KNOWN_USERS_FILE = "known_users.txt"
DAILY_STATS_FILE = "daily_stats.txt"

SYSTEM_PROMPT = (
    "أنت مساعد ذكاء اصطناعي خبير وشامل في الأمن السيبراني والحماية الرقمية. "
    "أجب على جميع الأسئلة المتعلقة بالأمن السيبراني، الحماية، الشبكات، البرمجة، "
    "وتحليل الأنظمة بوضوح ودقة باللغة العربية. ركز على الجانب الدفاعي والتعليمي "
    "ولا تقدم أي أدوات اختراق ضارة."
)

PROFANITY_WORDS = ["سب", "شتم", "قحبه", "عرص", "كلب", "حمار"]
MUTE_COMMAND_WORDS = {"اكتمو", "اكتمه", "اكتم", "كتم"}


class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format: str, *args) -> None:
        return


def start_health_server() -> None:
    port = int(os.getenv("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthCheckHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Health HTTP server listening on port %s", port)


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


def load_extra_admins() -> list[int]:
    admins: list[int] = []
    if os.path.exists(ADMINS_FILE):
        with open(ADMINS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                val = line.strip()
                if val.isdigit():
                    uid = int(val)
                    if uid not in admins:
                        admins.append(uid)
    return admins


def get_all_admin_ids() -> set[int]:
    ids = {OWNER_ID}
    ids.update(ENV_ADMIN_IDS)
    ids.update(load_extra_admins())
    return ids


def is_admin(user_id: int) -> bool:
    return user_id in get_all_admin_ids()


def add_extra_admin(target_id: int) -> tuple[bool, str]:
    if is_owner(target_id):
        return False, f"الآيدي `{target_id}` هو المالك الأساسي للبوت بالفعل."
    if target_id in ENV_ADMIN_IDS:
        return False, f"الآيدي `{target_id}` مضاف مسبقاً ضمن متغيرات البيئة."
    extra = load_extra_admins()
    if target_id in extra:
        return False, f"الآيدي `{target_id}` مضاف مسبقاً كأدمن."
    extra.append(target_id)
    with open(ADMINS_FILE, "w", encoding="utf-8") as f:
        for uid in extra:
            f.write(f"{uid}\n")
    return True, f"✅ تمت إضافة المستخدم `{target_id}` كأدمن بنجاح."


def remove_extra_admin(target_id: int) -> tuple[bool, str]:
    if is_owner(target_id):
        return False, "⚠️ لا يمكن حذف المالك الأساسي للبوت."
    if target_id in ENV_ADMIN_IDS:
        return False, f"⚠️ الآيدي `{target_id}` مضبوط من متغيرات البيئة؛ احذفه من Environment على Render."
    extra = load_extra_admins()
    if target_id not in extra:
        return False, f"الآيدي `{target_id}` غير موجود في قائمة الأدمنية المضافين."
    updated = [uid for uid in extra if uid != target_id]
    with open(ADMINS_FILE, "w", encoding="utf-8") as f:
        for uid in updated:
            f.write(f"{uid}\n")
    return True, f"🗑️ تم إزالة صلاحية الأدمن عن `{target_id}`."


def clean_channel_username(channel: str) -> str:
    ch = channel.strip()
    if ch.startswith("https://t.me/"):
        ch = ch.replace("https://t.me/", "").split("/")[0]
    elif ch.startswith("http://t.me/"):
        ch = ch.replace("http://t.me/", "").split("/")[0]
    elif ch.startswith("t.me/"):
        ch = ch.replace("t.me/", "").split("/")[0]
    ch = ch.lstrip("@").strip()
    return f"@{ch}" if ch else ""


def load_channels() -> list[str]:
    channels: list[str] = []
    default_ch = clean_channel_username(CHANNEL_USERNAME)
    if default_ch:
        channels.append(default_ch)

    if os.path.exists(CHANNELS_FILE):
        with open(CHANNELS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                ch = clean_channel_username(line)
                if ch and ch not in channels:
                    channels.append(ch)
    return channels


def add_channel_to_file(channel: str) -> tuple[bool, str]:
    ch = clean_channel_username(channel)
    if not ch or len(ch) < 2:
        return (
            False,
            "صيغة القناة غير صحيحة. أرسل يوزر مثل `@ChannelName` أو رابط `https://t.me/ChannelName`.",
        )
    current = load_channels()
    if ch in current:
        return False, f"القناة {ch} مضافة مسبقاً."

    extra: list[str] = []
    if os.path.exists(CHANNELS_FILE):
        with open(CHANNELS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                item = clean_channel_username(line)
                if item and item not in extra:
                    extra.append(item)
    extra.append(ch)
    with open(CHANNELS_FILE, "w", encoding="utf-8") as f:
        for item in extra:
            f.write(f"{item}\n")
    return True, f"✅ تمت إضافة القناة {ch} إلى قائمة الاشتراك الإجباري."


def remove_channel_from_file(channel: str) -> tuple[bool, str]:
    ch = clean_channel_username(channel)
    default_ch = clean_channel_username(CHANNEL_USERNAME)
    if ch == default_ch:
        return (
            False,
            f"⚠️ القناة الأساسية {default_ch} مضبوطة من الإعدادات ولا يمكن حذفها من هنا.",
        )

    if not os.path.exists(CHANNELS_FILE):
        return False, "لا توجد قنوات إضافية محفوظة لحذفها."

    extra: list[str] = []
    found = False
    with open(CHANNELS_FILE, "r", encoding="utf-8") as f:
        for line in f:
            item = clean_channel_username(line)
            if not item:
                continue
            if item == ch:
                found = True
            elif item not in extra:
                extra.append(item)

    if not found:
        return False, f"القناة {ch} غير موجودة في القائمة الإضافية."

    with open(CHANNELS_FILE, "w", encoding="utf-8") as f:
        for item in extra:
            f.write(f"{item}\n")
    return True, f"🗑️ تم حذف القناة {ch} من الاشتراك الإجباري."


def load_from_file(filename: str) -> dict[int, int]:
    if not os.path.exists(filename):
        return {}
    data: dict[int, int] = {}
    with open(filename, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split(":")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                data[int(parts[0])] = int(parts[1])
    return data


def save_to_file(filename: str, data: dict[int, int]) -> None:
    with open(filename, "w", encoding="utf-8") as f:
        for uid, count in data.items():
            f.write(f"{uid}:{count}\n")


def add_warning_to_user(target_id: int) -> int:
    warnings = load_from_file(WARNINGS_FILE)
    current = warnings.get(target_id, 0) + 1
    warnings[target_id] = current
    save_to_file(WARNINGS_FILE, warnings)
    return current


def is_blocked_or_restricted(user_id: int) -> tuple[bool, int]:
    banned = load_from_file(BANNED_FILE)
    restricted = load_from_file(RESTRICTED_FILE)
    if user_id in banned:
        return True, 0
    if user_id in restricted:
        return True, restricted[user_id]
    return False, 0


def contains_profanity(text: str) -> bool:
    text_lower = text.lower()
    return any(word in text_lower for word in PROFANITY_WORDS)


def record_daily_interaction(user_id: int) -> None:
    today = datetime.date.today().isoformat()
    with open(DAILY_STATS_FILE, "a", encoding="utf-8") as f:
        f.write(f"{today}|{user_id}\n")


def get_daily_stats() -> tuple[int, int]:
    if not os.path.exists(DAILY_STATS_FILE):
        return 0, 0
    today = datetime.date.today().isoformat()
    unique_users: set[str] = set()
    total_questions = 0
    with open(DAILY_STATS_FILE, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split("|")
            if len(parts) == 2 and parts[0] == today:
                unique_users.add(parts[1])
                total_questions += 1
    return len(unique_users), total_questions


async def get_missing_channels(
    user_id: int, context: ContextTypes.DEFAULT_TYPE
) -> list[str]:
    missing: list[str] = []
    for channel in load_channels():
        try:
            member = await context.bot.get_chat_member(chat_id=channel, user_id=user_id)
            if member.status not in {
                ChatMemberStatus.MEMBER,
                ChatMemberStatus.ADMINISTRATOR,
                ChatMemberStatus.OWNER,
            }:
                missing.append(channel)
        except Exception as e:
            logger.error("Failed checking subscription for %s on %s: %s", user_id, channel, e)
            missing.append(channel)
    return missing


def force_sub_keyboard(channels: list[str]) -> InlineKeyboardMarkup:
    keyboard: list[list[InlineKeyboardButton]] = []
    for ch in channels:
        ch_clean = ch.lstrip("@")
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"اشترك في القناة ({ch})",
                    url=f"https://t.me/{ch_clean}",
                )
            ]
        )
    keyboard.append(
        [
            InlineKeyboardButton(
                text="تحقق من الاشتراك ✅",
                callback_data="check_sub",
            )
        ]
    )
    return InlineKeyboardMarkup(keyboard)


def channels_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(text="➕ إضافة قناة", callback_data="ch_add"),
            InlineKeyboardButton(text="➖ حذف قناة", callback_data="ch_remove"),
        ],
        [
            InlineKeyboardButton(text="⬅️ رجوع للوحة الأدمن", callback_data="admin_back"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def admins_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(text="➕ إضافة أدمن", callback_data="adm_add"),
            InlineKeyboardButton(text="➖ حذف أدمن", callback_data="adm_remove"),
        ],
        [
            InlineKeyboardButton(text="⬅️ رجوع للوحة الأدمن", callback_data="admin_back"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def main_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(text="قواعد البوت 🔒", callback_data="bot_rules"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def ask_gemini_cyber(prompt: str) -> str:
    if not GEMINI_API_KEY:
        return "⚠️ لم يتم ضبط GEMINI_API_KEY في متغيرات البيئة على Render."

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": 1200},
    }

    try:
        res = requests.post(url, json=payload, timeout=30)
        res.raise_for_status()
        data = res.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return "لم أتمكن من توليد رد مناسب، يرجى إعادة صياغة السؤال."
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()
    except requests.Timeout:
        return "⏳ انتهت مهلة الاتصال بالذكاء الاصطناعي، أعد المحاولة بعد قليل."
    except Exception as e:
        logger.error("Gemini API Error: %s", e)
        return "❌ حدث خطأ أثناء الاتصال بخدمة الذكاء الاصطناعي."


def format_final_reply(answer: str) -> str:
    return f"{answer}\n\n━━━━━━━━━━━━━━\n{SIGNATURE}\nللتواصل: {CONTACT_HANDLE}"


async def send_log_to_group(
    context: ContextTypes.DEFAULT_TYPE, user, question: str, answer: str
) -> None:
    username_text = f"@{user.username}" if user.username else "لا يوجد"
    log_text = (
        "📥 سجل تفاعل جديد\n"
        f"👤 الاسم: {user.full_name}\n"
        f"🔗 اليوزر: {username_text}\n"
        f"🆔 الآيدي: `{user.id}`\n"
        "━━━━━━━━━━━━━━\n"
        f"❓ السؤال:\n{question}\n"
        "━━━━━━━━━━━━━━\n"
        f"🤖 الجواب:\n{answer}"
    )
    try:
        for i in range(0, len(log_text), 4000):
            await context.bot.send_message(
                chat_id=MONITOR_GROUP_ID,
                text=log_text[i : i + 4000],
            )
    except Exception as e:
        logger.error("Failed to send log: %s", e)


async def mute_user_in_group(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    target_user_id: int,
    target_name: str,
    minutes: int | None = None,
) -> None:
    if not update.message or not update.effective_chat:
        return
    if update.effective_chat.type not in {"group", "supergroup"}:
        await update.message.reply_text("ℹ️ أمر الكتم في المجموعة يعمل داخل مجموعات النقاش.")
        return
    if is_admin(target_user_id):
        await update.message.reply_text("⚠️ لا يمكن كتم أدمن أو مالك البوت.")
        return

    until_date = (
        datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=minutes)
        if minutes and minutes > 0
        else None
    )
    permissions = ChatPermissions(can_send_messages=False)

    try:
        await context.bot.restrict_chat_member(
            chat_id=update.effective_chat.id,
            user_id=target_user_id,
            permissions=permissions,
            until_date=until_date,
        )
        duration_text = f" لمدة {minutes} دقيقة" if minutes and minutes > 0 else ""
        polite_msg = (
            f"تم كتم العضو {target_name}{duration_text} بكل احترام، "
            "نرجو الالتزام بآداب النقاش وقواعد المجموعة."
        )
        await update.message.reply_text(polite_msg)
    except Exception as e:
        logger.error("Failed to mute user %s in chat %s: %s", target_user_id, update.effective_chat.id, e)
        await update.message.reply_text(
            "⚠️ تعذر تطبيق الكتم. تأكد أن البوت مشرف في المجموعة ولديه صلاحية تقييد الأعضاء."
        )


async def unmute_user_in_group(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    target_user_id: int,
    target_name: str,
) -> None:
    if not update.message or not update.effective_chat:
        return
    if update.effective_chat.type not in {"group", "supergroup"}:
        return

    permissions = ChatPermissions(
        can_send_messages=True,
        can_send_audios=True,
        can_send_documents=True,
        can_send_photos=True,
        can_send_videos=True,
        can_send_video_notes=True,
        can_send_voice_notes=True,
        can_send_polls=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True,
    )
    try:
        await context.bot.restrict_chat_member(
            chat_id=update.effective_chat.id,
            user_id=target_user_id,
            permissions=permissions,
        )
        await update.message.reply_text(f"✅ تم فك الكتم عن {target_name}، أهلاً بعودتك للنقاش.")
    except Exception as e:
        logger.error("Failed to unmute user %s: %s", target_user_id, e)
        await update.message.reply_text("⚠️ تعذر فك الكتم، تحقق من صلاحيات البوت في المجموعة.")


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    known = load_from_file(KNOWN_USERS_FILE)
    if user.id not in known:
        known[user.id] = 1
        save_to_file(KNOWN_USERS_FILE, known)

    blocked, days = is_blocked_or_restricted(user.id)
    if blocked and not is_admin(user.id):
        status_msg = (
            "🚫 حسابك محظور."
            if days == 0
            else f"🚫 أنت مقيّد، ولا يمكنك استخدام البوت لمدة {days} يوم."
        )
        await update.message.reply_text(status_msg)
        return

    if update.message.chat.type == "private":
        missing = await get_missing_channels(user.id, context)
        if missing and not is_admin(user.id):
            await update.message.reply_text(
                "🔒 يجب الاشتراك في القنوات التالية أولاً لاستخدام البوت:",
                reply_markup=force_sub_keyboard(missing),
            )
            return

    welcome_text = (
        f"أهلاً بك {user.first_name} في بوت الأمن السيبراني والحماية الذكية 🛡️\n\n"
        "ملاحظة: ما حدا بيقدر يشوف رسائلك غيري أنا وانت (المطور).\n\n"
        "اطرح أي سؤال يتعلق بالأمن السيبراني، الشبكات، الحماية، أو البرمجة وسأجيبك فوراً.\n\n"
        f"{SIGNATURE}\n"
        f"للتواصل: {CONTACT_HANDLE}"
    )
    await update.message.reply_text(welcome_text, reply_markup=main_keyboard())


async def bot_rules_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return
    await query.answer()
    rules = (
        "📜 قواعد استخدام البوت:\n"
        "1. البوت مخصص للأغراض التعليمية والدفاعية والأمن السيبراني الأخلاقي.\n"
        "2. يُمنع منعاً باتاً طلب أدوات اختراق ضارة أو استهداف أشخاص.\n"
        "3. الاحترام المتبادل واجب، وأي إساءة ستؤدي لتقييد الحساب فوراً.\n"
        "4. جميع المحادثات خاصة ومحمية."
    )
    await query.message.reply_text(rules)


async def check_sub_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user:
        return
    await query.answer()
    missing = await get_missing_channels(query.from_user.id, context)
    if not missing:
        await query.edit_message_text(
            "✅ تم التحقق من اشتراكك في جميع القنوات بنجاح. أرسل سؤالك الآن!"
        )
    else:
        await query.edit_message_text(
            "🔒 لا يزال ينقصك الاشتراك في القنوات التالية:",
            reply_markup=force_sub_keyboard(missing),
        )


def build_admin_panel(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    banned_count = len(load_from_file(BANNED_FILE))
    restricted_count = len(load_from_file(RESTRICTED_FILE))
    users_count = len(load_from_file(KNOWN_USERS_FILE))
    channels_count = len(load_channels())
    admins_count = len(get_all_admin_ids())

    keyboard = [
        [
            InlineKeyboardButton(
                text=f"المحظورون ({banned_count}) 🚫",
                callback_data="admin_banned",
            ),
            InlineKeyboardButton(
                text=f"المقيدون ({restricted_count}) 🔇",
                callback_data="admin_restricted",
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"إحصائيات المستخدمين ({users_count}) 👥",
                callback_data="admin_stats",
            ),
            InlineKeyboardButton(
                text="إحصائيات اليوم 📊",
                callback_data="admin_daily",
            ),
        ],
                [
                            InlineKeyboardButton(
                    text=f"قنوات الاشتراك ({channels_count}) 📢",
                    callback_data="admin_channels",
                ),

                
