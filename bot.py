import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus
from telegram.error import TelegramError
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

CHANNEL_USERNAME = "@Termux550"
CHANNEL_URL = "https://t.me/Termux550"
OWNER_USERNAME = "@W_7_8_9"
BRAND_TITLE = "تم برمجة البوت بواسطة محمد — أمن سيبراني"


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def log_message(self, format, *args):
        pass


def start_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def force_sub_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📢 اشترك في القناة أولاً", url=CHANNEL_URL)],
            [InlineKeyboardButton("✅ تم الاشتراك — تحقق", callback_data="check_sub")],
        ]
    )


async def is_user_subscribed(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        member = await context.bot.get_chat_member(chat_id=CHANNEL_USERNAME, user_id=user_id)
        return member.status in (
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.OWNER,
        )
    except TelegramError:
        return False


async def send_welcome_message(update: Update, is_callback: bool = False) -> None:
    text = (
        f"أهلاً بك 👋\n\n"
        f"{BRAND_TITLE}\n"
        f"📢 القناة: {CHANNEL_USERNAME}\n"
        f"👤 للتواصل: {OWNER_USERNAME}"
    )
    if is_callback and update.callback_query:
        await update.callback_query.message.edit_text(text)
    elif update.message:
        await update.message.reply_text(text)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return

    subscribed = await is_user_subscribed(user.id, context)
    if not subscribed:
        force_text = (
            f"⚠️ عذراً، يجب الاشتراك في القناة أولاً لاستخدام البوت:\n"
            f"👉 {CHANNEL_URL}\n\n"
            f"بعد الاشتراك اضغط زر (تم الاشتراك — تحقق)."
        )
        await update.message.reply_text(force_text, reply_markup=force_sub_keyboard())
        return

    await send_welcome_message(update, is_callback=False)


async def check_sub_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user:
        return

    subscribed = await is_user_subscribed(query.from_user.id, context)
    if subscribed:
        await query.answer("تم التحقق من اشتراكك بنجاح ✅")
        await send_welcome_message(update, is_callback=True)
    else:
        await query.answer("لم يتم رصد اشتراكك في القناة بعد ❌", show_alert=True)


def main() -> None:
    start_health_server()
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise ValueError("BOT_TOKEN environment variable is missing")

    app = ApplicationBuilder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(check_sub_callback, pattern="^check_sub$"))
    app.run_polling()


if __name__ == "__main__":
    main()
    
