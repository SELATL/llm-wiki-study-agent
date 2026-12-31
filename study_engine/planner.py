"""The weekly planner of a course, and the recall exams it schedules 3, 7 and 30 days after a week was studied.

The planner is <course>/planner.md in the vault. A schedule is never stored: it follows from the weeks marked done.
The recalls table in the runtime database holds what was made of it, one row per week, study date and stage."""
import logging
import re
import time
from datetime import date, timedelta

from . import schemas as m
from .core import Error, identifier, note, now, require
from .pipeline import MARK, esc, parse, valid

logger = logging.getLogger(__name__)
NOTE = '{}/planner.md'
STAGES = {3: '3일', 7: '7일', 30: '1개월'}
TABLE = '''CREATE TABLE IF NOT EXISTS recalls (vault TEXT, course TEXT, week INTEGER, studied_on TEXT, stage INTEGER, job_id TEXT, exam_id TEXT,
           tries INTEGER DEFAULT 0, retry_at REAL DEFAULT 0, made_at TEXT, read_at TEXT, PRIMARY KEY (vault, course, week, studied_on, stage));
           CREATE TABLE IF NOT EXISTS lecture_text (id TEXT PRIMARY KEY, text TEXT);'''
# Seconds until a failed exam is tried again. A used-up subscription limit can take hours to come back.
RETRY = (600, 3600, 6 * 3600, 24 * 3600)
# Interruptions that say nothing about the exam itself, so they cost no try.
UNTRIED = ('worker_interrupted', 'queue_timeout')
LECTURES, TEXT_MAX = 5, 300_000
# Share of a job's time that may go to reading lectures not read before. Recognising a scanned one takes about 10 seconds.
READING = .35
STATUS = dict(planned='예정', in_progress='진행중', done='완료')
LEVEL = dict(high='상', medium='중', low='하')


def today():
    return date.today()


def title(recall):
    return f"<{STAGES[recall['stage']]} 액티브 리콜>"


# The planner note

def load(v, course):
    """(raw, meta, body) of the planner; (None, None, '') before it is set up."""
    try:
        raw = v.read(NOTE.format(course))
    except Error as e:
        if e.status == 404:
            return None, None, ''
        raise
    meta, body = parse(m.Planner, raw, 'planner_schema_conflict', 409)
    require(meta['course'] == course, 'planner_schema_conflict', 409)
    return raw, meta, body


def blank(week):
    return m.PlannerWeek(week=week).model_dump()


def shown(meta):
    """Every week up to the chosen count. Weeks beyond it stay in the note, so a smaller count loses nothing."""
    stored = {r['week']: r for r in meta['rows']}
    return [stored.get(n) or blank(n) for n in range(1, meta['weeks'] + 1)]


def store(v, course, raw, meta, body):
    meta = valid(m.Planner, meta, 'validation_error')
    rows = [f"| {r['week']}주차 | {esc(r['progress'])} | {LEVEL.get(r['difficulty'], '')} | {r['studied_on'] or ''} | {STATUS[r['status']]} |" for r in shown(meta)]
    block = '\n'.join([MARK[0], '| 주차 | 진도 | 난이도 | 공부한 날짜 | 상태 |', '|---|---|---|---|---|', *rows, MARK[1]])
    before, begin, rest = body.partition(MARK[0])
    _, end, after = rest.partition(MARK[1])
    # What the student writes around the table stays.
    body = before + block + after if begin and end else (body or f'\n# 플래너\n\n[[{course}/COURSE|과목 안내]]\n') + '\n' + block + '\n'
    data = note(meta, body)
    if data != raw:
        v.write(NOTE.format(course), data, previous=raw)


def set_weeks(p, course, weeks):
    with p.worker.lock:
        p.recover()
        raw, meta, body = load(p.v, course)
        store(p.v, course, raw, (meta or dict(schema_version=1, course=course, rows=[])) | dict(weeks=weeks), body)
    p.worker.check_schedule()
    return view(p, course)


def set_week(p, course, week, changes):
    with p.worker.lock:
        p.recover()
        raw, meta, body = load(p.v, course)
        require(meta and week <= meta['weeks'], 'planner_week_not_found', 404)
        old = next((r for r in meta['rows'] if r['week'] == week), None) or blank(week)
        row, day = old | changes, today().isoformat()
        if row['status'] == 'done':
            row['studied_on'] = row['studied_on'] or day
            if (old['status'], old['studied_on']) != ('done', row['studied_on']):
                row['scheduled_on'] = day
        else:
            row['scheduled_on'] = None
        meta['rows'] = sorted([r for r in meta['rows'] if r['week'] != week] + ([row] if row != blank(week) else []), key=lambda r: r['week'])
        store(p.v, course, raw, meta, body)
    p.worker.check_schedule()
    return view(p, course)


# The schedule

