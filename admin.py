import asyncio
import csv
import io
import logging
from html import escape

from aiogram import Router, F, Bot
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message, CallbackQuery, BufferedInputFile,
    InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton,
)

import database as db
from common import call, sync_point
from config import ADMIN_IDS

router = Router()
router.message.filter(F.chat.type == "private", F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))

START = "🚀 Konkursni boshlash"
STOP = "🏁 Konkursni yakunlash"
TABLE = "📊 Ishtirokchilar reytingi"
FILE = "📥 CSV hisobot"
SEND = "📢 E'lon yuborish"

STATUS_LABELS = {
    "active": "🟢 Faol",
    "closing": "🟡 Yakunlanmoqda",
    "stopped": "🏁 Yakunlangan",
    "yo'q": "⚪ Hali boshlanmagan",
}
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉", 4: "4️⃣", 5: "5️⃣"}


class Broadcast(StatesGroup):
    waiting = State()


def menu():
    return ReplyKeyboardMarkup(
        resize_keyboard=True,
        keyboard=[
            [KeyboardButton(text=START), KeyboardButton(text=STOP)],
            [KeyboardButton(text=TABLE), KeyboardButton(text=FILE)],
            [KeyboardButton(text=SEND)],
        ],
    )


def inline(*buttons):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=text, callback_data=data)]
            for text, data in buttons
        ]
    )


def medal(position: int) -> str:
    return MEDALS.get(position, f"{position}.")


def display_name(value) -> str:
    return escape(str(value or "Ishtirokchi"))


@router.message(CommandStart())
@router.message(Command("admin"))
async def panel(message: Message, state: FSMContext):
    await state.clear()
    await db.save_user(message.from_user)
    contest = await db.last_contest()
    raw_status = contest["status"] if contest else "yo'q"
    status = STATUS_LABELS.get(raw_status, escape(str(raw_status)))
    await message.answer(
        "👑 <b>ATOM — ADMIN PANELI</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>Konkurs holati:</b> {status}\n\n"
        "Kerakli amalni quyidagi menyudan tanlang.",
        reply_markup=menu(),
    )


@router.message(F.text == START)
async def start_contest(message: Message, state: FSMContext):
    await state.clear()
    if await db.start_contest():
        await message.answer(
            "🎉 <b>YANGI KONKURS BOSHLANDI!</b>\n\n"
            "✅ Ishtirokchilarni ro'yxatga olish boshlandi.\n"
            "📊 Takliflar va ballar avtomatik hisoblanadi.\n\n"
            "Omad tilaymiz! 🚀"
        )
    else:
        await message.answer(
            "⚠️ <b>Oldingi konkurs hali yakunlanmagan.</b>\n\n"
            "Yangi konkursni boshlashdan oldin amaldagi konkursni yakunlang."
        )


@router.message(F.text == STOP)
async def ask_stop(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🏁 <b>KONKURSNI YAKUNLASH</b>\n\n"
        "Konkursni yakunlashni xohlaysizmi?\n"
        "⚠️ Yakuniy tekshiruvdan so'ng natijalar hisoblanadi va konkursni davom ettirib bo'lmaydi.",
        reply_markup=inline(
            ("✅ Ha, yakunlash", "stop_yes"),
            ("↩️ Bekor qilish", "cancel"),
        ),
    )


@router.callback_query(F.data == "stop_yes")
async def stop(callback: CallbackQuery, bot: Bot):
    await callback.answer()
    contest = await db.last_contest()
    if not contest or contest["status"] == "stopped":
        return await callback.message.edit_text(
            "ℹ️ <b>Faol konkurs mavjud emas.</b>"
        )

    await db.set_status(contest["id"], "closing")
    await callback.message.edit_text(
        "⏳ <b>YAKUNIY TEKSHIRUV</b>\n\n"
        "Ishtirokchilarning kanal a'zoligi qayta tekshirilmoqda.\n"
        "Iltimos, jarayon tugaguncha kuting..."
    )
    failed = 0
    for user_id in await db.counted_ids(contest["id"]):
        if await sync_point(bot, contest["id"], user_id) is None:
            failed += 1
        await asyncio.sleep(0.1)

    if failed:
        return await callback.message.answer(
            f"⚠️ <b>Yakuniy tekshiruv to'liq yakunlanmadi.</b>\n\n"
            f"🔎 Tekshirib bo'linmagan foydalanuvchilar: <b>{failed}</b>\n\n"
            "Bot ikkala kanalda ham administrator ekanini tekshiring, so'ng yakunlash tugmasini yana bosing."
        )

    await db.set_status(contest["id"], "stopped")
    top = (await db.ranking(contest["id"]))[:5]
    lines = []
    for position, row in enumerate((r for r in top if r["score"]), 1):
        who = (
            f"@{row['username']}"
            if row["username"]
            else row["phone"] or f"ID {row['user_id']}"
        )
        lines.append(
            f"{medal(position)} <b>{display_name(row['name'])}</b> — "
            f"<b>{row['score']} ball</b>\n   <code>{escape(str(who))}</code>"
        )
    leaderboard = "\n\n".join(lines) or "Hozircha ball to'plagan ishtirokchilar yo'q."
    await callback.message.answer(
        "🏆 <b>KONKURS YAKUNLANDI!</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "🎖 <b>ENG FAOL 5 ISHTIROKCHI</b>\n\n"
        f"{leaderboard}\n\n"
        "Barcha ishtirokchilarga rahmat! 💙"
    )


