import argparse
import logging
import os
from pathlib import Path
import shutil
import sys

from dotenv import load_dotenv
from yt_dlp.version import __version__ as yt_dlp_version

from test import download_twitter_media


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnose Twitter/X downloads using the bot's downloader.")
    parser.add_argument('url', nargs='?', help='Twitter/X media URL')
    parser.add_argument('--verbose', action='store_true', help='Show yt-dlp debug output')
    args = parser.parse_args()

    load_dotenv(Path(__file__).with_name('.env'))
    logging.basicConfig(level=logging.INFO)
    url = (args.url if args.url is not None else input('Twitter/X URL (q to quit): ')).strip()
    if not url or url.lower() == 'q':
        return 0

    print(f"Python: {sys.version.split()[0]}; yt-dlp: {yt_dlp_version}", flush=True)
    print(f"Proxy: {'enabled' if os.getenv('BOT_PROXY', '').strip() else 'disabled'}", flush=True)
    print(f"cookies.txt: {'found' if Path('cookies.txt').is_file() else 'missing'}", flush=True)
    print(f"ffmpeg: {'found' if shutil.which('ffmpeg') else 'missing'}", flush=True)
    try:
        filepath = download_twitter_media(url, verbose=args.verbose)
    except Exception:
        logging.exception('Download failed')
        return 1
    print(f"File ready: {filepath}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
