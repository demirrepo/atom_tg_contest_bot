import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
# Telegram IDs of admins, comma separated in .env
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "1448159070").split(",") if x.strip()}

# The bot must be an ADMIN in both channels
CHANNELS = [
    (-1003611114564, "https://t.me/atommasterklass"),
    (-1001386900457, "https://t.me/atom_urganch"),
]
