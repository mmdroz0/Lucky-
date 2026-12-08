import sqlite3
import asyncio
from datetime import datetime, time
from functools import wraps
from telegram import (
    Update,
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ChatMemberStatus,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ============ تنظیمات ============
BOT_TOKEN = "1780244757:DmUu2OKtW1cE31E1KBVVkTpN5vmXfGoZqQP"
GROUP_CHAT_ID = -1001234567890   # آیدی عددی گروه خودت رو اینجا بذار
REPORT_HOUR = 20
REPORT_MINUTE = 59
# =================================

# --- دیتابیس ---
conn = sqlite3.connect("group_stats.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER,
        user_id INTEGER,
        username TEXT,
        message_date TEXT
    )
""")
conn.commit()


def admin_only(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_chat.type == "private":
            return await func(update, context)
        member = await context.bot.get_chat_member(
            chat_id=update.effective_chat.id,
            user_id=update.effective_user.id,
        )
        if member.status not in [ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER]:
            await update.effective_message.reply_text(
                "⛔️ فقط ادمین‌های گروه می‌توانند از این دستور استفاده کنند."
            )
            return
        return await func(update, context)
    return wrapper


async def track_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if msg and msg.date:
        cursor.execute(
            "INSERT INTO messages (chat_id, user_id, username, message_date) VALUES (?, ?, ?, ?)",
            (msg.chat_id, msg.from_user.id, msg.from_user.username, msg.date.isoformat()),
        )
        conn.commit()


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 سلام!\n\n"
        "من بات آمارگیر گروه هستم.\n"
        "/stats — آمار پیام‌های امروز\n"
        "/panel — پنل مدیریت (فقط ادمین)\n"
        "/help — راهنما"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 راهنما:\n"
        "• /stats — آمار پیام‌های امروز گروه\n"
        "• /panel — پنل مدیریت (فقط ادمین‌ها)\n"
        "• /help — همین پیام"
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    today = datetime.utcnow().date().isoformat()
    cursor.execute(
        "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND message_date LIKE ?",
        (chat_id, f"{today}%"),
    )
    count = cursor.fetchone()[0]
    await update.message.reply_text(f"📊 آمار پیام‌های امروز (UTC): {count} پیام")


@admin_only
async def panel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📊 آمار پیام‌های امروز", callback_data="panel_stats_today")],
        [InlineKeyboardButton("📈 آمار کل گروه", callback_data="panel_stats_total")],
        [InlineKeyboardButton("🏆 فعال‌ترین کاربران امروز", callback_data="panel_top_today")],
        [InlineKeyboardButton("⚙️ تنظیمات (به‌زودی)", callback_data="panel_settings")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "🛠 *پنل مدیریت بات*\n\nلطفاً یک گزینه را انتخاب کنید:",
        reply_markup=reply_markup,
        parse_mode="Markdown",
    )


async def panel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    chat_id = query.message.chat_id
    today = datetime.utcnow().date().isoformat()

    if query.data == "panel_stats_today":
        cursor.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND message_date LIKE ?",
            (chat_id, f"{today}%"),
        )
        count = cursor.fetchone()[0]
        await query.edit_message_text(f"📊 آمار پیام‌های امروز: {count} پیام")

    elif query.data == "panel_stats_total":
        cursor.execute("SELECT COUNT(*) FROM messages WHERE chat_id = ?", (chat_id,))
        count = cursor.fetchone()[0]
        await query.edit_message_text(f"📈 مجموع پیام‌های ثبت‌شده: {count} پیام")

    elif query.data == "panel_top_today":
        cursor.execute(
            "SELECT username, COUNT(*) as cnt FROM messages "
            "WHERE chat_id = ? AND message_date LIKE ? "
            "GROUP BY username ORDER BY cnt DESC LIMIT 10",
            (chat_id, f"{today}%"),
        )
        rows = cursor.fetchall()
        if not rows:
            await query.edit_message_text("امروز هنوز پیامی ثبت نشده است.")
        else:
            text = "🏆 فعال‌ترین کاربران امروز:\n\n"
            for i, (username, cnt) in enumerate(rows, 1):
                name = f"@{username}" if username else "ناشناس"
                text += f"{i}. {name} — {cnt} پیام\n"
            await query.edit_message_text(text)

    elif query.data == "panel_settings":
        await query.edit_message_text("⚙️ بخش تنظیمات هنوز پیاده‌سازی نشده است.")


async def daily_report(context: ContextTypes.DEFAULT_TYPE):
    today = datetime.utcnow().date().isoformat()
    cursor.execute(
        "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND message_date LIKE ?",
        (GROUP_CHAT_ID, f"{today}%"),
    )
    count = cursor.fetchone()[0]

    cursor.execute(
        "SELECT username, COUNT(*) as cnt FROM messages "
        "WHERE chat_id = ? AND message_date LIKE ? "
        "GROUP BY username ORDER BY cnt DESC LIMIT 5",
        (GROUP_CHAT_ID, f"{today}%"),
    )
    top_users = cursor.fetchall()

    top_text = ""
    if top_users:
        top_text = "\n\n🏆 فعال‌ترین‌ها:\n" + "\n".join(
            [f"• @{u or 'ناشناس'}: {c} پیام" for u, c in top_users]
        )

    await context.bot.send_message(
        chat_id=GROUP_CHAT_ID,
        text=f"📈 گزارش روزانه ({today})\n\nمجموع پیام‌ها: {count}{top_text}",
    )


async def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("panel", panel_command))
    app.add_handler(CallbackQueryHandler(panel_callback, pattern="^panel_"))
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.ALL, track_message))

    commands = [
        BotCommand("start", "شروع کار با بات"),
        BotCommand("help", "راهنمای استفاده از بات"),
        BotCommand("stats", "آمار پیام‌های امروز گروه"),
        BotCommand("panel", "پنل مدیریت (فقط ادمین)"),
    ]
    await app.bot.set_my_commands(commands)

    job_queue = app.job_queue
    if job_queue:
        job_queue.run_daily(
            daily_report,
            time=time(hour=REPORT_HOUR, minute=REPORT_MINUTE),
            name="daily_group_report",
        )
        print(f"✅ گزارش خودکار روزانه ساعت {REPORT_HOUR}:{REPORT_MINUTE:02d} UTC تنظیم شد.")
    else:
        print("⚠️ JobQueue فعال نیست. با [job-queue] نصب کن.")

    print("🤖 بات در حال اجراست...")
    await app.run_polling()


if __name__ == "__main__":
    asyncio.run(main())