import json
import sqlite3
import threading
from datetime import datetime, timezone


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