def recalls(row, made, has_lecture):
    """The three recalls of one week with their state. made maps a stage to its row in the recalls table.

    scheduled: its day has not come. due: to be made now. making, ready, retrying, failed: as the table says.
    no_lecture: due, but the course has no lecture to take questions from.
    passed: never made, because its day was over when the week was marked done or a later stage is due as well."""
    if row['status'] != 'done':
        return []
    base, start, day = date.fromisoformat(row['studied_on']), date.fromisoformat(row['scheduled_on']), today()
    days = {stage: base + timedelta(days=stage) for stage in STAGES}
    current = max((stage for stage, due in days.items() if start <= due <= day), default=None)
    found = []
    for stage, due in days.items():
        job = made.get(stage)
        if job and job['exam_id']:
            state = 'ready'
        elif job and job['job_id']:
            state = 'making'
        elif due > day:
            state = 'scheduled'
        elif stage != current:
            state = 'passed'
        elif job and job['tries'] > len(RETRY):
            state = 'failed'
        elif not has_lecture:
            state = 'no_lecture'
        else:
            state = 'retrying' if job and job['tries'] else 'due'
        found.append(dict(stage=stage, due_on=due.isoformat(), state=state, exam_id=job['exam_id'] if job else None))
    return found


def schedule_of(p, course, meta):
    """(week row, its recalls, its table rows by stage) of every shown week."""
    with p.worker.db() as db:
        table = [dict(r) for r in db.execute('SELECT * FROM recalls WHERE vault=? AND course=?', (p.worker.vault, course))]
    has_lecture = any(s['kind'] == 'lecture' and s['record_type'] == 'live' for s in p.sources(course)['sources']) if any(r['status'] == 'done' for r in meta['rows']) else False
    for row in shown(meta):
        made = {t['stage']: t for t in table if (t['week'], t['studied_on']) == (row['week'], row['studied_on'])}
        yield row, recalls(row, made, has_lecture), made


def view(p, course):
    with p.worker.lock:
        p.recover()
        _, meta, _ = load(p.v, course)
        if not meta:
            return dict(weeks=None, rows=[])
        return dict(weeks=meta['weeks'], rows=[{k: v for k, v in row.items() if k != 'scheduled_on'} | dict(recalls=found) for row, found, _ in schedule_of(p, course, meta)])


def schedule(p):
    """Queues the next recall exam that is due. One at a time and only while nothing else waits, so the student's own requests go first."""
    w = p.worker
    with w.lock:
        p.recover()
        with w.db() as db:
            if db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running')").fetchone():
                return
        for course in p.v.registry().values():
            if course.archived:
                continue
            try:
                _, meta, _ = load(p.v, course.id)
            except Error as e:
                logger.warning('planner of %s left alone: %s', course.id, e.body['code'])
                continue
            for row, found, made in schedule_of(p, course.id, meta) if meta else ():
                for r in found:
                    if r['state'] == 'due' or (r['state'] == 'retrying' and made[r['stage']]['retry_at'] <= time.time()):
                        if start(p, course.id, dict(week=row['week'], stage=r['stage'], studied_on=row['studied_on'])):
                            return


def start(p, course, recall):
    """Queues one recall exam. False when the vault has it already, as after the runtime database was lost."""
    key = (p.worker.vault, course, recall['week'], recall['studied_on'], recall['stage'])
    exam = next((e for e, _ in p.listed(course, 'exam') if e['recall'] == recall), None)
    jid = None if exam else identifier('job')
    with p.worker.db() as db:
        db.execute('INSERT OR IGNORE INTO recalls (vault, course, week, studied_on, stage) VALUES (?,?,?,?,?)', key)
        db.execute('UPDATE recalls SET job_id=?, exam_id=?, made_at=?, read_at=? WHERE vault=? AND course=? AND week=? AND studied_on=? AND stage=?',
                   (jid, exam and exam['id'], exam and exam['created_at'], exam and now(), *key))
        if jid:
            p.worker.insert(db, jid, dict(skill='examiner', course=course, record_type='live', output_id=identifier('exam'), recall=recall))
    return bool(jid)


def settle(db, jid, result, error):
    """Records how a recall exam's job ended. Any other job matches no row."""
    if result:
        db.execute('UPDATE recalls SET job_id=NULL, exam_id=?, made_at=? WHERE job_id=?', (result['artifacts'][0]['id'] if result['artifacts'] else None, now(), jid))
        return
    row = db.execute('SELECT tries FROM recalls WHERE job_id=?', (jid,)).fetchone()
    if row:
        counted = error['code'] not in UNTRIED
        wait = RETRY[min(row['tries'], len(RETRY) - 1)] if counted else 0
        db.execute('UPDATE recalls SET job_id=NULL, tries=tries+?, retry_at=? WHERE job_id=?', (counted, time.time() + wait, jid))


# The exam

