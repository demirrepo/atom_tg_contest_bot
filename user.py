from html import escape

from aiogram import Router, F, Bot
from aiogram.filters import CommandStart, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    Message, CallbackQuery, ChatMemberUpdated,
    InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton,
)

import database as db
from common import memberships, sync_point
from config import CHANNELS

router = Router()
router.message.filter(F.chat.type == "private")

LINK_BTN = "🔗 Havolam va balim"
TOP_BTN = "🏆 Top 10"


def menu():
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=LINK_BTN), KeyboardButton(text=TOP_BTN)]
    ])


def sub_keyboard():
    rows = [[InlineKeyboardButton(text=f"📢 {n} - Kanal", url=url)]
            for n, (_, url) in enumerate(CHANNELS, 1)]
    rows.append([InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="check_sub")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_link(bot: Bot, user, message: Message):
    """Show referral link only after channel membership/contact requirements pass."""
    contest = await db.last_contest()
    if not contest:
        return await message.answer("Hozircha konkurs yo'q.")

    me = await db.get_participant(contest["id"], user.id)
    if contest["status"] != "active":
        score = await db.score_of(contest["id"], user.id)
        return await message.answer(
            f"Konkurs yakunlangan. Sizning balingiz: {score}", reply_markup=menu()
        )
    if not me:
        return await message.answer("Ishtirok etish uchun /start bosing.")

    inside = await memberships(bot, user.id)
    if inside is None:
        return await message.answer("Tekshirib bo'lmadi. Birozdan keyin urinib ko'ring.")
    if not all(inside):
        return await message.answer(
            "Avval ikkala kanalga a'zo bo'ling:", reply_markup=sub_keyboard()
        )

    if not user.username and not me["phone"]:
        keyboard = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
            [KeyboardButton(text="📱 Raqamimni yuborish", request_contact=True)]
        ])
        return await message.answer(
            "G'olib bo'lsangiz siz bilan bog'lanishimiz uchun telefon raqamingizni yuboring.",
            reply_markup=keyboard,
        )

    bot_user = await bot.me()
    link = f"https://t.me/{bot_user.username}?start={user.id}"
    score = await db.score_of(contest["id"], user.id)
    await message.answer(
        "Do'stlaringizni taklif qiling. Eng ko'p taklif qilgan 5 kishi maxsus kursda bepul o'qiydi!\n\n"
        "Ball do'stingiz botga sizning havolangiz orqali kirib, ikkala kanalga a'zo bo'lganda beriladi. "
        "Avval kanallarda bo'lganlar hisoblanmaydi.\n\n"
        f"🔗 Havolangiz: {link}\n⭐️ Balingiz: {score}",
        reply_markup=menu(),
    )


@router.message(CommandStart())
async def start(message: Message, command: CommandObject, bot: Bot, state: FSMContext):
    await state.clear()
    user = message.from_user
    await db.save_user(user)
    contest = await db.last_contest()

    if contest and contest["status"] == "active":
        ref = command.args
        inviter = int(ref) if ref and ref.isdigit() and len(ref) < 19 else None
        existing = await db.get_participant(contest["id"], user.id)
        checked_membership = None

        # A new invitee who already belongs to either channel must not count.
        if inviter and not existing:
            checked_membership = await memberships(bot, user.id)
            if checked_membership is None:
                return await message.answer(
                    "Tekshirib bo'lmadi. Havolani birozdan keyin qayta bosing."
                )
            if any(checked_membership):
                inviter = None

        await db.add_participant(contest["id"], user, inviter)
        # Reuse the membership result above instead of making the same two API calls again.
        if existing or (inviter and checked_membership is not None):
            await sync_point(
                bot, contest["id"], user.id, membership=checked_membership
            )

    await message.answer(
        f"Salom, <b>{escape(user.first_name)}</b>! 👋",
        parse_mode="HTML",
        reply_markup=menu(),
    )
    await show_link(bot, user, message)


@router.callback_query(F.data == "check_sub")
async def check_sub(callback: CallbackQuery, bot: Bot):
    inside = await memberships(bot, callback.from_user.id)
    if not inside or not all(inside):
        return await callback.answer(
            "❌ Ikkala kanalga a'zolik tasdiqlanmadi.", show_alert=True
        )
    await callback.answer("✅ Tasdiqlandi")
    contest = await db.last_contest()
    if contest:
        await sync_point(bot, contest["id"], callback.from_user.id, membership=inside)
    await show_link(bot, callback.from_user, callback.message)


@router.message(F.text == LINK_BTN)
async def my_link(message: Message, bot: Bot):
    await show_link(bot, message.from_user, message)


@router.message(F.contact)
async def contact(message: Message, bot: Bot):
    contest = await db.last_contest()
    if (
        not contest
        or not message.contact
        or message.contact.user_id != message.from_user.id
    ):
        return await message.answer("Iltimos, tugma orqali o'z raqamingizni yuboring.")
    await db.set_phone(
        contest["id"], message.from_user.id, message.contact.phone_number
    )
    await show_link(bot, message.from_user, message)


@router.message(F.text == TOP_BTN)
async def top(message: Message):
    contest = await db.last_contest()
    rows = await db.ranking(contest["id"]) if contest else []
    lines = [
        f"{n}. {r['name'][:30]} — {r['score']}"
        for n, r in enumerate(rows[:10], 1) if r["score"]
    ]
    await message.answer("🏆 Top 10\n\n" + ("\n".join(lines) or "Hozircha ballar yo'q."))


@router.chat_member()
async def channel_change(event: ChatMemberUpdated, bot: Bot):
    if event.chat.id not in {chat_id for chat_id, _ in CHANNELS}:
        return
    contest = await db.last_contest()
    if contest and contest["status"] in ("active", "closing"):
        await sync_point(bot, contest["id"], event.new_chat_member.user.id)
