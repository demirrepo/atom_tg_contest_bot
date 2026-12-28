import asyncio
import csv
import io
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

START, STOP = "▶️ Konkursni boshlash", "⏹ Konkursni to'xtatish"
TABLE, FILE, SEND = "📊 Ishtirokchilar", "📥 Excel fayl", "📢 Xabar yuborish"


class Broadcast(StatesGroup):
    waiting = State()


def menu():
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=START), KeyboardButton(text=STOP)],
        [KeyboardButton(text=TABLE), KeyboardButton(text=FILE)],
        [KeyboardButton(text=SEND)],
    ])


def inline(*buttons):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data)] for text, data in buttons
    ])


@router.message(CommandStart())
@router.message(Command("admin"))
async def panel(message: Message, state: FSMContext):
    await state.clear()
    await db.save_user(message.from_user)
    contest = await db.last_contest()
    status = contest["status"] if contest else "yo'q"
    await message.answer(f"👑 Admin paneli\nKonkurs holati: {status}", reply_markup=menu())


@router.message(F.text == START)
async def start_contest(message: Message, state: FSMContext):
    await state.clear()
    if await db.start_contest():
        await message.answer("✅ Yangi konkurs boshlandi.")
    else:
        await message.answer("Avvalgi konkurs hali tugamagan. Avval uni to'xtating.")


@router.message(F.text == STOP)
async def ask_stop(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Ishonchingiz komilmi? Uni qayta davom ettirib bo'lmaydi.",
        reply_markup=inline(("Ha, to'xtatish", "stop_yes"), ("Bekor qilish", "cancel")),
    )


@router.callback_query(F.data == "stop_yes")
async def stop(callback: CallbackQuery, bot: Bot):
    await callback.answer()
    contest = await db.last_contest()
    if not contest or contest["status"] == "stopped":
        return await callback.message.edit_text("Faol konkurs yo'q.")

    await db.set_status(contest["id"], "closing")
    await callback.message.edit_text("⏳ Yakuniy tekshiruv ketmoqda...")
    failed = 0
    for user_id in await db.counted_ids(contest["id"]):
        if await sync_point(bot, contest["id"], user_id) is None:
            failed += 1
        await asyncio.sleep(0.1)

    if failed:
        return await callback.message.answer(
            f"⚠️ {failed} kishini tekshirib bo'lmadi. Bot kanallarda admin ekanini tekshiring "
            "va to'xtatish tugmasini yana bosing."
        )

    await db.set_status(contest["id"], "stopped")
    top = (await db.ranking(contest["id"]))[:5]
    lines = []
    for n, row in enumerate((r for r in top if r["score"]), 1):
        who = f"@{row['username']}" if row["username"] else row["phone"] or f"ID {row['user_id']}"
        lines.append(f"{n}. {row['name']} ({who}) — {row['score']}")
    await callback.message.answer(
        "🏁 Konkurs yakunlandi. TOP 5:\n\n" + ("\n".join(lines) or "Ball yo'q.")
    )


@router.message(F.text == TABLE)
async def table(message: Message, state: FSMContext):
    await state.clear()
    contest = await db.last_contest()
    rows = await db.ranking(contest["id"]) if contest else []
    lines = [f"{n:>2} {r['score']:>4}  {r['name'][:20]}" for n, r in enumerate(rows[:30], 1)]
    body = escape("\n".join([" # Ball  Ism"] + lines))
    await message.answer(f"Ishtirokchilar: {len(rows)}\n<pre>{body}</pre>", parse_mode="HTML")


def safe(value):
    """Prevent spreadsheet software from treating a name as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


@router.message(F.text == FILE)
async def export(message: Message, state: FSMContext):
    await state.clear()
    contest = await db.last_contest()
    if not contest:
        return await message.answer("Hali konkurs bo'lmagan.")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["O'rin", "Ism", "Username", "Telefon", "Telegram ID", "Ball"])
    for n, row in enumerate(await db.ranking(contest["id"]), 1):
        writer.writerow([
            n, safe(row["name"]), row["username"] or "", safe(row["phone"]),
            row["user_id"], row["score"],
        ])
    data = out.getvalue().encode("utf-8-sig")
    await message.answer_document(BufferedInputFile(data, filename="konkurs.csv"))


@router.message(F.text == SEND)
async def ask_message(message: Message, state: FSMContext):
    await state.set_state(Broadcast.waiting)
    await message.answer(
        "✍️ Yubormoqchi bo'lgan xabaringizni yuboring.",
        reply_markup=inline(("❌ Bekor qilish", "cancel")),
    )


@router.callback_query(F.data == "cancel")
async def cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Bekor qilindi.")
    await callback.answer()


@router.message(Broadcast.waiting)
async def broadcast(message: Message, state: FSMContext):
    await state.clear()
    status = await message.answer("⏳ Yuborilmoqda...")
    sent = failed = 0
    user_ids = await db.all_user_ids()

    # 20 messages/second is a conservative pace for a normal bot broadcast.
    for user_id in user_ids:
        try:
            await call(message.copy_to, chat_id=user_id)
            sent += 1
        except Exception as exc:
            failed += 1
            # A blocked bot or deleted account is expected; keep a count for the admin.
            if failed <= 5:
                import logging
                logging.getLogger(__name__).info("Broadcast to %s failed: %s", user_id, exc)
        await asyncio.sleep(0.05)

    await status.edit_text(
        f"✅ Xabar yuborish yakunlandi.\nYuborildi: {sent}\nYuborilmadi: {failed}"
    )
