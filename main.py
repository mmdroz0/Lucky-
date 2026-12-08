import os
import sqlite3
from datetime import datetime, time, timezone
from functools import wraps

from telegram import Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# تنظیمات از Environment Variables هاست
BOT_TOKEN = os.environ.get("9299847763:AAHK9BSAiztv9Y_0v02Er_vSZJQGbZuxdF0")
GROUP_CHAT_ID = os.environ.get("-5108868399")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN تنظیم نشده است. آن را در Environment Variables هاست وارد کنید.")

if GROUP_CHAT_ID:
    GROUP_CHAT_ID = int(GROUP_CHAT_ID)

REPORT_HOUR = int(os.environ.get("REPORT_HOUR", "20"))
REPORT_MINUTE = int(os.environ.get("REPORT_MINUTE", "59"))

# دیتابیس
conn = sqlite3.connect("group_stats.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER NOT NULL,
        user_id INTEGER,
        username TEXT,
        message_date TEXT NOT NULL
    )
""")
conn.commit()


def admin_only(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        user = update.effective_user

        if chat is None or user is None:
            return

        # اجازه استفاده از پنل در گفتگوی خصوصی با بات
        if chat.type == "private":
            return await func(update, context)

        member = await context.bot.get_chat_member(
            chat_id=chat.id,
            user_id=user.id,
        )
        # وضعیت ادمین در Bot API: administrator یا creator
        if member.status not in ("administrator", "creator"):
            await update.effective_message.reply_text(
                "⛔️ فقط ادمین‌های گروه می‌توانند از این دستور استفاده کنند."
            )
            return

        return await func(update, context)

    return wrapper


async def track_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if msg and msg.date and msg.from_user:
        cursor.execute(
            """INSERT INTO messages
               (chat_id, user_id, username, message_date)
               VALUES (?, ?, ?, ?)""",
            (
                msg.chat_id,
                msg.from_user.id,
                msg.from_user.username,
                msg.date.astimezone(timezone.utc).isoformat(),
            ),
        )
        conn.commit()


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "👋 سلام!\n\n"
        "من بات آمارگیر گروه هستم.\n"
        "/stats — آمار پیام‌های امروز\n"
        "/panel — پنل مدیریت (فقط ادمین)\n"
        "/help — راهنما"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "📖 راهنما:\n"
        "• /stats — آمار پیام‌های امروز گروه\n"
        "• /panel — پنل مدیریت (فقط ادمین‌ها)\n"
        "• /help — همین پیام"
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    today = datetime.now(timezone.utc).date().isoformat()
    cursor.execute(
        "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND message_date LIKE ?",
        (chat_id, f"{today}%"),
    )
    count = cursor.fetchone()[0]
    await update.effective_message.reply_text(
        f"📊 آمار پیام‌های امروز (UTC): {count} پیام"
    )


@admin_only
async def panel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📊 آمار پیام‌های امروز", callback_data="panel_stats_today")],
        [InlineKeyboardButton("📈 آمار کل گروه", callback_data="panel_stats_total")],
        [InlineKeyboardButton("🏆 فعال‌ترین کاربران امروز", callback_data="panel_top_today")],
        [InlineKeyboardButton("⚙️ تنظیمات (به‌زودی)", callback_data="panel_settings")],
    ]
    await update.effective_message.reply_text(
        "🛠 پنل مدیریت بات\n\nلطفاً یک گزینه را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def panel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    chat_id = query.message.chat_id
    today = datetime.now(timezone.utc).date().isoformat()

    if query.data == "panel_stats_today":
        cursor.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND message_date LIKE ?",
            (chat_id, f"{today}%"),
        )
        count = cursor.fetchone()[0]
        await query.edit_message_text(f"📊 آمار پیام‌های امروز: {count} پیام")

    elif query.data == "panel_stats_total":
        cursor.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ?",
            (chat_id,),
        )
        count = cursor.fetchone()[0]
        await query.edit_message_text(f"📈 مجموع پیام‌های ثبت‌شده: {count} پیام")

    elif query.data == "panel_top_today":
        cursor.execute(
            """SELECT username, COUNT(*) AS cnt FROM messages
               WHERE chat_id = ? AND message_date LIKE ?
               GROUP BY username ORDER BY cnt DESC LIMIT 10""",
            (chat_id, f"{today}%"),
        )
        rows = cursor.fetchall()
        if not rows:
            await query.edit_message_text("امروز هنوز پیامی ثبت نشده است.")
        else:
            lines = ["🏆 فعال‌ترین کاربران امروز:\n"]
            for i, (username, count) in enumerate(rows, 1):
                name = f"@{username}" if username else "ناشناس"
                lines.append(f"{i}. {name} — {count} پیام")
            await query.edit_message_text("\n".join(lines))

    elif query.data == "panel_settings":
        await query.edit_message_text("⚙️ بخش تنظیمات هنوز پیاده‌سازی نشده است.")


async def daily_report(context: ContextTypes.DEFAULT_TYPE):
    if not GROUP_CHAT_ID:
        return

    today = datetime.now(timezone.utc).date().isoformat()
    cursor.execute(
        "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND message_date LIKE ?",
        (GROUP_CHAT_ID, f"{today}%"),
    )
    count = cursor.fetchone()[0]

    cursor.execute(
        """SELECT username, COUNT(*) AS cnt FROM messages
           WHERE chat_id = ? AND message_date LIKE ?
           GROUP BY username ORDER BY cnt DESC LIMIT 5""",
        (GROUP_CHAT_ID, f"{today}%"),
    )
    top_users = cursor.fetchall()

    top_text = ""
    if top_users:
        top_text = "\n\n🏆 فعال‌ترین‌ها:\n" + "\n".join(
            f"• @{username or 'ناشناس'}: {total} پیام"
            for username, total in top_users
        )

    await context.bot.send_message(
        chat_id=GROUP_CHAT_ID,
        text=f"📈 گزارش روزانه ({today})\n\nمجموع پیام‌ها: {count}{top_text}",
    )


async def post_init(app):
    commands = [
        BotCommand("start", "شروع کار با بات"),
        BotCommand("help", "راهنمای استفاده از بات"),
        BotCommand("stats", "آمار پیام‌های امروز گروه"),
        BotCommand("panel", "پنل مدیریت (فقط ادمین)"),
    ]
    await app.bot.set_my_commands(commands)


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("panel", panel_command))
    app.add_handler(CallbackQueryHandler(panel_callback, pattern=r"^panel_"))
    app.add_handler(
        MessageHandler(filters.ChatType.GROUPS & filters.ALL, track_message)
    )

    if GROUP_CHAT_ID and app.job_queue:
        app.job_queue.run_daily(
            daily_report,
            time=time(hour=REPORT_HOUR, minute=REPORT_MINUTE, tzinfo=timezone.utc),
            name="daily_group_report",
        )
        print(
            f"✅ گزارش خودکار روزانه ساعت "
            f"{REPORT_HOUR:02d}:{REPORT_MINUTE:02d} UTC تنظیم شد."
        )
    elif not GROUP_CHAT_ID:
        print("ℹ️ GROUP_CHAT_ID تنظیم نشده؛ گزارش روزانه گروه غیرفعال است.")
    else:
        print("⚠️ JobQueue فعال نیست؛ requirements.txt را دوباره نصب کنید.")

    print("🤖 بات در حال اجراست...")
    app.run_polling()


if __name__ == "__main__":
    main()