def texts(p, course, files, deadline):
    """The text of each lecture by id, kept in the runtime database so a scan is recognised once. Those the time runs out for are left to the next exam."""
    with p.worker.db() as db:
        known = {i: t for i, t in db.execute('SELECT id, text FROM lecture_text') if i in {f['id'] for f in files}}
    stop = time.monotonic() + READING * (deadline - time.monotonic())
    for f in files:
        if f['id'] in known or time.monotonic() > stop:
            continue
        try:
            read, _ = p.lectures(course, 'live', [f['id']], deadline)
        except Error as e:
            if e.body['code'] != 'lecture_unreadable':
                raise
            continue
        known[f['id']] = ' '.join(s['text'] for s in read[0]['segments']).lower()
        with p.worker.db() as db:
            db.execute('INSERT OR REPLACE INTO lecture_text VALUES (?,?)', (f['id'], known[f['id']]))
    return known


def relevance(topics, found):
    """How much each lecture says about the topics. A word counts in total once, shared among the lectures by how often each uses it, so words every lecture uses decide little."""
    scores = dict.fromkeys(found, 0)
    for word in {w for t in topics for w in re.findall(r'[0-9a-z가-힣]{2,}', t.lower())}:
        # Drop Korean particles from the end until a lecture knows the word: 비퍼의 -> 비퍼.
        while not any(word in t for t in found.values()) and len(word) > 2:
            word = word[:-1]
        uses = {i: t.count(word) for i, t in found.items()}
        for i, n in uses.items():
            scores[i] += n / (sum(uses.values()) or 1)
    return scores


def lectures(p, course, issues, progress, deadline):
    """The lectures a recall exam draws on: those that say most about the week's progress and the open weaknesses, else the newest."""
    with p.worker.lock:
        files = sorted((s for s in p.sources(course)['sources'] if s['kind'] == 'lecture' and s['record_type'] == 'live'), key=lambda f: f['modified_at'], reverse=True)
        exams = {e['id']: e['lecture_ids'] for e, _ in p.listed(course, 'exam')}
        graded = {f['id']: exams.get(f['exam_id'], []) for f, _ in p.listed(course, 'fb')}
    # Each weakness points at the lectures used where it showed.
    scores = dict.fromkeys((f['id'] for f in files), 0)
    with p.worker.db() as db:
        for issue in issues:
            used = {i for fb in issue['feedback_ids'] for i in graded.get(fb, [])} | {i for c in issue['chats'] for t in p.worker.chat_turns(db, c['chat_id']) for i in t['source_ids']}
            for i in used & set(scores):
                scores[i] += 1 / len(used)
    topics = [progress, *(i['title'] for i in issues)]
    named = {f['id']: (f['original_name'] or '').rpartition('.')[0].lower() for f in files}
    for found in (named, texts(p, course, files, deadline)):
        for i, n in relevance(topics, found).items():
            scores[i] += n
    best = [f['id'] for f in sorted(files, key=lambda f: scores[f['id']], reverse=True) if scores[f['id']] or not any(scores.values())]
    chosen, paths, size = [], {}, 0
    for i in best:
        try:
            read, path = p.lectures(course, 'live', [i], deadline)
        except Error as e:
            if e.body['code'] != 'lecture_unreadable':
                raise
            continue
        size += sum(len(s['text']) for s in read[0]['segments'])
        if chosen and size > TEXT_MAX:
            break
        chosen += read
        paths |= path
        if len(chosen) == LECTURES:
            break
    require(chosen, 'lecture_unreadable')
    return chosen, paths


def brief(p, course, recall):
    """What the examiner is told about a recall: the stage, the week's progress and the questions its earlier recalls asked."""
    with p.worker.lock:
        _, meta, _ = load(p.v, course)
        row = next((r for r in meta['rows'] if r['week'] == recall['week']), None) if meta else None
        asked = [q['prompt'] for e, _ in p.listed(course, 'exam') if e['recall'] and (e['recall']['week'], e['recall']['studied_on']) == (recall['week'], recall['studied_on']) for q in e['questions']]
    return dict(after=STAGES[recall['stage']], progress=row['progress'] if row else '', difficulty=LEVEL.get(row and row['difficulty'], ''), earlier_questions=asked)


# The inbox

def inbox(p):
    """Recall exams made for courses in view, newest first."""
    courses = {c.id: c.title for c in p.v.registry().values() if not c.archived}
    with p.worker.db() as db:
        rows = [r for r in db.execute('SELECT * FROM recalls WHERE vault=? AND exam_id IS NOT NULL ORDER BY made_at DESC, rowid DESC', (p.worker.vault,)) if r['course'] in courses]
    items = [dict(exam_id=r['exam_id'], course=r['course'], course_title=courses[r['course']], week=r['week'], stage=r['stage'], created_at=r['made_at'], read=r['read_at'] is not None) for r in rows[:50]]
    return dict(unread=sum(r['read_at'] is None for r in rows), items=items)


def mark_read(p, exam_ids):
    with p.worker.db() as db:
        db.executemany('UPDATE recalls SET read_at=? WHERE exam_id=? AND read_at IS NULL', [(now(), i) for i in exam_ids])
    return inbox(p)
