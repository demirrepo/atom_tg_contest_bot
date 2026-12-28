import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter

import database as db
from config import CHANNELS

log = logging.getLogger(__name__)


async def call(method, *args, **kwargs):
    """Run a Telegram request. If Telegram says 'slow down', wait and retry."""
    while True:
        try:
            return await method(*args, **kwargs)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)


async def memberships(bot: Bot, user_id: int):
    """One True/False per channel. None = could not check (never change scores then)."""
    result = []
    for chat_id, _ in CHANNELS:
        try:
            m = await call(bot.get_chat_member, chat_id, user_id)
            inside = m.status not in ("left", "kicked") and getattr(m, "is_member", True)
        except TelegramBadRequest as e:
            text = str(e).lower()
            if not any(s in text for s in ("user not found", "member not found", "participant_id_invalid")):
                log.error("Cannot check channel %s: %s", chat_id, e)
                return None
            inside = False
        except Exception as e:
            log.error("Cannot check channel %s: %s", chat_id, e)
            return None
        result.append(inside)
    return result


async def notify(bot: Bot, user_id: int, text: str):
    try:
        await call(bot.send_message, user_id, text)
    except Exception as e:
        log.info("Message to %s not sent: %s", user_id, e)


async def sync_point(bot: Bot, contest_id: int, user_id: int):
    """Give or take the inviter's point, based on the invited person's channels."""
    inside = await memberships(bot, user_id)
    if inside is None:
        return None
    ok = all(inside)
    inviter = await db.set_counted(contest_id, user_id, ok)
    if inviter:
        score = await db.score_of(contest_id, inviter)
        text = "✅ +1 ball! Taklifingiz kanallarga a'zo bo'ldi." if ok else \
               "⚠️ -1 ball. Taklifingiz kanaldan chiqib ketdi."
        await notify(bot, inviter, f"{text}\nBalingiz: {score}")
    return ok
