import logging
import os
import subprocess
import yt_dlp

logger = logging.getLogger(__name__)

def clean_twitter_url(url: str) -> str:
    """Убирает параметры, сохраняя выбранный номер видео."""
    return url.split('?', 1)[0].split('#', 1)[0]

def convert_to_gif(mp4_path: str) -> str:
    """Конвертирует MP4 без звука в оптимизированный GIF"""
    gif_path = os.path.splitext(mp4_path)[0] + '.gif'
    try:
        subprocess.run([
            'ffmpeg', '-i', mp4_path,
            '-vf', 'fps=15,scale=480:-1:flags=lanczos',
            '-y', gif_path
        ], check=True, capture_output=True, text=True)
        os.remove(mp4_path)
        return gif_path
    except (FileNotFoundError, subprocess.CalledProcessError) as error:
        details = error.stderr if isinstance(error, subprocess.CalledProcessError) else str(error)
        logger.warning("GIF conversion failed; keeping MP4: %s", details)
        return mp4_path

def download_twitter_media(url: str, *, verbose: bool = False) -> str:
    """
    Главная функция скачивания.
    Возвращает абсолютный путь к файлу. Ошибки передаются вызывающему коду.
    """
    os.makedirs("loads", exist_ok=True)
    clean_url = clean_twitter_url(url)
    
    ydl_opts = {
        'format': 'best',
        'proxy': os.getenv('BOT_PROXY', '').strip() or None,
        'noplaylist': True,
        'playlist_items': '1',
        'outtmpl': os.path.abspath(os.path.join("loads", "%(id)s.%(ext)s")), # Абсолютный путь!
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

        ext = os.path.splitext(filepath)[1].lower()
        acodec = info.get('acodec')
        logger.info("Media downloaded: id=%s, acodec=%s, file=%s", info.get('id'), acodec, filepath)
        if ext == '.mp4' and acodec == 'none':
            return convert_to_gif(filepath)
        return filepath
