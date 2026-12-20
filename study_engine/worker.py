import fcntl
import json
import logging
import os
import sqlite3
import stat
import threading
import time
from contextlib import contextmanager

from .core import Error, identifier, now, require


class Worker:
    def __init__(self, settings, execute, recover):
        self.s = settings
        self.execute = execute
        self.recover = recover
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.owner = None

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.s.runtime / 'jobs.sqlite3')
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def start(self):
        self.s.runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(self.s.runtime.resolve() == self.s.runtime, 'service_unavailable', 503)
        self.owner = os.open(self.s.runtime / 'worker.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        lock_stat = os.fstat(self.owner)
        require(stat.S_ISREG(lock_stat.st_mode) and lock_stat.st_nlink == 1, 'service_unavailable', 503)
        fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ('jobs.sqlite3', 'jobs.sqlite3-shm', 'jobs.sqlite3-wal'):
            path = self.s.runtime / name
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'service_unavailable', 503)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, status TEXT, created REAL, finished REAL, request TEXT, data TEXT);
            CREATE TABLE IF NOT EXISTS intents (id TEXT PRIMARY KEY, result TEXT, files TEXT);
            CREATE TABLE IF NOT EXISTS upload_names (course TEXT, id TEXT, original_name TEXT, PRIMARY KEY (course, id));''')
        try:
            self.recover()
        except Error as e:
            if e.body['code'] != 'wiki_recovery_conflict':
                raise
        with self.db() as db:
            for row in db.execute("SELECT * FROM jobs WHERE status='running' AND id NOT IN (SELECT id FROM intents)"):
                self.finish(db, row, 'failed', error=Error('worker_interrupted').body)
        self.stop.clear()
        self.thread = threading.Thread(target=self.loop, daemon=True, name='study-worker')
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.thread:
            self.thread.join(5)
            if self.thread.is_alive():
                return
        if self.owner is not None:
            os.close(self.owner)
            self.owner = None

    def submit(self, req):
        jid = identifier('job')
        data = {k: req[k] for k in ('skill', 'course', 'record_type')}
        data.update(job_id=jid, status='queued', created_at=now(), started_at=None, finished_at=None, result=None, error=None)
        if req['skill'] in ('examiner', 'grader', 'notes'):
            req['output_id'] = identifier(dict(examiner='exam', grader='fb', notes='note')[req['skill']])
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            require(not self.stop.is_set() and self.thread and self.thread.is_alive(), 'service_unavailable', 503)
            require(db.execute("SELECT count(*) FROM jobs WHERE status='queued'").fetchone()[0] < self.s.queue_size, 'queue_full', 429)
            db.execute('INSERT INTO jobs VALUES (?,?,?,NULL,?,?)', (jid, 'queued', time.time(), json.dumps(req), json.dumps(data)))
        self.wake.set()
        return data

    def get(self, jid):
        with self.db() as db:
            row = db.execute('SELECT data FROM jobs WHERE id=?', (jid,)).fetchone()
        require(row is not None, 'job_not_found', 404)
        return json.loads(row['data'])

    def keep_rejected(self, jid, exc):
        """Save the model output a check refused, newest 20 only, so the failing field can be read after the fact."""
        folder = self.s.runtime / 'rejected'
        folder.mkdir(mode=0o700, exist_ok=True)
        (folder / f'{jid}.json').write_text(json.dumps(dict(error=exc.body, output=exc.rejected), ensure_ascii=False, indent=1))
        for old in sorted(folder.glob('*.json'), key=lambda f: f.stat().st_mtime)[:-20]:
            old.unlink()
        logging.getLogger(__name__).error('job %s %s: %s (output kept in rejected/%s.json)', jid, exc.body['code'], json.dumps(exc.body['details'], ensure_ascii=False), jid)

    @staticmethod
    def finish(db, row, status, result=None, error=None):
        data = json.loads(row['data'])
        data.update(status=status, finished_at=now(), result=result, error=error)
        db.execute('UPDATE jobs SET status=?, finished=?, data=? WHERE id=?', (status, time.time(), json.dumps(data), row['id']))

    def loop(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception:
                logging.getLogger(__name__).error('worker tick failed')
                self.stop.wait(.25)
            self.wake.wait(.05)
            self.wake.clear()

    def tick(self):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            clock = time.time()
            db.execute('DELETE FROM jobs WHERE finished<? AND id NOT IN (SELECT id FROM intents)', (clock - 7 * 86400,))
            for stale in db.execute("SELECT * FROM jobs WHERE status='queued' AND created<=?", (clock - self.s.queue_timeout,)):
                self.finish(db, stale, 'timed_out', error=Error('queue_timeout').body)
            row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created,id LIMIT 1").fetchone()
            if not row or self.stop.is_set():
                return
            data = json.loads(row['data'])
            data.update(status='running', started_at=now())
            db.execute("UPDATE jobs SET status='running',data=? WHERE id=?", (json.dumps(data), row['id']))
        try:
            result = self.execute(row['id'], json.loads(row['request']), time.monotonic() + self.s.timeout)
            status, error = 'succeeded', None
        except Error as exc:
            result, error = None, exc.body
            status = 'timed_out' if error['code'] == 'execution_timeout' else 'failed'
            if exc.rejected is not None:
                self.keep_rejected(row['id'], exc)
        except Exception:
            logging.getLogger(__name__).error('job failed unexpectedly')
            result, status, error = None, 'failed', Error('service_unavailable', 503).body
        with self.db() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (row['id'],)).fetchone()
            if row['status'] == 'running' and not db.execute('SELECT 1 FROM intents WHERE id=?', (row['id'],)).fetchone():
                self.finish(db, row, status, result, error)
