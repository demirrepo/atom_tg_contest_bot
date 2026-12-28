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

LINK_BTN = "🔗 Havolam va ballim"
TOP_BTN = "🏆 TOP 10 reyting"
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def menu():
    return ReplyKeyboardMarkup(
        resize_keyboard=True,
        keyboard=[[KeyboardButton(text=LINK_BTN), KeyboardButton(text=TOP_BTN)]],
    )


def sub_keyboard():
    rows = [
        [InlineKeyboardButton(text=f"📢 {n}-kanalga a'zo bo'lish", url=url)]
        for n, (_, url) in enumerate(CHANNELS, 1)
    ]
    rows.append([
        InlineKeyboardButton(text="✅ A'zolikni tekshirish", callback_data="check_sub")
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def display_name(value) -> str:
    return escape(str(value or "Ishtirokchi"))


def medal(position: int) -> str:
    return MEDALS.get(position, f"{position}.")


async def show_link(bot: Bot, user, message: Message):
    """Show referral link only after channel membership/contact requirements pass."""
    contest = await db.last_contest()
    if not contest:
        return await message.answer(
            "⏳ <b>HOZIRCHA FAOL KONKURS MAVJUD EMAS</b>\n\n"
            "Yangi konkurs boshlanganda shu yerda ishtirok etishingiz mumkin.\n"
            "🔔 Yangiliklarni kuzatib boring!",
            reply_markup=menu(),
        )

    me = await db.get_participant(contest["id"], user.id)
    if contest["status"] != "active":
        score = await db.score_of(contest["id"], user.id)
        return await message.answer(
            "🏁 <b>KONKURS YAKUNLANGAN</b>\n\n"
            f"🎯 Sizning yakuniy natijangiz: <b>{score} ball</b>\n\n"
            "Ishtirokingiz uchun rahmat! 💙",
            reply_markup=menu(),
        )
    if not me:
        return await message.answer(
            "ℹ️ Ishtirok etish uchun /start buyrug'ini bosing.",
            reply_markup=menu(),
        )

    inside = await memberships(bot, user.id)
    if inside is None:
        return await message.answer(
            "⚠️ <b>A'zolikni tekshirib bo'lmadi.</b>\n\n"
            "Iltimos, birozdan so'ng qayta urinib ko'ring."
        )
    if not all(inside):
        return await message.answer(
            "📢 <b>KONKURSDA ISHTIROK ETISH UCHUN</b>\n\n"
            "Quyidagi ikkala kanalga ham a'zo bo'ling.\n"
            "So'ng <b>«A'zolikni tekshirish»</b> tugmasini bosing.\n\n"
            "✅ Ikkala kanalga a'zo bo'lganingizdan keyin shaxsiy havolangiz ochiladi.",
            reply_markup=sub_keyboard(),
        )

    if not user.username and not me["phone"]:
        keyboard = ReplyKeyboardMarkup(
            resize_keyboard=True,
            keyboard=[[KeyboardButton(
                text="📱 Telefon raqamimni yuborish", request_contact=True
            )]],
        )
        return await message.answer(
            "📱 <b>TELEFON RAQAMINGIZNI TASDIQLANG</b>\n\n"
            "G'oliblar bilan bog'lanishimiz uchun telefon raqamingizni quyidagi tugma orqali yuboring.\n"
            "🔒 Raqamingiz faqat siz bilan bog'lanish maqsadida ishlatiladi.",
            reply_markup=keyboard,
        )

    bot_user = await bot.me()
    link = f"https://t.me/{bot_user.username}?start={user.id}"
    score = await db.score_of(contest["id"], user.id)
    await message.answer(
        "🎉 <b>SIZ KONKURSDA ISHTIROK ETYAPSIZ!</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "🎁 <b>Maxsus kursda bepul o'qish imkoniyatini qo'lga kiriting!</b>\n\n"
        "Do'stlaringizni shaxsiy havolangiz orqali taklif qiling:\n"
        f"🔗 <a href=\"{link}\">Havolani ochish</a>\n\n"
        "📌 <b>BALL BERILISH TARTIBI</b>\n"
        "Do'stingiz havolangiz orqali botga kirib, ikkala kanalga a'zo bo'lgach, sizga +1 ball beriladi.\n"
        "⚠️ Avvaldan kanallarga a'zo bo'lgan foydalanuvchilar hisobga olinmaydi.\n\n"
        f"🎯 <b>Sizning joriy balingiz:</b> <b>{score} ball</b>",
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
                    "⚠️ <b>Havolani tekshirib bo'lmadi.</b>\n\n"
                    "Iltimos, birozdan keyin taklif havolasini qayta oching."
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
        f"👋 Assalomu alaykum, <b>{display_name(user.first_name)}</b>!\n\n"
        "🤖 <b>ATOM konkurs botiga xush kelibsiz!</b>\n"
        "Quyidagi menyu orqali shaxsiy havolangiz va reytingni ko'rishingiz mumkin.",
        reply_markup=menu(),
    )
    await show_link(bot, user, message)


@router.callback_query(F.data == "check_sub")
async def check_sub(callback: CallbackQuery, bot: Bot):
    inside = await memberships(bot, callback.from_user.id)
    if not inside or not all(inside):
        return await callback.answer(
            "❌ Ikkala kanalga a'zolik tasdiqlanmadi. Avval ikkala kanalga qo'shiling.",
            show_alert=True,
        )
    await callback.answer("✅ A'zolik tasdiqlandi!")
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
        return await message.answer(
            "⚠️ <b>Raqam tasdiqlanmadi.</b>\n\n"
            "Iltimos, faqat quyidagi tugma orqali o'z telefon raqamingizni yuboring."
        )
    await db.set_phone(
        contest["id"], message.from_user.id, message.contact.phone_number
    )
    await message.answer(
        "✅ <b>Telefon raqamingiz muvaffaqiyatli saqlandi!</b>\n\n"
        "Endi shaxsiy taklif havolangizdan foydalanishingiz mumkin."
    )
    await show_link(bot, message.from_user, message)


@router.message(F.text == TOP_BTN)
async def top(message: Message):
    contest = await db.last_contest()
    rows = await db.ranking(contest["id"]) if contest else []
    lines = [
        f"{medal(position)} <b>{display_name(row['name'])}</b> — <b>{row['score']} ball</b>"
        for position, row in enumerate(rows[:10], 1) if row["score"]
    ]
    score = await db.score_of(contest["id"], message.from_user.id) if contest else 0
    leaderboard = "\n".join(lines) or "Hozircha ball to'plagan ishtirokchilar yo'q."
    await message.answer(
        "🏆 <b>ENG FAOL ISHTIROKCHILAR REYTINGI</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"{leaderboard}\n\n"
        f"🎯 <b>Sizning balingiz:</b> <b>{score} ball</b>",
        reply_markup=menu(),
    )


@router.chat_member()
async def channel_change(event: ChatMemberUpdated, bot: Bot):
    if event.chat.id not in {chat_id for chat_id, _ in CHANNELS}:
        return
    contest = await db.last_contest()
    if contest and contest["status"] in ("active", "closing"):
        await sync_point(bot, contest["id"], event.new_chat_member.user.id)
