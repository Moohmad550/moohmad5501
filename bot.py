import asyncio
import logging
import os
import threading
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, HTTPServer

from google import genai
from google.genai import types
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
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

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
PORT = int(os.environ.get("PORT", "10000"))
MAX_HISTORY_TURNS = 10

MODES = {
    "general": (
        "عام",
        "أنت مساعد ذكي ودود وواضح في بوت تيليغرام. أجب بدقة وبأسلوب عملي ومفيد.",
    ),
    "detailed": (
        "شرح مفصل",
        "أنت معلم وشرحك منظم وواضح. اشرح المفاهيم خطوة بخطوة مع أمثلة واضحة عند الحاجة.",
    ),
    "short": (
        "مختصر",
        "أجب بإيجاز شديد وبنقاط واضحة ومباشرة دون حشو.",
    ),
    "coder": (
        "برمجي",
        "أنت مهندس برمجيات خبير. قدم حلولاً دقيقة وأكواداً نظيفة ومغلفة جيداً مع تنبيه سريع للأخطاء المحتملة.",
    ),
}

user_modes: dict[int, str] = defaultdict(lambda: "general")
user_histories: dict[int, deque[str]] = defaultdict(lambda: deque(maxlen=MAX_HISTORY_TURNS))


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def log_message(self, format, *args):
        return


def start_health_server():
    server = HTTPServer(("0.0.0.0", PORT), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()


def build_gemini_client() -> genai.Client:
    if GEMINI_API_KEY:
        return genai.Client(api_key=GEMINI_API_KEY)
    return genai.Client()


def main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton("تغيير الأسلوب", callback_data="menu_modes"),
            InlineKeyboardButton("مسح الذاكرة", callback_data="reset_memory"),
        ],
        [
            InlineKeyboardButton("المساعدة", callback_data="show_help"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def modes_keyboard(current_mode: str) -> InlineKeyboardMarkup:
    rows = []
    items = list(MODES.items())
    for i in range(0, len(items), 2):
        row = []
        for mode_key, (mode_label, _) in items[i : i + 2]:
            prefix = "✓ " if mode_key == current_mode else ""
            row.append(InlineKeyboardButton(f"{prefix}{mode_label}", callback_data=f"set_mode:{mode_key}"))
        rows.append(row)
    rows.append([InlineKeyboardButton("رجوع للقائمة", callback_data="back_menu")])
    return InlineKeyboardMarkup(rows)


def build_prompt_with_history(user_id: int, new_message: str) -> str:
    history = list(user_histories[user_id])
    if not history:
        return new_message

    transcript = "\n".join(history)
    return (
        "سياق المحادثة السابقة:\n"
        f"{transcript}\n\n"
        "الرسالة الجديدة من المستخدم:\n"
        f"{new_message}"
    )


def generate_gemini_reply(user_id: int, user_text: str) -> str:
    mode_key = user_modes[user_id]
    _, system_instruction = MODES.get(mode_key, MODES["general"])
    prompt = build_prompt_with_history(user_id, user_text)

    client = build_gemini_client()
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
        ),
    )
    reply_text = (response.text or "").strip()
    if not reply_text:
        return "لم أتمكن من توليد رد مناسب، جرّب إعادة صياغة سؤالك."

    user_histories[user_id].append(f"المستخدم: {user_text}")
    user_histories[user_id].append(f"المساعد: {reply_text}")
    return reply_text


async def send_long_message(update: Update, text: str):
    if not update.effective_message:
        return
    for i in range(0, len(text), 4000):
        chunk = text[i : i + 4000]
        await update.effective_message.reply_text(chunk)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    mode_label, _ = MODES[user_modes[update.effective_user.id]]
    text = (
        "أهلاً بك يا محمد! البوت جاهز ويعمل بكامل طاقته.\n\n"
        f"الأسلوب الحالي: {mode_label}\n"
        "أرسل أي رسالة مباشرة للرد عبر Gemini، أو استخدم الأزرار والأوامر التالية:\n"
        "• /mode — اختيار أسلوب الرد\n"
        "• /reset — مسح سجل المحادثة الحالي\n"
        "• /help — عرض التعليمات"
    )
    await update.message.reply_text(text, reply_markup=main_menu_keyboard())


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    text = (
        "طريقة الاستخدام:\n"
        "1. اكتب سؤالك أو طلبك مباشرة في الدردشة.\n"
        "2. استخدم /mode لتبديل أسلوب الإجابة (عام، شرح مفصل، مختصر، برمجي).\n"
        "3. استخدم /reset إذا أردت بدء موضوع جديد بدون سياق سابق.\n\n"
        "تأكد على Render من وجود TELEGRAM_BOT_TOKEN و GEMINI_API_KEY وأمر البدء python bot.py."
    )
    await update.message.reply_text(text, reply_markup=main_menu_keyboard())


async def mode_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    current_mode = user_modes[update.effective_user.id]
    current_label, _ = MODES[current_mode]
    await update.message.reply_text(
        f"الأسلوب الحالي: {current_label}\nاختر الأسلوب المطلوب:",
        reply_markup=modes_keyboard(current_mode),
    )


async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    user_histories[update.effective_user.id].clear()
    await update.message.reply_text(
        "تم مسح ذاكرة المحادثة بنجاح. يمكنك البدء بموضوع جديد الآن.",
        reply_markup=main_menu_keyboard(),
    )


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return

    await query.answer()
    user_id = query.from_user.id
    data = query.data or ""

    if data == "menu_modes":
        current_mode = user_modes[user_id]
        current_label, _ = MODES[current_mode]
        await query.edit_message_text(
            f"الأسلوب الحالي: {current_label}\nاختر الأسلوب المطلوب:",
            reply_markup=modes_keyboard(current_mode),
        )
    elif data.startswith("set_mode:"):
        chosen_mode = data.split(":", 1)[1]
        if chosen_mode in MODES:
            user_modes[user_id] = chosen_mode
            chosen_label, _ = MODES[chosen_mode]
            await query.edit_message_text(
                f"تم تفعيل أسلوب: {chosen_label}",
                reply_markup=modes_keyboard(chosen_mode),
            )
    elif data == "reset_memory":
        user_histories[user_id].clear()
        await query.edit_message_text(
            "تم مسح ذاكرة المحادثة بنجاح.",
            reply_markup=main_menu_keyboard(),
        )
    elif data == "show_help":
        await query.edit_message_text(
            "أرسل أي رسالة مباشرة وسأرد عليك عبر Gemini.\n"
            "استخدم (/mode) لتغيير الأسلوب أو (/reset) لمسح الذاكرة.",
            reply_markup=main_menu_keyboard(),
        )
    elif data == "back_menu":
        mode_label, _ = MODES[user_modes[user_id]]
        await query.edit_message_text(
            f"القائمة الرئيسية — الأسلوب الحالي: {mode_label}",
            reply_markup=main_menu_keyboard(),
        )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message or not update.message.text:
        return

    user_id = update.effective_user.id
    user_text = update.message.text.strip()
    if not user_text:
        return

    await update.message.chat.send_action(action="typing")

    try:
        reply = await asyncio.to_thread(generate_gemini_reply, user_id, user_text)
    except Exception as exc:
        logger.exception("Error while calling Gemini API: %s", exc)
        reply = "حصل خطأ أثناء التواصل مع Gemini. تأكد من صحة GEMINI_API_KEY ومتغيرات البيئة على Render."

    await send_long_message(update, reply)


def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN environment variable.")

    start_health_server()

    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("mode", mode_command))
    app.add_handler(CommandHandler("reset", reset_command))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot started!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
