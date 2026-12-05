import logging
import os
from pathlib import Path
import yt_dlp

logger = logging.getLogger(__name__)

def clean_twitter_url(url: str) -> str:
    """Убирает параметры, сохраняя выбранный номер видео."""
    return url.split('?', 1)[0].split('#', 1)[0]

def download_twitter_media(url: str, *, verbose: bool = False, output_dir: str | Path = 'loads') -> str:
    """
    Главная функция скачивания.
    Возвращает абсолютный путь к файлу. Ошибки передаются вызывающему коду.
    """
    output_dir = os.path.abspath(output_dir)
    os.makedirs(output_dir, exist_ok=True)
    clean_url = clean_twitter_url(url)
    
    ydl_opts = {
        'format': 'best',
        'proxy': os.getenv('BOT_PROXY', '').strip() or None,
        'noplaylist': True,
        'playlist_items': '1',
        'outtmpl': os.path.join(output_dir, "%(id)s.%(ext)s"),
        'restrictfilenames': True,
        'cookiefile': 'cookies.txt' if os.path.exists('cookies.txt') else None,
        'quiet': not verbose,
        'no_warnings': not verbose,
        'verbose': verbose,
    }
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(clean_url, download=True)
        while info and 'entries' in info:
            info = next((entry for entry in info['entries'] or [] if entry), None)
        if not info:
            raise RuntimeError("yt-dlp returned no media metadata")

        candidates = [info.get('filepath')]
        candidates.extend(item.get('filepath') for item in info.get('requested_downloads') or [])
        candidates.append(ydl.prepare_filename(info))
        filepath = next((os.path.abspath(path) for path in candidates if path and os.path.isfile(path)), None)
        if not filepath:
            raise FileNotFoundError(f"yt-dlp finished but the downloaded file is missing: {candidates}")

        acodec = info.get('acodec')
        logger.info("Media downloaded: id=%s, acodec=%s, file=%s", info.get('id'), acodec, filepath)
        return filepath