@router.message(F.text == TABLE)
async def table(message: Message, state: FSMContext):
    await state.clear()
    contest = await db.last_contest()
    rows = await db.ranking(contest["id"]) if contest else []
    lines = [
        f"{position:>2} {row['score']:>4}  {str(row['name'] or 'Ishtirokchi')[:20]}"
        for position, row in enumerate(rows[:30], 1)
    ]
    body = escape("\n".join([" #  BALL  ISM"] + lines))
    await message.answer(
        "📊 <b>ISHTIROKCHILAR REYTINGI</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Jami ishtirokchilar:</b> {len(rows)}\n\n"
        f"<pre>{body}</pre>\n"
        "ℹ️ Reyting eng ko'p ball to'plagan ishtirokchilar bo'yicha saralangan.",
    )


def safe(value):
    """Prevent spreadsheet software from treating a name as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


@router.message(F.text == FILE)
async def export(message: Message, state: FSMContext):
    await state.clear()
    contest = await db.last_contest()
    if not contest:
        return await message.answer(
            "📭 <b>Eksport qilish uchun ma'lumot topilmadi.</b>\n\nHali konkurs o'tkazilmagan."
        )
    rows = await db.ranking(contest["id"])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["O'rin", "Ism", "Username", "Telefon", "Telegram ID", "Ball"])
    for position, row in enumerate(rows, 1):
        writer.writerow([
            position, safe(row["name"]), row["username"] or "", safe(row["phone"]),
            row["user_id"], row["score"],
        ])
    data = out.getvalue().encode("utf-8-sig")
    await message.answer_document(
        BufferedInputFile(data, filename="atom_konkurs_hisoboti.csv"),
        caption=(
            "📥 <b>ISHTIROKCHILAR HISOBOTI TAYYOR!</b>\n\n"
            f"👥 Jami: <b>{len(rows)} nafar</b>\n"
            "📊 Fayl CSV formatida tayyorlandi."
        ),
    )


@router.message(F.text == SEND)
async def ask_message(message: Message, state: FSMContext):
    await state.set_state(Broadcast.waiting)
    await message.answer(
        "📢 <b>UMUMIY E'LON YUBORISH</b>\n\n"
        "Barcha ro'yxatdan o'tgan foydalanuvchilarga yubormoqchi bo'lgan xabaringizni jo'nating.\n"
        "ℹ️ Matn, rasm yoki boshqa Telegram xabarini yuborishingiz mumkin.",
        reply_markup=inline(("❌ Bekor qilish", "cancel")),
    )


@router.callback_query(F.data == "cancel")
async def cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("↩️ <b>Amal bekor qilindi.</b>")
    await callback.answer("Bekor qilindi")


@router.message(Broadcast.waiting)
async def broadcast(message: Message, state: FSMContext):
    await state.clear()
    user_ids = await db.all_user_ids()
    status = await message.answer(
        "⏳ <b>E'lon yuborilmoqda...</b>\n\n"
        f"👥 Qabul qiluvchilar: <b>{len(user_ids)}</b>\n"
        "Iltimos, jarayon tugaguncha kuting."
    )
    sent = failed = 0

    # 20 messages/second is a conservative pace for a normal bot broadcast.
    for user_id in user_ids:
        try:
            await call(message.copy_to, chat_id=user_id)
            sent += 1
        except Exception as exc:
            failed += 1
            # A blocked bot or deleted account is expected; keep a count for the admin.
            if failed <= 5:
                logging.getLogger(__name__).info(
                    "Broadcast to %s failed: %s", user_id, exc
                )
        await asyncio.sleep(0.05)

    await status.edit_text(
        "✅ <b>E'LON YUBORISH YAKUNLANDI</b>\n\n"
        f"📬 Muvaffaqiyatli yetkazildi: <b>{sent}</b>\n"
        f"⚠️ Yetkazilmadi: <b>{failed}</b>\n\n"
        "Hisobot yakunlandi."
    )
