import os
import re
import subprocess
import yt_dlp

def clean_twitter_url(url: str) -> str:
    """Убирает хвосты /video/1, /photo/1 и GET-параметры"""
    url = re.sub(r'/(video|photo)/\d+', '', url)
    return url.split('?')[0]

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
    except subprocess.CalledProcessError:
        return mp4_path # Возвращаем оригинал, если ffmpeg упал

def download_twitter_media(url: str) -> str | None:
    """
    Главная функция скачивания.
    Возвращает абсолютный путь к файлу или None при ошибке.
    """
    os.makedirs("loads", exist_ok=True)
    clean_url = clean_twitter_url(url)
    
    ydl_opts = {
        'format': 'best',
        'outtmpl': os.path.abspath(os.path.join("loads", "%(id)s.%(ext)s")), # Абсолютный путь!
        'restrictfilenames': True,
        'cookiefile': 'cookies.txt' if os.path.exists('cookies.txt') else None,
        'quiet': True, # Скрываем вывод yt-dlp в консоль, чтобы не засорять логи бота
        'no_warnings': True,
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            filepath = info.get('filepath')
            
            # Fallback на случай, если yt-dlp вернул мусор в имени
            if not filepath or 'NA' in filepath:
                media_id = info.get('id', 'unknown')
                ext = info.get('ext', 'mp4')
                filepath = os.path.abspath(os.path.join("loads", f"{media_id}.{ext}"))
            
            ext = info.get('ext', 'unknown').lower()
            acodec = info.get('acodec', 'none')
            has_audio = acodec is not None and acodec != 'none'
            
            # Логика обработки
            if ext in ['jpg', 'jpeg', 'png']:
                return filepath # Картинка, просто возвращаем путь
            
            if ext == 'mp4' and not has_audio:
                return convert_to_gif(filepath) # Конвертируем в GIF
                
            return filepath # Обычное видео
            
    except Exception:
        return None