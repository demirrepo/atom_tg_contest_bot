import asyncio
import logging

from aiogram import Bot, Dispatcher

import admin
import user
from config import BOT_TOKEN
from database import init_db


async def main():
    logging.basicConfig(level=logging.INFO)
    await init_db()
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_routers(admin.router, user.router)  # admin first
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "chat_member"])


if __name__ == "__main__":
    asyncio.run(main())
