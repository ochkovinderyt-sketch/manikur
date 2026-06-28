"""
Telegram-бот для мастера маникюра.
Библиотека: python-telegram-bot 20.x

Запуск:
    pip install python-telegram-bot==20.7 aiosqlite apscheduler
    python bot.py
"""

import asyncio
import html
import logging
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import aiosqlite
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram import (
    Bot,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

# ─────────────────────────────────────────────────────────────────────────────
# НАСТРОЙКИ
# ─────────────────────────────────────────────────────────────────────────────

BOT_TOKEN      = Bot(token="8980554317:AAG3UwFZTmsHkwCkyE8OPundsWGZuZYxOfg", base_url='tg://proxy?server=mc-ssh.t-proxyru.info.&port=25565&secret=7hBEYoISSb16xRkTAiDCXQljZG4ueWVrdGFuZXQuY29t')
ADMIN_ID       = 8271576282          # ваш Telegram ID (узнать у @userinfobot)
TIMEZONE       = ZoneInfo("Europe/Moscow")

STUDIO_NAME    = "Nail Studio by Alina"
STUDIO_ADDRESS = "г. Москва, ул. Цветочная, д. 12, офис 34"
STUDIO_MAP_URL = "https://yandex.ru/maps/org/gosudarstvenny_ermitazh/1057721048/?ll=30.314583%2C59.939868&z=15"   # замените на реальную ссылку

# Прокси — заполните если Telegram недоступен напрямую (актуально для РФ-серверов).
# Форматы: "socks5://user:pass@host:port" или "http://host:port" или "" чтобы отключить.
PROXY_URL      = ""


WORK_HOURS = ["09:00", "11:00", "13:00", "15:00", "17:00", "19:00"]
CALENDAR_DAYS = 14

PRICE_LIST = [
    ("💅", "Маникюр классический",       "от 1 500 руб."),
    ("✨", "Маникюр + гель-лак",          "от 2 500 руб."),
    ("🌸", "Педикюр классический",        "от 2 000 руб."),
    ("🦋", "Педикюр + покрытие",          "от 3 000 руб."),
    ("💎", "Наращивание ногтей",          "от 3 500 руб."),
    ("🎨", "Дизайн (за палец)",           "от 100 руб."),
    ("🌟", "Комплекс маникюр+педикюр",   "от 4 000 руб."),
]

# file_id фотографий портфолио. Оставьте пустым если фото нет.
PORTFOLIO = [
    # "AgACAgIAAxkB...",
]

DB_PATH = "manicure.db"

# ─────────────────────────────────────────────────────────────────────────────
# ЛОГИРОВАНИЕ
# ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# УТИЛИТЫ
# ─────────────────────────────────────────────────────────────────────────────

def e(text) -> str:
    """Экранирует HTML-спецсимволы в пользовательских данных."""
    return html.escape(str(text or ""))

# ─────────────────────────────────────────────────────────────────────────────
# БАЗА ДАННЫХ
# ─────────────────────────────────────────────────────────────────────────────

def init_db() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS bookings (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            username     TEXT,
            full_name    TEXT,
            date         TEXT NOT NULL,
            time         TEXT NOT NULL,
            created_at   TEXT NOT NULL DEFAULT (datetime('now')),
            notified_24  INTEGER DEFAULT 0,
            notified_10  INTEGER DEFAULT 0,
            notified_3   INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        INSERT OR IGNORE INTO settings (key, value) VALUES ('test_mode', '0');
    """)
    con.commit()
    con.close()


async def db_get_booked(target_date: str) -> list:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT time FROM bookings WHERE date=?", (target_date,))
        rows = await cur.fetchall()
    return [r[0] for r in rows]


async def db_create_booking(user_id, username, full_name, bdate, btime) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO bookings (user_id,username,full_name,date,time) VALUES (?,?,?,?,?)",
            (user_id, username, full_name, bdate, btime),
        )
        await db.commit()
        return cur.lastrowid


async def db_user_bookings(user_id: int) -> list:
    today = date.today().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM bookings WHERE user_id=? AND date>=? ORDER BY date,time",
            (user_id, today),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def db_delete_booking(booking_id: int, user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "DELETE FROM bookings WHERE id=? AND user_id=?", (booking_id, user_id)
        )
        await db.commit()
        return cur.rowcount > 0


async def db_bookings_for_date(target_date: str) -> list:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM bookings WHERE date=? ORDER BY time", (target_date,)
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def db_all_bookings() -> list:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM bookings ORDER BY date,time")
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def db_upcoming_for_reminders() -> list:
    now = datetime.now(TIMEZONE).replace(tzinfo=None)
    end = now + timedelta(hours=25)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM bookings WHERE datetime(date||' '||time) BETWEEN ? AND ?",
            (now.strftime("%Y-%m-%d %H:%M"), end.strftime("%Y-%m-%d %H:%M")),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def db_mark_reminded(booking_id: int, rtype: str) -> None:
    col = {"24": "notified_24", "10": "notified_10", "3": "notified_3"}.get(rtype)
    if col:
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(f"UPDATE bookings SET {col}=1 WHERE id=?", (booking_id,))
            await db.commit()


async def db_get_test_mode() -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT value FROM settings WHERE key='test_mode'")
        row = await cur.fetchone()
    return row[0] == "1" if row else False


async def db_set_test_mode(val: bool) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings (key,value) VALUES ('test_mode',?)",
            ("1" if val else "0",),
        )
        await db.commit()

# ─────────────────────────────────────────────────────────────────────────────
# ФОРМАТИРОВАНИЕ ДАТ
# ─────────────────────────────────────────────────────────────────────────────

MONTHS_RU = {
    1:"января",2:"февраля",3:"марта",4:"апреля",5:"мая",6:"июня",
    7:"июля",8:"августа",9:"сентября",10:"октября",11:"ноября",12:"декабря",
}
DAYS_RU = ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]

def fmt_date(d: date) -> str:
    return f"{DAYS_RU[d.weekday()]} {d.day} {MONTHS_RU[d.month]} {d.year}"

# ─────────────────────────────────────────────────────────────────────────────
# КЛАВИАТУРЫ
# ─────────────────────────────────────────────────────────────────────────────

def kb_main() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Записаться",        callback_data="book")],
        [InlineKeyboardButton("🖼 Портфолио и Цены",  callback_data="portfolio_menu")],
        [InlineKeyboardButton("💬 Отзыв / Связаться", callback_data="feedback_menu")],
        [InlineKeyboardButton("📋 Мои записи",        callback_data="my_bookings")],
    ])


def kb_calendar(offset: int = 0) -> InlineKeyboardMarkup:
    today = date.today()
    rows = []
    for i in range(offset, min(offset + 7, CALENDAR_DAYS)):
        d = today + timedelta(days=i)
        if i == 0:
            label = f"🗓 Сегодня {d.strftime('%d.%m')}"
        elif i == 1:
            label = f"🌅 Завтра {d.strftime('%d.%m')}"
        else:
            label = f"{DAYS_RU[d.weekday()]}, {d.day} {MONTHS_RU[d.month]}"
        rows.append([InlineKeyboardButton(label, callback_data=f"date:{d.isoformat()}")])
    nav = []
    if offset > 0:
        nav.append(InlineKeyboardButton("◀️ Назад", callback_data=f"calpage:{offset-7}"))
    if offset + 7 < CALENDAR_DAYS:
        nav.append(InlineKeyboardButton("Далее ▶️", callback_data=f"calpage:{offset+7}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("🏠 Меню", callback_data="main")])
    return InlineKeyboardMarkup(rows)


def kb_slots(bdate: str, booked: list) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for slot in WORK_HOURS:
        if slot in booked:
            btn = InlineKeyboardButton(f"❌ {slot}", callback_data="taken")
        else:
            btn = InlineKeyboardButton(f"✅ {slot}", callback_data=f"time:{bdate}:{slot}")
        row.append(btn)
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([
        InlineKeyboardButton("◀️ Другой день", callback_data="book"),
        InlineKeyboardButton("🏠 Меню", callback_data="main"),
    ])
    return InlineKeyboardMarkup(rows)


def kb_confirm(bdate: str, btime: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Подтвердить", callback_data=f"confirm:{bdate}:{btime}")],
        [InlineKeyboardButton("◀️ Изменить",   callback_data=f"date:{bdate}")],
        [InlineKeyboardButton("🏠 Меню",       callback_data="main")],
    ])


def kb_portfolio_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 Прайс-лист", callback_data="prices")],
        [InlineKeyboardButton("📸 Портфолио",  callback_data="photo:0")],
        [InlineKeyboardButton("🏠 Меню",       callback_data="main")],
    ])


def kb_photo_nav(index: int) -> InlineKeyboardMarkup:
    total = len(PORTFOLIO)
    row = []
    if index > 0:
        row.append(InlineKeyboardButton("◀️", callback_data=f"photo:{index-1}"))
    row.append(InlineKeyboardButton(f"📸 {index+1}/{total}", callback_data="noop"))
    if index < total - 1:
        row.append(InlineKeyboardButton("▶️", callback_data=f"photo:{index+1}"))
    return InlineKeyboardMarkup([
        row,
        [InlineKeyboardButton("◀️ Портфолио", callback_data="portfolio_menu"),
         InlineKeyboardButton("🏠 Меню",      callback_data="main")],
    ])


def kb_feedback() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Написать",       callback_data="fb_text")],
        [InlineKeyboardButton("📸 Отправить фото", callback_data="fb_photo")],
        [InlineKeyboardButton("🏠 Меню",           callback_data="main")],
    ])


def kb_cancel() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="main")]])


def kb_my_bookings(bookings: list) -> InlineKeyboardMarkup:
    rows = []
    for b in bookings:
        rows.append([InlineKeyboardButton(
            f"🗑 {b['date']} в {b['time']}",
            callback_data=f"ask_cancel:{b['id']}"
        )])
    rows.append([
        InlineKeyboardButton("📅 Записаться", callback_data="book"),
        InlineKeyboardButton("🏠 Меню",       callback_data="main"),
    ])
    return InlineKeyboardMarkup(rows)


def kb_confirm_cancel(booking_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Да, отменить", callback_data=f"do_cancel:{booking_id}"),
        InlineKeyboardButton("❌ Оставить",     callback_data="my_bookings"),
    ]])


def kb_admin(test_mode: bool) -> InlineKeyboardMarkup:
    mode_label = "🔴 Тест-режим: ВКЛ" if test_mode else "🟢 Тест-режим: ВЫКЛ"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 Сегодня",    callback_data="adm_today"),
         InlineKeyboardButton("📆 Завтра",     callback_data="adm_tomorrow")],
        [InlineKeyboardButton("📊 Все записи", callback_data="adm_all")],
        [InlineKeyboardButton(mode_label,      callback_data="adm_toggle")],
        [InlineKeyboardButton("🏠 Меню",       callback_data="main")],
    ])


def kb_admin_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад в админку", callback_data="admin")]])

# ─────────────────────────────────────────────────────────────────────────────
# СОСТОЯНИЯ РАЗГОВОРА
# ─────────────────────────────────────────────────────────────────────────────

WAIT_FB_TEXT  = 1
WAIT_FB_PHOTO = 2

# ─────────────────────────────────────────────────────────────────────────────
# ХЭНДЛЕРЫ
# ─────────────────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    name = e(update.effective_user.first_name or "Гость")
    studio = e(STUDIO_NAME)
    address = e(STUDIO_ADDRESS)
    map_url = STUDIO_MAP_URL  # URL не экранируем, он идёт в href

    text = (
        f"👋 Привет, <b>{name}</b>!\n\n"
        f"Добро пожаловать в <b>{studio}</b> 💅\n\n"
        "📅 Записаться на удобное время\n"
        "🖼 Посмотреть портфолио и цены\n"
        "💬 Связаться с мастером\n"
        "📋 Управлять своими записями\n\n"
        f"📍 <b>Адрес:</b> {address}\n"
        f'🗺 <a href="{map_url}">Открыть на карте</a>'
    )
    await update.message.reply_text(
        text,
        reply_markup=kb_main(),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def cb_main(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "🏠 <b>Главное меню</b>\n\nВыбери раздел 👇",
        reply_markup=kb_main(),
        parse_mode=ParseMode.HTML,
    )


async def cmd_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🏠 <b>Главное меню</b>",
        reply_markup=kb_main(),
        parse_mode=ParseMode.HTML,
    )


# ── Запись ───────────────────────────────────────────────────────────────────

async def cb_book(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "📅 <b>Выбери дату</b>",
        reply_markup=kb_calendar(),
        parse_mode=ParseMode.HTML,
    )


async def cb_calpage(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    offset = int(q.data.split(":")[1])
    await q.edit_message_reply_markup(reply_markup=kb_calendar(offset))


async def cb_pick_date(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    bdate = q.data.split(":")[1]
    booked = await db_get_booked(bdate)
    d = date.fromisoformat(bdate)
    await q.edit_message_text(
        f"🗓 <b>{e(fmt_date(d))}</b>\n\n⏰ Выбери время:\n✅ свободно  ❌ занято",
        reply_markup=kb_slots(bdate, booked),
        parse_mode=ParseMode.HTML,
    )


async def cb_taken(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer("❌ Этот слот занят, выбери другое время.", show_alert=True)


async def cb_pick_time(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    parts = q.data.split(":")
    bdate, btime = parts[1], parts[2]
    booked = await db_get_booked(bdate)
    if btime in booked:
        await q.answer("Этот слот только что заняли!", show_alert=True)
        await q.edit_message_reply_markup(reply_markup=kb_slots(bdate, booked))
        return
    await q.answer()
    d = date.fromisoformat(bdate)
    await q.edit_message_text(
        f"📋 <b>Подтверди запись</b>\n\n"
        f"🗓 <b>Дата:</b> {e(fmt_date(d))}\n"
        f"⏰ <b>Время:</b> {e(btime)}\n"
        f"📍 <b>Адрес:</b> {e(STUDIO_ADDRESS)}",
        reply_markup=kb_confirm(bdate, btime),
        parse_mode=ParseMode.HTML,
    )


async def cb_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    parts = q.data.split(":")
    bdate, btime = parts[1], parts[2]
    booked = await db_get_booked(bdate)
    if btime in booked:
        await q.answer("Слот заняли прямо сейчас!", show_alert=True)
        await q.edit_message_reply_markup(reply_markup=kb_slots(bdate, booked))
        return
    u = q.from_user
    await db_create_booking(u.id, u.username, u.full_name, bdate, btime)
    await q.answer("Записано!")
    d = date.fromisoformat(bdate)
    await q.edit_message_text(
        f"🎉 <b>Запись создана!</b>\n\n"
        f"🗓 {e(fmt_date(d))}\n"
        f"⏰ {e(btime)}\n"
        f"📍 {e(STUDIO_ADDRESS)}\n"
        f'🗺 <a href="{STUDIO_MAP_URL}">Открыть на карте</a>\n\n'
        "Я напомню за 24 ч, 10 ч и 3 ч до записи.\n"
        "Отменить — в разделе 📋 <b>Мои записи</b>.",
        reply_markup=kb_main(),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


# ── Мои записи ───────────────────────────────────────────────────────────────

async def cb_my_bookings(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    bookings = await db_user_bookings(q.from_user.id)
    if not bookings:
        await q.edit_message_text(
            "📋 <b>Мои записи</b>\n\nУ тебя нет активных записей.",
            reply_markup=kb_main(),
            parse_mode=ParseMode.HTML,
        )
        return
    lines = ["📋 <b>Мои записи</b>\n", "Нажми на запись, чтобы <b>отменить</b> её:\n"]
    for b in bookings:
        lines.append(f"• {e(b['date'])} в {e(b['time'])}")
    await q.edit_message_text(
        "\n".join(lines),
        reply_markup=kb_my_bookings(bookings),
        parse_mode=ParseMode.HTML,
    )


async def cb_ask_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    booking_id = int(q.data.split(":")[1])
    bookings = await db_user_bookings(q.from_user.id)
    target = next((b for b in bookings if b["id"] == booking_id), None)
    if not target:
        await q.answer("Запись не найдена.", show_alert=True)
        return
    await q.edit_message_text(
        f"Отменить запись?\n\n🗓 {e(target['date'])} в {e(target['time'])}",
        reply_markup=kb_confirm_cancel(booking_id),
        parse_mode=ParseMode.HTML,
    )


async def cb_do_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    booking_id = int(q.data.split(":")[1])
    ok = await db_delete_booking(booking_id, q.from_user.id)
    await q.answer("Запись отменена." if ok else "Не удалось отменить.")
    await q.edit_message_text(
        "✅ Запись отменена.\n\nЗапишись снова в удобное время 💅",
        reply_markup=kb_main(),
        parse_mode=ParseMode.HTML,
    )


# ── Портфолио и цены ─────────────────────────────────────────────────────────

async def cb_portfolio_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "🖼 <b>Портфолио и Цены</b>\n\nВыбери раздел 👇",
        reply_markup=kb_portfolio_menu(),
        parse_mode=ParseMode.HTML,
    )


async def cb_prices(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    lines = ["💰 <b>Прайс-лист</b>\n"]
    for emoji, name, price in PRICE_LIST:
        lines.append(f"{emoji} {e(name)} — <b>{e(price)}</b>")
    lines.append("\n📅 Запишись прямо сейчас!")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Записаться",  callback_data="book")],
        [InlineKeyboardButton("◀️ Назад",       callback_data="portfolio_menu")],
        [InlineKeyboardButton("🏠 Меню",        callback_data="main")],
    ])
    await q.edit_message_text(
        "\n".join(lines),
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


async def cb_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    if not PORTFOLIO:
        await q.answer("Фото портфолио ещё не добавлены.", show_alert=True)
        return
    index = int(q.data.split(":")[1])
    index = max(0, min(index, len(PORTFOLIO) - 1))
    caption = f"📸 <b>Работа {index+1} из {len(PORTFOLIO)}</b>"
    try:
        if q.message.photo:
            await q.edit_message_media(
                InputMediaPhoto(media=PORTFOLIO[index], caption=caption, parse_mode=ParseMode.HTML),
                reply_markup=kb_photo_nav(index),
            )
        else:
            await q.message.delete()
            await ctx.bot.send_photo(
                q.message.chat_id,
                PORTFOLIO[index],
                caption=caption,
                reply_markup=kb_photo_nav(index),
                parse_mode=ParseMode.HTML,
            )
    except Exception as err:
        log.warning(f"Ошибка показа фото: {err}")
        await q.edit_message_text(
            f"Фото {index+1} недоступно. Проверьте file_id в настройках.",
            reply_markup=kb_photo_nav(index),
        )


# ── Обратная связь ───────────────────────────────────────────────────────────

async def cb_feedback_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "💬 <b>Обратная связь</b>\n\nНапиши сообщение или отправь фото:",
        reply_markup=kb_feedback(),
        parse_mode=ParseMode.HTML,
    )


async def cb_fb_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "✍️ Напиши своё сообщение — я перешлю мастеру:",
        reply_markup=kb_cancel(),
    )
    return WAIT_FB_TEXT


async def cb_fb_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "📸 Отправь фотографию (можно с подписью):",
        reply_markup=kb_cancel(),
    )
    return WAIT_FB_PHOTO


async def handle_fb_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    u = update.effective_user
    await ctx.bot.send_message(
        ADMIN_ID,
        f"📩 <b>Сообщение от клиента</b>\n\n"
        f"👤 {e(u.full_name)}\n"
        f"ID: <code>{u.id}</code>\n"
        f"@{e(u.username or '—')}\n\n"
        f"💬 {e(update.message.text)}",
        parse_mode=ParseMode.HTML,
    )
    await update.message.reply_text(
        "✅ Сообщение отправлено! Отвечу в ближайшее время 💌",
        reply_markup=kb_main(),
    )
    return ConversationHandler.END


async def handle_fb_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    u = update.effective_user
    caption_text = update.message.caption or "—"
    await ctx.bot.send_photo(
        ADMIN_ID,
        photo=update.message.photo[-1].file_id,
        caption=(
            f"📸 <b>Фото от клиента</b>\n\n"
            f"👤 {e(u.full_name)}\n"
            f"ID: <code>{u.id}</code>\n"
            f"@{e(u.username or '—')}\n\n"
            f"💬 {e(caption_text)}"
        ),
        parse_mode=ParseMode.HTML,
    )
    await update.message.reply_text(
        "✅ Фото отправлено! Отвечу в ближайшее время 💌",
        reply_markup=kb_main(),
    )
    return ConversationHandler.END


async def handle_admin_reply(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Админ делает reply на тикет — ответ летит клиенту."""
    msg = update.message
    if not msg or not msg.reply_to_message:
        return
    if msg.from_user.id != ADMIN_ID:
        return

    original = msg.reply_to_message.caption or msg.reply_to_message.text or ""
    client_id = None
    for line in original.splitlines():
        if "ID:" in line:
            for part in line.split():
                clean = part.strip()
                if clean.isdigit():
                    client_id = int(clean)
                    break
        if client_id:
            break

    if not client_id:
        await msg.reply_text("Не нашёл ID клиента в тикете.")
        return

    try:
        if msg.photo:
            await ctx.bot.send_photo(
                client_id,
                msg.photo[-1].file_id,
                caption=f"💌 <b>Ответ от мастера</b>\n\n{e(msg.caption or '')}",
                parse_mode=ParseMode.HTML,
            )
        else:
            await ctx.bot.send_message(
                client_id,
                f"💌 <b>Ответ от мастера</b>\n\n{e(msg.text or '')}",
                parse_mode=ParseMode.HTML,
            )
        await msg.reply_text("✅ Ответ доставлен клиенту!")
    except Exception as err:
        await msg.reply_text(f"Ошибка отправки: {err}")


# ── Администратор ─────────────────────────────────────────────────────────────

async def can_use_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID or await db_get_test_mode()


async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not await can_use_admin(update.effective_user.id):
        await update.message.reply_text("Нет доступа.")
        return
    test = await db_get_test_mode()
    await update.message.reply_text(
        "🛠 <b>Панель администратора</b>",
        reply_markup=kb_admin(test),
        parse_mode=ParseMode.HTML,
    )


async def cb_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not await can_use_admin(q.from_user.id):
        await q.answer("Нет доступа.", show_alert=True)
        return
    await q.answer()
    test = await db_get_test_mode()
    await q.edit_message_text(
        "🛠 <b>Панель администратора</b>",
        reply_markup=kb_admin(test),
        parse_mode=ParseMode.HTML,
    )


async def cb_adm_toggle(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if q.from_user.id != ADMIN_ID:
        await q.answer("Только главный администратор.", show_alert=True)
        return
    current = await db_get_test_mode()
    await db_set_test_mode(not current)
    await q.answer("Тест-режим " + ("включён" if not current else "выключен"))
    test = await db_get_test_mode()
    await q.edit_message_reply_markup(reply_markup=kb_admin(test))


def _fmt_row(b: dict) -> str:
    uname = f"@{e(b['username'])}" if b["username"] else "—"
    return f"  {e(b['time'])} — {e(b['full_name'] or 'Без имени')} ({uname}, {b['user_id']})"


async def cb_adm_today(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not await can_use_admin(q.from_user.id):
        await q.answer("Нет доступа.", show_alert=True)
        return
    await q.answer()
    today = date.today().isoformat()
    rows = await db_bookings_for_date(today)
    text = (
        f"📋 <b>Сегодня ({today})</b>\n\n🌙 Записей нет."
        if not rows
        else "📋 <b>Сегодня ({})</b>\n\n{}".format(today, "\n".join(_fmt_row(b) for b in rows))
    )
    await q.edit_message_text(text, reply_markup=kb_admin_back(), parse_mode=ParseMode.HTML)


async def cb_adm_tomorrow(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not await can_use_admin(q.from_user.id):
        await q.answer("Нет доступа.", show_alert=True)
        return
    await q.answer()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    rows = await db_bookings_for_date(tomorrow)
    text = (
        f"📆 <b>Завтра ({tomorrow})</b>\n\n🌙 Записей нет."
        if not rows
        else "📆 <b>Завтра ({})</b>\n\n{}".format(tomorrow, "\n".join(_fmt_row(b) for b in rows))
    )
    await q.edit_message_text(text, reply_markup=kb_admin_back(), parse_mode=ParseMode.HTML)


async def cb_adm_all(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not await can_use_admin(q.from_user.id):
        await q.answer("Нет доступа.", show_alert=True)
        return
    await q.answer()
    all_rows = await db_all_bookings()
    if not all_rows:
        await q.edit_message_text(
            "📊 <b>Все записи</b>\n\n🌙 Записей нет.",
            reply_markup=kb_admin_back(),
            parse_mode=ParseMode.HTML,
        )
        return
    by_date: dict = {}
    for b in all_rows:
        by_date.setdefault(b["date"], []).append(b)
    lines = ["📊 <b>Все записи</b>"]
    for d in sorted(by_date):
        lines.append(f"\n🗓 <b>{e(d)}</b>")
        lines += [_fmt_row(b) for b in by_date[d]]
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3990] + "\n…"
    await q.edit_message_text(text, reply_markup=kb_admin_back(), parse_mode=ParseMode.HTML)


async def cb_noop(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer()

# ─────────────────────────────────────────────────────────────────────────────
# ПЛАНИРОВЩИК НАПОМИНАНИЙ
# ─────────────────────────────────────────────────────────────────────────────

REMINDER_WINDOWS = {
    "24": (23 * 60, 25 * 60),
    "10": (9 * 60,  11 * 60),
    "3":  (2 * 60,  4 * 60),
}
REMINDER_TEXTS = {
    "24": "Напоминание!\n\nЗавтра у тебя запись:\n{date} в {time}\n\nАдрес: {addr}",
    "10": "Запись через примерно 10 часов:\n{date} в {time}\n\nАдрес: {addr}",
    "3":  "Скоро твоя запись!\n{date} в {time}\n\nАдрес: {addr}\n\nВыезжай!",
}


async def send_reminders(bot: Bot) -> None:
    try:
        bookings = await db_upcoming_for_reminders()
    except Exception as err:
        log.error(f"Ошибка получения записей: {err}")
        return

    now = datetime.now(TIMEZONE).replace(tzinfo=None)
    for b in bookings:
        try:
            dt = datetime.strptime(f"{b['date']} {b['time']}", "%Y-%m-%d %H:%M")
            mins = (dt - now).total_seconds() / 60
            for rtype, (lo, hi) in REMINDER_WINDOWS.items():
                if not (lo <= mins <= hi):
                    continue
                if b.get(f"notified_{rtype}"):
                    continue
                text = REMINDER_TEXTS[rtype].format(
                    date=b["date"], time=b["time"], addr=STUDIO_ADDRESS
                )
                await bot.send_message(b["user_id"], text)
                await db_mark_reminded(b["id"], rtype)
                log.info(f"Напоминание [{rtype}ч] отправлено user {b['user_id']}")
        except Exception as err:
            log.error(f"Ошибка напоминания #{b.get('id')}: {err}")

# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    init_db()

    builder = Application.builder().token(BOT_TOKEN)
    if PROXY_URL:
        from telegram.request import HTTPXRequest
        builder = builder.request(HTTPXRequest(proxy=PROXY_URL))
    app = builder.build()

    # ConversationHandler для обратной связи
    conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(cb_fb_text,  pattern="^fb_text$"),
            CallbackQueryHandler(cb_fb_photo, pattern="^fb_photo$"),
        ],
        states={
            WAIT_FB_TEXT:  [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_fb_text)],
            WAIT_FB_PHOTO: [MessageHandler(filters.PHOTO, handle_fb_photo)],
        },
        fallbacks=[CallbackQueryHandler(cb_main, pattern="^main$")],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("menu",  cmd_menu))
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(conv)

    # Ответ админа на тикет
    app.add_handler(MessageHandler(
        filters.REPLY & filters.Chat(ADMIN_ID) & (filters.TEXT | filters.PHOTO),
        handle_admin_reply,
    ))

    # Все callback-кнопки
    for pattern, handler in [
        ("^main$",           cb_main),
        ("^book$",           cb_book),
        ("^calpage:",        cb_calpage),
        ("^date:",           cb_pick_date),
        ("^taken$",          cb_taken),
        ("^time:",           cb_pick_time),
        ("^confirm:",        cb_confirm),
        ("^my_bookings$",    cb_my_bookings),
        ("^ask_cancel:",     cb_ask_cancel),
        ("^do_cancel:",      cb_do_cancel),
        ("^portfolio_menu$", cb_portfolio_menu),
        ("^prices$",         cb_prices),
        ("^photo:",          cb_photo),
        ("^feedback_menu$",  cb_feedback_menu),
        ("^admin$",          cb_admin),
        ("^adm_toggle$",     cb_adm_toggle),
        ("^adm_today$",      cb_adm_today),
        ("^adm_tomorrow$",   cb_adm_tomorrow),
        ("^adm_all$",        cb_adm_all),
        ("^noop$",           cb_noop),
    ]:
        app.add_handler(CallbackQueryHandler(handler, pattern=pattern))

    # Планировщик напоминаний
    scheduler = AsyncIOScheduler(timezone=TIMEZONE)
    scheduler.add_job(
        send_reminders,
        trigger="interval",
        minutes=15,
        args=[app.bot],
        id="reminders",
        replace_existing=True,
    )
    scheduler.start()

    log.info("Бот запущен")
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
