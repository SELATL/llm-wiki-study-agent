import fcntl
import json
import logging
import os
import sqlite3
import stat
import threading
import time
from contextlib import contextmanager

from . import memory, planner
from .core import Error, identifier, now, require

# Requests a chat can hold. An interview keeps its own session in the vault.
CHAT_SKILLS = ('tutor', 'examiner', 'grader', 'notes')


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
        # Set by the app: looks for a recall exam to queue. Runs in the worker thread about once a minute.
        self.schedule = None
        self.next_check = 0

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
            first_chats = not db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_jobs'").fetchone()
            db.executescript('''CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, status TEXT, created REAL, finished REAL, request TEXT, data TEXT);
            CREATE TABLE IF NOT EXISTS intents (id TEXT PRIMARY KEY, result TEXT, files TEXT);
            CREATE TABLE IF NOT EXISTS upload_names (course TEXT, id TEXT, original_name TEXT, PRIMARY KEY (course, id));
            CREATE TABLE IF NOT EXISTS chat_jobs (job_id TEXT PRIMARY KEY, chat_id TEXT, course TEXT, record_type TEXT, vault TEXT);
            CREATE TABLE IF NOT EXISTS chat_memory (chat_id TEXT PRIMARY KEY, seen TEXT, tries INTEGER, done INTEGER, note TEXT);
            CREATE TABLE IF NOT EXISTS memory_lines (vault TEXT, path TEXT, line TEXT, chat_id TEXT, PRIMARY KEY (vault, path, line));''' + planner.TABLE)
            if first_chats:
                self.adopt(db)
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

    @property
    def vault(self):
        """The vault in use, which can change while the app runs. Two vaults may hold a course of the same name, so what was learned in one stays there."""
        return str(self.s.vault)

    def adopt(self, db):
        """Jobs from before chats existed become one chat per course and record type, so they stay visible."""
        chats = {}
        for row in db.execute('SELECT id, request FROM jobs').fetchall():
            req = json.loads(row['request'])
            if req.get('skill') in CHAT_SKILLS:
                key = (req['course'], req['record_type'])
                db.execute('INSERT INTO chat_jobs VALUES (?,?,?,?,?)', (row['id'], chats.setdefault(key, identifier('chat')), *key, self.vault))

    @staticmethod
    def insert(db, jid, req, **extra):
        data = {k: req[k] for k in ('skill', 'course', 'record_type')}
        data.update(job_id=jid, status='queued', created_at=now(), started_at=None, finished_at=None, result=None, error=None, **extra)
        db.execute('INSERT INTO jobs VALUES (?,?,?,NULL,?,?)', (jid, 'queued', time.time(), json.dumps(req), json.dumps(data)))
        return data

    def submit(self, req):
        chat, place = req.pop('chat_id', None), (req['course'], req['record_type'])
        jid = identifier('job')
        if req['skill'] in ('examiner', 'grader', 'notes'):
            req['output_id'] = identifier(dict(examiner='exam', grader='fb', notes='note')[req['skill']])
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            require(not self.stop.is_set() and self.thread and self.thread.is_alive(), 'service_unavailable', 503)
            require(db.execute("SELECT count(*) FROM jobs WHERE status='queued' AND coalesce(json_extract(request, '$.skill'), '')<>'memory'").fetchone()[0] < self.s.queue_size, 'queue_full', 429)
            fresh = chat == 'new'
            if fresh:
                chat = identifier('chat')
            elif chat:
                self.chat_exists(db, chat, *place)
            if chat:
                db.execute('INSERT INTO chat_jobs VALUES (?,?,?,?,?)', (jid, chat, *place, self.vault))
            data = self.insert(db, jid, req, **(dict(chat_id=chat) if chat else {}))
            if fresh and req['record_type'] == 'live':
                memory.queue(self, db, chat)
        self.wake.set()
        return data

    def get(self, jid):
        with self.db() as db:
            row = db.execute('SELECT data FROM jobs WHERE id=?', (jid,)).fetchone()
        require(row is not None, 'job_not_found', 404)
        return json.loads(row['data'])

    def chat_exists(self, db, chat, course, record=None):
        row = db.execute('SELECT course, record_type FROM chat_jobs WHERE chat_id=? AND vault=?', (chat, self.vault)).fetchone()
        require(row and row['course'] == course and record in (None, row['record_type']), 'chat_not_found', 404)

    def chats(self, course):
        """The course's chats, most recently used first. A chat is named by its first request."""
        found = {}
        with self.db() as db:
            for row in db.execute('''SELECT c.chat_id, c.record_type, j.request, j.status, json_extract(j.data, '$.created_at') AS at
                                     FROM chat_jobs c JOIN jobs j ON j.id=c.job_id WHERE c.vault=? AND c.course=? ORDER BY j.created, j.rowid''', (self.vault, course)):
                req = json.loads(row['request'])
                chat = found.pop(row['chat_id'], None) or dict(id=row['chat_id'], record_type=row['record_type'], skill=req['skill'],
                                                               title=' '.join(req.get('prompt', '').split())[:80], turns=0, running=False)
                chat.update(updated_at=row['at'], turns=chat['turns'] + 1, running=chat['running'] or row['status'] in ('queued', 'running'))
                found[chat['id']] = chat
        return list(reversed(found.values()))

    @staticmethod
    def chat_turns(db, chat):
        turns = []
        for row in db.execute('SELECT request, data FROM chat_jobs c JOIN jobs j ON j.id=c.job_id WHERE c.chat_id=? ORDER BY j.created, j.rowid', (chat,)):
            req = json.loads(row['request'])
            attached = [path.rsplit('/', 1)[-1].rsplit('.', 1)[0] for path in req.get('attachment_paths', [])]
            turns.append(dict(job=json.loads(row['data']), prompt=req.get('prompt'), exam_id=req.get('exam_id'), source_ids=req.get('lecture_ids') or attached))
        return turns

    def chat(self, course, chat):
        """Every request of a chat with its job, oldest first."""
        with self.db() as db:
            self.chat_exists(db, chat, course)
            return dict(id=chat, turns=self.chat_turns(db, chat))

    def chat_of(self, jid):
        with self.db() as db:
            row = db.execute('SELECT chat_id FROM chat_jobs WHERE job_id=?', (jid,)).fetchone()
        return row and row['chat_id']

    def answered(self, chat, limit):
        """(request, job) of the latest finished requests in a chat, newest first."""
        with self.db() as db:
            rows = db.execute("""SELECT j.request, j.data FROM chat_jobs c JOIN jobs j ON j.id=c.job_id WHERE c.chat_id=? AND j.status='succeeded'
                                 ORDER BY j.created DESC, j.rowid DESC LIMIT ?""", (chat, limit)).fetchall()
        return [(json.loads(r['request']), json.loads(r['data'])) for r in rows]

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
        planner.settle(db, row['id'], result, error)
        # In the same transaction, so no final grading of the student's own work misses the weakness wiki.
        if status == 'succeeded' and result['grading_status'] == 'graded' and data['record_type'] == 'live':
            Worker.insert(db, identifier('job'), dict(skill='wiki_curator', course=data['course'], record_type='live', feedback_id=result['artifacts'][0]['id']))

    def check_schedule(self):
        self.next_check = 0
        self.wake.set()

    def loop(self):
        while not self.stop.is_set():
            try:
                if self.schedule and time.monotonic() >= self.next_check:
                    self.next_check = time.monotonic() + 60
                    self.schedule()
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
            db.execute('DELETE FROM jobs WHERE finished<? AND id NOT IN (SELECT id FROM intents) AND id NOT IN (SELECT job_id FROM chat_jobs)', (clock - 7 * 86400,))
            for stale in db.execute("SELECT * FROM jobs WHERE status='queued' AND created<=?", (clock - self.s.queue_timeout,)):
                self.finish(db, stale, 'timed_out', error=Error('queue_timeout').body)
            # A chat summary waits for every request the student is waiting on.
            row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY coalesce(json_extract(request, '$.skill'), '')='memory', created, id LIMIT 1").fetchone()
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
