import os
import sys
import re
import subprocess
import yt_dlp

def clean_twitter_url(url: str) -> str:
    url = re.sub(r'/(video|photo)/\d+', '', url)
    return url.split('?')[0]

def convert_to_gif(mp4_path: str) -> str:
    gif_path = os.path.splitext(mp4_path)[0] + '.gif'
    
    try:
        subprocess.run([
            'ffmpeg', '-i', mp4_path,
            '-vf', 'fps=15,scale=480:-1:flags=lanczos',
            '-y', gif_path
        ], check=True, capture_output=True, text=True)
        
        os.remove(mp4_path)
        return gif_path
        
    except subprocess.CalledProcessError as e:
        print(f"ffmpeg errror: {e.stderr}")
        return mp4_path

def download_media(url: str) -> str:
    os.makedirs("loads", exist_ok=True)
    clean_url = clean_twitter_url(url)
    print(f"{clean_url}")
    
    ydl_opts = {
        'format': 'best',
        'outtmpl': 'loads/%(id)s.%(ext)s',
        'restrictfilenames': True,
        'cookiefile': 'cookies.txt' if os.path.exists('cookies.txt') else None,
        'progress_hooks': [progress_hook],
    }
    
    print(f"\nSAMSA\n")
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)

            filepath = info.get('filepath')
            
            if not filepath or 'NA' in filepath:
                media_id = info.get('id', 'unknown')
                ext = info.get('ext', 'mp4')
                filepath = os.path.join('loads', f"{media_id}.{ext}")
            
            ext = info.get('ext', 'unknown').lower()
            acodec = info.get('acodec', 'none')
            has_audio = acodec is not None and acodec != 'none'
            
            print(f"\n{os.path.basename(filepath)}")
            print(f"{ext.upper()}")
            print(f"{'Y' if has_audio else 'N'}")

            if ext in ['jpg', 'jpeg', 'png']:
                return filepath
            
            if ext == 'mp4' and not has_audio:
                filepath = convert_to_gif(filepath)
                
            return filepath
            
    except Exception as e:
        print(f"\n{e}")
        return None

def progress_hook(d):
    if d['status'] == 'downloading':
        percent = d.get('_percent_str', 'N/A')
        speed = d.get('_speed_str', 'N/A')
        eta = d.get('_eta_str', 'N/A')
        print(f"\r{percent} | {speed} | {eta}", end='', flush=True)
    elif d['status'] == 'finished':
        print(f"\n...")

def download_twitter_media():
    
    if len(sys.argv) > 1:
        url = sys.argv[1]
    else:
        url = input("\nlink in: ").strip()
    
    if url.lower() == 'q':
        print("")
        return
    
    if not url:
        print("clear link")
        return
    
    # Скачиваем
    result = download_media(url)
    
    if result:
        print(f"\n {os.path.abspath(os.path.dirname(result))}")

if __name__ == "__download_twitter_media__":
    download_twitter_media()