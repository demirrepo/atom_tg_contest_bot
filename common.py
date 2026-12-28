import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter

import database as db
from config import CHANNELS

log = logging.getLogger(__name__)


async def call(method, *args, **kwargs):
    """Retry Telegram requests when Telegram explicitly asks us to slow down."""
    while True:
        try:
            return await method(*args, **kwargs)
        except TelegramRetryAfter as exc:
            delay = float(exc.retry_after) + 1
            log.warning("Telegram rate limit reached; retrying in %.1f seconds", delay)
            await asyncio.sleep(delay)


async def memberships(bot: Bot, user_id: int):
    """Return channel membership booleans; None means verification failed."""
    result = []
    for chat_id, _ in CHANNELS:
        try:
            member = await call(bot.get_chat_member, chat_id, user_id)
            inside = member.status not in ("left", "kicked") and getattr(
                member, "is_member", True
            )
        except TelegramBadRequest as exc:
            message = str(exc).lower()
            if not any(term in message for term in (
                "user not found", "member not found", "participant_id_invalid"
            )):
                log.error("Cannot check membership in channel %s: %s", chat_id, exc)
                return None
            inside = False
        except Exception:
            log.exception("Membership check failed for channel %s", chat_id)
            return None
        result.append(bool(inside))
    return result


async def notify(bot: Bot, user_id: int, text: str):
    try:
        await call(bot.send_message, user_id, text)
    except Exception as exc:
        log.info("Could not notify inviter %s: %s", user_id, exc)


async def sync_point(bot: Bot, contest_id: int, user_id: int, membership=None):
    """Synchronize an invitee's point. Optional membership avoids duplicate API calls."""
    participant = await db.get_participant(contest_id, user_id)
    if not participant or participant["invited_by"] is None:
        return False

    inside = membership if membership is not None else await memberships(bot, user_id)
    if inside is None:
        return None

    ok = all(inside)
    inviter = await db.set_counted(contest_id, user_id, ok)
    if inviter:
        score = await db.score_of(contest_id, inviter)
        text = (
            "🎉 <b>+1 BALL QO'SHILDI!</b>\n\n"
            "👥 Siz taklif qilgan foydalanuvchi ikkala kanalga ham a'zo bo'ldi.\n"
            f"🎯 <b>Jami balingiz:</b> {score} ball"
            if ok else
            "⚠️ <b>1 BALL AYIRILDI</b>\n\n"
            "👤 Siz taklif qilgan foydalanuvchi kanallardan biriga a'zolikni tark etdi.\n"
            f"🎯 <b>Jami balingiz:</b> {score} ball"
        )
        await notify(bot, inviter, text)
    return ok
