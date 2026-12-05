import asyncio
from pathlib import Path


MAX_MEDIA_BYTES = 49 * 1024 * 1024


class GifConversionError(RuntimeError):
    pass


class GifTooLargeError(GifConversionError):
    pass


async def _ffmpeg(*args: str, timeout: float, output: Path | None = None,
                  max_bytes: int = MAX_MEDIA_BYTES) -> None:
    try:
        process = await asyncio.create_subprocess_exec(
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', *args,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise GifConversionError('ffmpeg is not installed') from error
    communication = asyncio.create_task(process.communicate())
    deadline = asyncio.get_running_loop().time() + timeout
    try:
        while True:
            if output and output.exists() and output.stat().st_size > max_bytes:
                raise GifTooLargeError('GIF exceeds the upload size limit')
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise GifConversionError('GIF conversion timed out')
            try:
                _, stderr = await asyncio.wait_for(asyncio.shield(communication), min(0.25, remaining))
                break
            except TimeoutError:
                continue
        if process.returncode:
            raise GifConversionError(stderr.decode(errors='replace').strip() or 'ffmpeg failed')
        if output and output.stat().st_size > max_bytes:
            raise GifTooLargeError('GIF exceeds the upload size limit')
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await communication


async def convert_to_gif(video: Path, *, timeout: float = 180,
                         max_bytes: int = MAX_MEDIA_BYTES) -> Path:
    """Make a real GIF without deleting the source or buffering all video frames."""
    palette = video.parent / 'palette.png'
    gif = video.parent / 'animation.gif'
    video_filter = "fps=12,scale='min(480,iw)':'min(480,ih)':force_original_aspect_ratio=decrease:flags=lanczos"
    try:
        await _ffmpeg('-i', str(video), '-vf', f'{video_filter},palettegen=max_colors=128',
                      '-frames:v', '1', '-update', '1', str(palette), timeout=timeout)
        await _ffmpeg('-i', str(video), '-i', str(palette), '-lavfi',
                      f'[0:v]{video_filter}[video];[video][1:v]paletteuse=dither=sierra2_4a',
                      '-an', '-loop', '0', str(gif), timeout=timeout, output=gif, max_bytes=max_bytes)
        if not gif.is_file() or gif.stat().st_size == 0:
            raise GifConversionError('ffmpeg produced no GIF')
        return gif
    except BaseException:
        gif.unlink(missing_ok=True)
        raise
    finally:
        palette.unlink(missing_ok=True)
