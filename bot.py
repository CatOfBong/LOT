import os
import re
import asyncio
import logging
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import CommandStart
from aiogram.types import FSInputFile

from test import download_twitter_media

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_PROXY = os.getenv("BOT_PROXY", "").strip() or None

bot = Bot(token=BOT_TOKEN, session=AiohttpSession(proxy=BOT_PROXY))
dp = Dispatcher()
logger = logging.getLogger(__name__)

TWITTER_REGEX = re.compile(r'https?://(?:twitter\.com|x\.com|t\.co)/\S+')

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "really bro?\n\n"
        "send me ur link"
    )

@dp.message(lambda m: TWITTER_REGEX.search(m.text or ""))
async def handle_twitter_link(message: types.Message):
    url = TWITTER_REGEX.search(message.text).group(0)
    
    status_msg = await message.answer("...")

    try:
        filepath = await asyncio.to_thread(download_twitter_media, url)

        if not filepath or not os.path.exists(filepath):
            raise FileNotFoundError(f"Downloader returned a missing file: {filepath!r}")

        file_size_mb = os.path.getsize(filepath) / (1024 * 1024)
        if file_size_mb > 49:
            await status_msg.edit_text(f"sosi")
            os.remove(filepath) # Чистим диск
            return

        ext = os.path.splitext(filepath)[1].lower()
        
        try:
            if ext == '.gif':
                await message.answer_animation(FSInputFile(filepath))
            elif ext == '.mp4':
                await message.answer_video(FSInputFile(filepath))
            elif ext in ['.jpg', '.jpeg', '.png']:
                await message.answer_photo(FSInputFile(filepath))
            else:
                await message.answer_document(FSInputFile(filepath))
            
            await status_msg.edit_text("Na.")
            
        except Exception as send_error:
            await status_msg.edit_text(f"error: {send_error}")
            
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)

    except Exception:
        logger.exception("Failed to process Twitter/X link: %s", url)
        await status_msg.edit_text("couldn't download media")

async def main():
    logging.basicConfig(level=logging.INFO)
    print(f"Running... Telegram/media proxy: {'enabled' if BOT_PROXY else 'disabled'}")
    await dp.start_polling(bot)

if __name__ == "__main__":
    import sys
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
