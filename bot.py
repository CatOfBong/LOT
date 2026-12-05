import os
import re
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F, types
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup

from gif_conversion import MAX_MEDIA_BYTES, GifTooLargeError, convert_to_gif
from gif_jobs import GifJobs
from test import download_twitter_media

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_PROXY = os.getenv("BOT_PROXY", "").strip() or None

bot = Bot(token=BOT_TOKEN, session=AiohttpSession(proxy=BOT_PROXY))
dp = Dispatcher()
logger = logging.getLogger(__name__)
gif_jobs: GifJobs | None = None
conversion_slots = asyncio.Semaphore(1)
active_operations: set[asyncio.Task] = set()
stopping = False

TWITTER_REGEX = re.compile(r'https?://(?:twitter\.com|x\.com|t\.co)/\S+')
VIDEO_EXTENSIONS = {'.mp4', '.mov', '.m4v', '.webm', '.mkv', '.avi', '.3gp', '.flv', '.ts'}
EXPIRED_TEXT = 'Sledovalo otvetit za bistree. Resend ze link'


@asynccontextmanager
async def tracked_operation():
    if stopping:
        raise asyncio.CancelledError
    task = asyncio.current_task()
    active_operations.add(task)
    try:
        yield
    finally:
        active_operations.discard(task)


def request_store() -> GifJobs:
    if gif_jobs is None:
        raise RuntimeError('GIF storage has not been started')
    return gif_jobs


async def edit_status(message: types.Message, text: str):
    try:
        await message.edit_text(text, reply_markup=None)
    except TelegramAPIError:
        logger.warning('Could not update a status message', exc_info=True)


async def answer_callback(callback: types.CallbackQuery, text: str | None = None, *, alert=False):
    try:
        await callback.answer(text, show_alert=alert)
    except TelegramAPIError:
        logger.warning('Could not acknowledge a callback', exc_info=True)


async def download_media(url: str, directory: Path) -> str:
    worker = asyncio.create_task(asyncio.to_thread(download_twitter_media, url, output_dir=directory))
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        # A cancelled to_thread await does not stop its worker. Wait before removing its files.
        while not worker.done():
            try:
                await asyncio.shield(worker)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not worker.cancelled() and worker.exception():
            logger.warning('Download failed during shutdown: %s', worker.exception())
        raise

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "really bro?\n\n"
        "send me ur link"
    )

@dp.message(lambda m: TWITTER_REGEX.search(m.text or ""))
async def handle_twitter_link(message: types.Message):
    async with tracked_operation():
        await send_twitter_media(message)


async def send_twitter_media(message: types.Message):
    url = TWITTER_REGEX.search(message.text).group(0)
    status_msg = await message.answer("...")
    store = request_store()
    user_id = message.from_user.id if message.from_user else 0
    job = store.create(user_id, message.chat.id)
    keep_for_reply = False
    try:
        directory = store.directory(job.id)
        filepath = Path(await download_media(url, directory)).resolve()
        if not filepath.is_relative_to(directory) or not filepath.is_file():
            raise FileNotFoundError(f'Downloader returned a missing or unexpected file: {filepath}')
        if filepath.stat().st_size > MAX_MEDIA_BYTES:
            await edit_status(status_msg, 'To large.')
            return

        ext = filepath.suffix.lower()
        if ext == '.gif':
            await message.answer_animation(FSInputFile(filepath))
        elif ext == '.mp4':
            await message.answer_video(FSInputFile(filepath))
        elif ext in {'.jpg', '.jpeg', '.png'}:
            await message.answer_photo(FSInputFile(filepath))
        else:
            await message.answer_document(FSInputFile(filepath))
        await edit_status(status_msg, 'Na.')

        if ext in VIDEO_EXTENSIONS and user_id:
            # Register before publishing the buttons, so even an immediate click is valid.
            store.offer(job.id, filepath)
            keep_for_reply = True
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text='Да', callback_data=f'gif:yes:{job.id}'),
                InlineKeyboardButton(text='Нет', callback_data=f'gif:no:{job.id}'),
            ]])
            await message.answer('Ned a gif?.', reply_markup=keyboard)
    except Exception:
        keep_for_reply = False
        logger.exception("Failed to process Twitter/X link: %s", url)
        await edit_status(status_msg, 'SOSALOVO.')
    finally:
        if not keep_for_reply:
            store.discard(job.id)


@dp.callback_query(F.data.startswith('gif:'))
async def handle_gif_choice(callback: types.CallbackQuery):
    async with tracked_operation():
        await process_gif_choice(callback)


async def process_gif_choice(callback: types.CallbackQuery):
    parts = (callback.data or '').split(':')
    if len(parts) != 3 or parts[1] not in {'yes', 'no'}:
        await answer_callback(callback, '???????.', alert=True)
        return
    if not isinstance(callback.message, types.Message):
        await answer_callback(callback, 'Resen ze link.', alert=True)
        return

    store = request_store()
    outcome, job = store.claim(parts[2], callback.from_user.id, callback.message.chat.id)
    if outcome == 'forbidden':
        await answer_callback(callback, 'BOOOOBS.', alert=True)
        return
    if outcome == 'expired':
        await answer_callback(callback, EXPIRED_TEXT, alert=True)
        await edit_status(callback.message, EXPIRED_TEXT)
        return
    if outcome == 'closed':
        await answer_callback(callback, '.......', alert=True)
        return

    reply = '........'
    try:
        await answer_callback(callback)
        if parts[1] == 'yes':
            await edit_status(callback.message, 'gifing...')
            async with conversion_slots:
                gif = await convert_to_gif(job.filepath)
                await callback.message.answer_animation(FSInputFile(gif))
            reply = 'NA.'
    except GifTooLargeError:
        reply = 'TO large.'
    except Exception:
        logger.exception('Could not convert or send GIF for request %s', job.id)
        reply = 'Re roll.'
    finally:
        store.finish(job.id)
    await edit_status(callback.message, reply)

async def main():
    global gif_jobs, stopping
    logging.basicConfig(level=logging.INFO)
    stopping = False
    gif_jobs = GifJobs(Path(__file__).parent / 'loads' / 'gif_jobs')
    cleanup = asyncio.create_task(gif_jobs.cleanup_loop())
    print(f"Running... Telegram/media proxy: {'enabled' if BOT_PROXY else 'disabled'}")
    try:
        await dp.start_polling(bot, close_bot_session=False)
    finally:
        stopping = True
        cleanup.cancel()
        await asyncio.gather(cleanup, return_exceptions=True)
        running = list(active_operations)
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        gif_jobs.close()
        gif_jobs = None
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
