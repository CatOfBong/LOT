import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import re
import shutil
import sqlite3
import time
from typing import Callable
from uuid import uuid4


logger = logging.getLogger(__name__)
REPLY_TIMEOUT = 10 * 60
JOB_ID = re.compile(r'[0-9a-f]{32}')


@dataclass(frozen=True)
class GifJob:
    id: str
    user_id: int
    chat_id: int
    filepath: Path | None
    expires_at: float | None
    status: str


class GifJobs:
    """Own each download and persist unanswered GIF offers across restarts."""

    def __init__(self, root: Path, *, timeout: float = REPLY_TIMEOUT,
                 clock: Callable[[], float] = time.time):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.clock = clock
        self.db = sqlite3.connect(self.root / 'requests.sqlite3')
        self.db.row_factory = sqlite3.Row
        self.db.execute('''CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            chat_id INTEGER NOT NULL,
            filepath TEXT,
            expires_at REAL,
            status TEXT NOT NULL
        )''')
        self.db.commit()
        self._recover()

    def directory(self, job_id: str) -> Path:
        if not JOB_ID.fullmatch(job_id):
            raise ValueError('Invalid GIF request ID')
        directory = self.root / job_id
        if directory.is_symlink() or directory.resolve().parent != self.root:
            raise ValueError('GIF request directory is outside its storage root')
        return directory

    def _read(self, row: sqlite3.Row) -> GifJob:
        filepath = None
        if row['filepath']:
            directory = self.directory(row['id'])
            filepath = (directory / row['filepath']).resolve()
            if not filepath.is_relative_to(directory) or filepath == directory:
                raise ValueError('Media file is outside its request directory')
        return GifJob(row['id'], row['user_id'], row['chat_id'], filepath,
                      row['expires_at'], row['status'])

    def get(self, job_id: str) -> GifJob | None:
        if not JOB_ID.fullmatch(job_id):
            return None
        row = self.db.execute('SELECT * FROM jobs WHERE id = ?', (job_id,)).fetchone()
        return self._read(row) if row else None

    def create(self, user_id: int, chat_id: int) -> GifJob:
        job_id = uuid4().hex
        self.directory(job_id).mkdir()
        with self.db:
            self.db.execute('INSERT INTO jobs (id, user_id, chat_id, status) VALUES (?, ?, ?, ?)',
                            (job_id, user_id, chat_id, 'downloading'))
        return self.get(job_id)

    def offer(self, job_id: str, filepath: Path) -> GifJob:
        directory = self.directory(job_id)
        filepath = filepath.resolve()
        if not filepath.is_relative_to(directory) or not filepath.is_file():
            raise ValueError('GIF source must be a downloaded file in its request directory')
        with self.db:
            updated = self.db.execute('''UPDATE jobs SET filepath = ?, expires_at = ?, status = 'waiting'
                WHERE id = ? AND status = 'downloading' ''',
                (str(filepath.relative_to(directory)), self.clock() + self.timeout, job_id))
            if updated.rowcount != 1:
                raise RuntimeError('Download is no longer available for a GIF offer')
        return self.get(job_id)

    def claim(self, job_id: str, user_id: int, chat_id: int) -> tuple[str, GifJob | None]:
        """Claim once, synchronously, before a callback handler yields to another update."""
        job = self.get(job_id)
        if job is None:
            return 'expired', None
        if (job.user_id, job.chat_id) != (user_id, chat_id):
            return 'forbidden', None
        if job.status in {'downloading', 'processing'}:
            return 'closed', None
        now = self.clock()
        if job.expires_at is None or now >= job.expires_at:
            self.finish(job_id)
            return 'expired', None
        if job.status != 'waiting':
            return 'closed', None
        if job.filepath is None or not job.filepath.is_file():
            self.finish(job_id)
            return 'expired', None
        with self.db:
            updated = self.db.execute('''UPDATE jobs SET status = 'processing'
                WHERE id = ? AND status = 'waiting' AND expires_at > ?''', (job_id, now))
        if updated.rowcount != 1:
            return 'closed', None
        return 'accepted', job

    def _remove_files(self, job_id: str) -> None:
        # directory() verifies the resolved absolute target before recursive removal.
        directory = self.directory(job_id)
        try:
            shutil.rmtree(directory)
        except FileNotFoundError:
            pass

    def finish(self, job_id: str) -> None:
        with self.db:
            self.db.execute("UPDATE jobs SET status = 'cleanup' WHERE id = ?", (job_id,))
        self._remove_files(job_id)
        with self.db:
            self.db.execute('DELETE FROM jobs WHERE id = ? AND (expires_at IS NULL OR expires_at <= ?)',
                            (job_id, self.clock()))
            self.db.execute("UPDATE jobs SET status = 'done' WHERE id = ?", (job_id,))

    def discard(self, job_id: str) -> None:
        job = self.get(job_id)
        if job is None or job.status != 'processing':
            self.finish(job_id)

    def cleanup(self) -> None:
        rows = self.db.execute('''SELECT id FROM jobs
            WHERE status = 'cleanup' OR (status IN ('waiting', 'done') AND expires_at <= ?)''',
            (self.clock(),)).fetchall()
        for row in rows:
            try:
                self.finish(row['id'])
            except OSError:
                logger.exception('Could not remove GIF request %s; cleanup will retry', row['id'])

    def _recover(self) -> None:
        # Interrupted work cannot be resumed safely; unanswered offers can.
        rows = self.db.execute("SELECT * FROM jobs WHERE status IN ('downloading', 'processing')").fetchall()
        for row in rows:
            self.finish(row['id'])
        self.cleanup()
        active_ids = {row[0] for row in self.db.execute('SELECT id FROM jobs')}
        for directory in self.root.iterdir():
            if JOB_ID.fullmatch(directory.name) and directory.name not in active_ids:
                self._remove_files(directory.name)

    async def cleanup_loop(self, interval: float = 1) -> None:
        while True:
            try:
                self.cleanup()
            except Exception:
                logger.exception('GIF cleanup failed; it will be retried')
            await asyncio.sleep(interval)

    def close(self) -> None:
        self.db.close()
