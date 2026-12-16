import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

MEDIA_FILE_EXTS = {
    '.mp4', '.mkv', '.webm', '.mov', '.m4v', '.flv', '.ts', '.avi',
    '.mp3', '.wav', '.flac', '.m4a', '.aac', '.ogg',
}


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.db.commit()
        for job in self.all():
            if job['status'] in ('queued', 'running', 'cancelling'):
                self.update(job['id'], status='interrupted', error='上次运行意外结束，可重试；原有文件已保留。')
            elif job['status'] == 'completed' and job.get('files'):
                self._repair_legacy_paths(job)

    def _repair_legacy_paths(self, job):
        """Auto-heal corrupted Windows GBK/mojibake file paths from v2.0.1 using real files in job['directory']."""
        files = job.get('files') or []
        needs_repair = any(('\ufffd' in str(f)) or (not Path(str(f)).exists()) for f in files)
        if not needs_repair:
            return
        job_dir_raw = job.get('directory') or ''
        if not job_dir_raw:
            return
        job_dir = Path(job_dir_raw)
        if not job_dir.is_dir():
            return
        try:
            disk_files = sorted(
                (str(p) for p in job_dir.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_FILE_EXTS),
                key=lambda s: Path(s).stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        if not disk_files:
            return
        patch = {'files': disk_files}
        meta = dict(job.get('metadata') or {})
        title = str(meta.get('title') or '')
        if '\ufffd' in title:
            stem = Path(disk_files[0]).stem
            cleaned = re.sub(r'\s*\[[^\]]+\]\s*$', '', stem).strip()
            if cleaned:
                meta['title'] = cleaned
                patch['metadata'] = meta
        self.update(job['id'], **patch)

    def all(self):
        with self.lock:
            rows = self.db.execute('SELECT data FROM jobs ORDER BY rowid DESC').fetchall()
        return [json.loads(row[0]) for row in rows]

    def get(self, job_id):
        with self.lock:
            row = self.db.execute('SELECT data FROM jobs WHERE id=?', (job_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def add(self, job):
        with self.lock:
            self.db.execute('INSERT INTO jobs VALUES (?,?)', (job['id'], json.dumps(job)))
            self.db.commit()
        return job

    def update(self, job_id, **fields):
        with self.lock:
            job = self.get(job_id)
            job.update(fields, updated_at=now())
            self.db.execute('UPDATE jobs SET data=? WHERE id=?', (json.dumps(job), job_id))
            self.db.commit()
        return job

    def setting(self, key, value=None):
        with self.lock:
            if value is not None:
                self.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, json.dumps(value)))
                self.db.commit()
            row = self.db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else None
