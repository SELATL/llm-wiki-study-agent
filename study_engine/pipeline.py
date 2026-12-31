import json
import logging
import re
import time
import hashlib

from pydantic import ValidationError

from . import runner, schemas as m, visualization
from .core import Error, KINDS, MEDIA, RECORDS, ROLES, UUID, course_path, note, now, require, split_note

logger = logging.getLogger(__name__)
LOG = '00_System/weakness_log.md'
# Shown beside an entry's status when the student changed how much to review it.
WANTED = dict(high=' · 복습 상', medium='', low=' · 복습 하')
MARK = ('<!-- engine:begin -->', '<!-- engine:end -->')


def esc(s):
    safe = ' '.join(s.split()).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return re.sub(r'([\\`*_{}\[\]()#!|~])', r'\\\1', safe)


def safe_markdown(md):
    """Model-written Markdown kept as Markdown. Obsidian renders raw HTML and remote images, so neither survives;
    a level-1 heading becomes level 2 because the note's title is its only level-1 heading."""
    md = re.sub(r'!\[([^\]\n]*)\]\([^)\n]*\)', r'\1', md).replace('<', '&lt;')
    return re.sub(r'^# ', '## ', md.strip(), flags=re.M)


def valid(cls, data, code='runner_output_invalid', status=422):
    try:
        obj = cls.model_validate(data)
        require(type(data.get('schema_version', 1)) is int, code, status)
        return obj.model_dump()
    except ValidationError as e:
        problems = [dict(at='.'.join(map(str, x['loc'])), why=x['type']) for x in e.errors()[:10]]
        raise Error(code, status, dict(problems=problems), rejected=data) from None
    except AttributeError:
        raise Error(code, status, rejected=data) from None


def parse(cls, raw, code='validation_error', status=422):
    try:
        meta, body = split_note(raw)
        return valid(cls, meta, code, status), body
    except Error:
        raise
    except Exception:
        raise Error(code, status) from None


def unique(rows, key):
    values = [r[key] for r in rows]
    return len(values) == len(set(values))


# Recognised lecture text below this confidence is noise. A graded submission keeps media_child's stricter check.
OCR_FLOOR = 30
# Characters of a chat sent along with its next request, well inside the runner's 1 MiB input limit.
CONVERSATION_MAX = 100_000


def readable(rows):
    """(usable segments, locators of the pages that could not be read) from extracted rows."""
    good, bad = [], []
    for row in rows:
        if (not row['text'].strip() or '\ufffd' in row['text']
                or (row.get('ocr_confidence') is not None and row['ocr_confidence'] < OCR_FLOOR)):
            bad.append(row['locator'])
        else:
            good.append(dict(locator=row['locator'], text=row['text']))
    return good, bad if rows else ['all']


def referenced(ref, segments):
    return any(ref['locator'] == s['locator'] and ' '.join(ref['quote'].split()) in ' '.join(s['text'].split()) for s in segments)


def artifact(course, path, kind, id_=None):
    return dict(kind=kind, id=id_, scope='course' if course else 'vault', path=path, media_type='text/markdown', download_url=f'/api/courses/{course}/files/{path}' if course else None)


def output(assets=(), changed=False, status=None, **extra):
    return dict(artifacts=list(assets), changed=changed, grading_status=status, **extra)


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def logkey(e):
    return tuple(e[k] for k in ('course', 'record_type', 'feedback_id', 'kind', 'issue_id'))


class Pipeline:
    def __init__(self, settings, vault):
        self.s, self.v = settings, vault
        self.extracted = {}

    def commit(self, jid, result, updates):
        if not updates:
            return result
        rows = [[path, digest(old), digest(data), data.decode()] for path, old, data in updates]
        with self.worker.db() as db:
            db.execute('INSERT INTO intents VALUES (?,?,?)', (jid, json.dumps(result), json.dumps(rows)))
        self.recover()
        return result

    def recover(self):
        with self.worker.lock, self.worker.db() as db:
            for intent in list(db.execute('SELECT * FROM intents ORDER BY rowid')):
                pending = []
                for i, (path, old, target, data) in enumerate(json.loads(intent['files'])):
                    temp = f'.engine-{intent["id"]}-{i}'
                    try:
                        current = self.v.read_publication(path, temp, target) if old is None else self.v.read(path)
                    except Error as exc:
                        if exc.status != 404:
                            raise Error('wiki_recovery_conflict', 503) from None
                        current = None
                    h = digest(current)
                    require(h in (target, old), 'wiki_recovery_conflict', 503)
                    pending.append((path, current, data.encode() if h != target else None, temp, old, target))
                for path, current, data, temp, old, target in pending:
                    if data is not None:
                        self.v.write(path, data, previous=current, temporary=temp)
                    elif old is None:
                        try:
                            self.v.read_publication(path, temp, target, finish=True)
                        except Error:
                            raise Error('wiki_recovery_conflict', 503) from None
                    else:
                        with self.v.parent(path) as (fd, _):
                            import os
                            try:
                                os.unlink(temp, dir_fd=fd)
                            except FileNotFoundError:
                                pass
                row = db.execute('SELECT * FROM jobs WHERE id=?', (intent['id'],)).fetchone()
                self.worker.finish(db, row, 'succeeded', json.loads(intent['result']))
                db.execute('DELETE FROM intents WHERE id=?', (intent['id'],))

    def stored(self, course, record, asset_id, prefix):
        cls = m.Exam if prefix == 'exam' else m.Feedback
        rel, data = self.v.find(course, record, asset_id, prefix)
        result, _ = parse(cls, data)
        require((result['course'], result['record_type'], result['id']) == (course, record, asset_id))
        return rel, result

    def listed(self, course, prefix):
        # One bad file must not hide the rest of the list: skip it and log only its name.
        cls = m.Exam if prefix == 'exam' else m.Feedback
        found = []
        for record in RECORDS:
            folder = f'{ROLES[prefix]}/{record}'
            try:
                names = self.v.names(f'{course}/{folder}')
            except Error as exc:
                if exc.status != 404:
                    logger.warning('skipped unreadable folder %s', folder)
                continue
            for name in names:
                if not (match := re.fullmatch(rf'({prefix}-{UUID})\.md', name)):
                    continue
                try:
                    meta, _ = parse(cls, self.v.read(f'{course}/{folder}/{name}'))
                    require((meta['course'], meta['record_type'], meta['id']) == (course, record, match[1]))
                except Error:
                    logger.warning('skipped unreadable %s', name)
                    continue
                found.append((meta, artifact(course, f'{folder}/{name}', prefix)['download_url']))
        return sorted(found, key=lambda x: (x[0]['created_at'], x[0]['id']))

    def exams(self, course):
        feedbacks = {}
        for fb, url in self.listed(course, 'fb'):
            row = {k: fb[k] for k in ('id', 'submission_id', 'created_at', 'status', 'total_awarded', 'total_possible')}
            feedbacks.setdefault((fb['record_type'], fb['exam_id']), []).append(row | dict(download_url=url))
        exams = []
        for e, url in self.listed(course, 'exam'):
            total = sum(c['points'] for q in e['questions'] for c in q['criteria'])
            exams.append(dict(id=e['id'], record_type=e['record_type'], created_at=e['created_at'], question_count=len(e['questions']), total_possible=total,
                              download_url=url, recall=e['recall'], feedbacks=feedbacks.get((e['record_type'], e['id']), [])))
        return dict(exams=exams)

    def name(self, course, exam):
        """What the dashboard calls an exam: a recall by its title, any other by its place among the course's exams of the same record type."""
        if exam['recall']:
            from .planner import title
            return dict(title=title(exam['recall']))
        rounds = [e['id'] for e, _ in self.listed(course, 'exam') if e['record_type'] == exam['record_type'] and not e['recall']]
        return dict(round=rounds.index(exam['id']) + 1)

    def sources(self, course):
        # Read-only view of the course's lecture and submission files; like listed, a bad entry is skipped and logged.
        with self.worker.db() as db:
            names = dict(db.execute('SELECT id, original_name FROM upload_names WHERE course=?', (course,)).fetchall())
        found = []
        for prefix, kind in (('lec', 'lecture'), ('sub', 'submission')):
            for record in RECORDS:
                folder = f'{ROLES[prefix]}/{record}'
                try:
                    entries = self.v.names(f'{course}/{folder}')
                except Error as exc:
                    if exc.status != 404:
                        logger.warning('skipped unreadable folder %s', folder)
                    continue
                for name in entries:
                    if not (match := re.fullmatch(rf'({prefix}-{UUID})\.(pdf|jpg|png|txt|md)', name)):
                        continue
                    path = f'{folder}/{name}'
                    try:
                        info = self.v.stat(f'{course}/{path}')
                    except Error:
                        logger.warning('skipped unreadable %s', name)
                        continue
                    id_, ext = match.groups()
                    found.append(dict(id=id_, kind=kind, record_type=record, path=path, media_type=MEDIA[ext], size_bytes=info.st_size,
                                      modified_at=now(info.st_mtime),
                                      original_name=names.get(id_), download_url=f'/api/courses/{course}/files/{path}' if ext in ('md', 'pdf') else None))
        return dict(sources=sorted(found, key=lambda x: (x['modified_at'], x['id'])))

    def snapshot(self, course):
        paths = {k: f'{course}/05_Wiki/{k}.md' for k in KINDS} | {'log': LOG}
        stored = {}
        seen = set()
        for kind, path in paths.items():
            raw = self.v.read(path)
            meta, body = parse(m.Log if kind == 'log' else m.Wiki, raw, 'wiki_schema_conflict', 409)
            lines = body.split('\n')
            require(all(lines.count(x) == 1 for x in MARK) and lines.index(MARK[0]) < lines.index(MARK[1]), 'wiki_schema_conflict', 409)
            if kind == 'log':
                require(len({logkey(e) for e in meta['entries']}) == len(meta['entries']) and all(e['question_ids'] == sorted(set(e['question_ids'])) for e in meta['entries']), 'wiki_schema_conflict', 409)
            else:
                require(meta['course'] == course and meta['kind'] == kind, 'wiki_schema_conflict', 409)
                for row in meta['issues']:
                    key = (row['record_type'], row['issue_id'])
                    require(key not in seen and row['feedback_ids'] == sorted(set(row['feedback_ids'])), 'wiki_schema_conflict', 409)
                    seen.add(key)
            stored[kind] = (path, raw, meta, lines)
        ledger = {}
        for e in stored['log'][2]['entries']:
            if e['course'] == course:
                ledger.setdefault((e['record_type'], e['kind'], e['issue_id']), set()).add(e['feedback_id'])
        for k in KINDS:
            for row in stored[k][2]['issues']:
                key = (row['record_type'], k, row['issue_id'])
                require(set(row['feedback_ids']) == ledger.pop(key, set()), 'wiki_schema_conflict', 409)
        require(not ledger, 'wiki_schema_conflict', 409)
        return stored

    def stats(self, course, snapshot):
        cache = {}
        answer = dict(schema_version=1, course=course)
        for k in KINDS:
            answer[k] = []
            for row in sorted(snapshot[k][2]['issues'], key=lambda r: (r['record_type'], r['issue_id'])):
                subs = set()
                for fid in row['feedback_ids']:
                    key = (row['record_type'], fid)
                    if key not in cache:
                        try:
                            cache[key] = self.stored(course, *key, 'fb')[1]['submission_id']
                        except Error:
                            # A ledger/wiki reference without a valid stored feedback is a wiki conflict, not a missing course.
                            raise Error('wiki_schema_conflict', 409) from None
                    subs.add(cache[key])
                answer[k].append(dict(**row, count=len(row['feedback_ids']), distinct_submission_count=len(subs), is_recurring=k == 'recurring_mistakes' and len(subs) >= 2 or bool(row['chats']) and len(row['chats']) + len(subs) >= 2))
        return answer

    def render_wiki(self, course, snap):
        """The file updates that store a changed snapshot."""
        ledger = snap['log'][2]['entries']
        stats = self.stats(course, snap)
        updates = []
        for k, (path, old, meta, lines) in snap.items():
            if k != 'log':
                meta['issues'].sort(key=lambda r: (r['record_type'], r['issue_id']))
            rendered = []
            for rtype, label in [('sample', '샘플 · 가상 기록'), ('live', '실기록')]:
                rendered += [f'## {label}', '']
                if k == 'log':
                    rows = [e for e in ledger if e['record_type'] == rtype]
                    if rows:
                        rendered += ['| 과목 | 분류 | 항목 | 피드백 | 문항 | 관측 시각 (UTC) |', '|---|---|---|---|---|---|']
                        for e in rows:
                            rendered.append(f"| `{e['course']}` | `{e['kind']}` | `{e['issue_id']}` | [[{e['course']}/04_Feedback/{rtype}/{e['feedback_id']}\\|피드백]] | `{', '.join(e['question_ids'])}` | `{e['observed_at']}` |")
                    else:
                        rendered.append('관측 없음.')
                else:
                    rows = [r for r in stats[k] if r['record_type'] == rtype]
                    if rows:
                        rendered += ['| 항목 | 상태 | 관측 상태 | 근거 |', '|---|---|---|---|']
                        for row in rows:
                            seen = row['distinct_submission_count'] + len(row['chats'])
                            state = '반복' if row['is_recurring'] else '단일 관측' if seen == 1 else '미관측' if not seen else '복수 관측'
                            links = ', '.join(f'[[{course}/04_Feedback/{rtype}/{i}\\|피드백]]' for i in row['feedback_ids'])
                            links = ', '.join(filter(None, [links, *(f"[[{course}/08_Chats/{rtype}/{c['chat_id']}\\|대화]] “{esc(c['quote'])}”" for c in row['chats'])]))
                            chats = f", 대화 {len(row['chats'])}건" if row['chats'] else ''
                            rendered.append(f"| `{row['issue_id']}` — {esc(row['title'])} | {row['status']}{WANTED[row['priority']]} | {state} (피드백 {row['count']}건, 제출 {row['distinct_submission_count']}건{chats}) | {links} |")
                    else:
                        rendered.append('등록된 항목 없음.')
                rendered.append('')
            a, b = (lines.index(mark) for mark in MARK)
            data = note(meta, '\n'.join(lines[:a+1] + rendered[:-1] + lines[b:]))
            if data != old:
                updates.append((path, old, data))
        return updates

    def prioritize(self, course, record, issue_id, priority):
        """Stores how much the student wants one weakness reviewed."""
        with self.worker.lock:
            self.recover()
            snap = self.snapshot(course)
            row = next((r for k in KINDS for r in snap[k][2]['issues'] if (r['record_type'], r['issue_id']) == (record, issue_id)), None)
            require(row, 'issue_not_found', 404)
            if row['priority'] != priority:
                row['priority'] = priority
                for path, old, data in self.render_wiki(course, snap):
                    self.v.write(path, data, previous=old)
            return dict(issue_id=issue_id, record_type=record, priority=priority)

    def check_execution(self, deadline):
        require(time.monotonic() < deadline, 'execution_timeout')
        require(not self.worker.stop.is_set(), 'worker_interrupted')

    def curation(self, jid, course, record, feedback_id, deadline):
        _, fb = self.stored(course, record, feedback_id, 'fb')
        require(fb['status'] == 'graded', 'feedback_not_final')
        _, exam = self.stored(course, record, fb['exam_id'], 'exam')
        self.v.find(course, record, fb['submission_id'], 'sub')
        total = self.check_awards(exam, fb['items'], 'validation_error')
        marks = [a['awarded'] for i in fb['items'] for a in i['awards']]
        require(None not in marks and sum(marks) == fb['total_awarded'] and total == fb['total_possible'] and not fb['review_reasons'] and self.tags(fb['items']) == fb['misconception_tags'])
        observed = {}
        for item in fb['items']:
            require(unique(item['issues'], 'issue_id'))
            for issue in item['issues']:
                key = issue['issue_id']
                rec, qs = observed.setdefault(key, (issue, set()))
                require(rec['kind'] == issue['kind'], 'curation_conflict', 409)
                qs.add(item['question_id'])
        snap = self.snapshot(course)
        ledger = snap['log'][2]['entries']
        new = [dict(course=course, record_type=record, kind=i['kind'], issue_id=i['issue_id'], feedback_id=feedback_id, question_ids=sorted(qs), observed_at=fb['created_at']) for i, qs in observed.values()]
        existing = [e for e in ledger if (e['course'], e['record_type'], e['feedback_id']) == (course, record, feedback_id)]
        assets = [artifact(course, f'05_Wiki/{k}.md', 'wiki') for k in KINDS] + [artifact(None, LOG, 'weakness_log')]
        if existing or not new:
            require(sorted(existing, key=logkey) == sorted(new, key=logkey), 'curation_conflict', 409)
            self.check_execution(deadline)
            return output(assets)
        for key, (issue, _) in observed.items():
            kind = issue['kind']
            for k in KINDS:
                rows = snap[k][2]['issues']
                row = next((r for r in rows if (r['record_type'], r['issue_id']) == (record, key)), None)
                if row:
                    require(k == kind, 'curation_conflict', 409)
                    row['feedback_ids'] = sorted(set(row['feedback_ids']) | {feedback_id})
                    if row['status'] == 'resolved':
                        row['status'] = 'open'
                    break
            else:
                snap[kind][2]['issues'].append(dict(issue_id=key, title=issue['title'], record_type=record, origin='curator', status='open', notes='', feedback_ids=[feedback_id], chats=[], priority='medium'))
        ledger.extend(new)
        ledger.sort(key=logkey)
        self.check_execution(deadline)
        return self.commit(jid, output(assets, True), self.render_wiki(course, snap))

    def extract(self, path, raw, deadline):
        # Recognising a picture-only PDF takes seconds, and every question about it needs the same text.
        key = (path.rsplit('.', 1)[-1], digest(raw))
        if key not in self.extracted:
            result = runner.media(self.s, self.worker.stop, 'extract', key[0], raw, deadline)
            if not all(row['text'].strip() for row in result['segments']):
                return result
            if len(self.extracted) >= 64:
                self.extracted.pop(next(iter(self.extracted)))
            self.extracted[key] = result
        return self.extracted[key]

    def conversation(self, jid, course, record):
        """The latest earlier requests of this job's chat. Read when the job runs, so a request sent while
        the previous one was still running sees its result."""
        return self.recall(self.worker.chat_of(jid), course, record, 10)

    def recall(self, chat, course, record, limit=1000):
        """A chat's finished requests with what each produced, oldest first. The oldest are left out
        beyond CONVERSATION_MAX characters, as is a result whose file is gone or no longer readable."""
        turns, room = [], CONVERSATION_MAX
        for req, job in self.worker.answered(chat, limit):
            try:
                turn = dict(skill=req['skill'], prompt=req.get('prompt', '')) | self.produced(course, record, req, job['result'])
            except Error:
                continue
            room -= len(json.dumps(turn, ensure_ascii=False))
            if room < 0:
                break
            turns.insert(0, turn)
        return turns

    def produced(self, course, record, req, result):
        """What a finished chat request made, as a later request of the chat sees it."""
        def questions(exam):
            return [dict(id=q['id'], prompt=q['prompt'], criteria=q['criteria']) for q in exam['questions']]

        if req['skill'] == 'tutor':
            return dict(answer=visualization.IMAGE.sub(r'[그림: \1]', result['answer']))
        made = result['artifacts'][0]['id']
        with self.worker.lock:
            if req['skill'] == 'notes':
                _, raw = self.v.find(course, record, made, 'note')
                return dict(note=raw.decode('utf-8', 'replace').partition('\n---\n')[2].strip())
            exam_id = made if req['skill'] == 'examiner' else req['exam_id']
            _, exam = self.stored(course, record, exam_id, 'exam')
            seen = dict(exam=self.name(course, exam) | dict(questions=questions(exam)))
            if req['skill'] == 'grader':
                _, fb = self.stored(course, record, made, 'fb')
                seen['feedback'] = {k: fb[k] for k in ('status', 'total_awarded', 'total_possible', 'review_reasons')} | dict(
                    items=[dict(question_id=i['question_id'], student_answer=[r['quote'] for r in i['answer_refs']], awards=i['awards'], comment=i['comment']) for i in fb['items']])
            return seen

    def lectures(self, course, record, ids, deadline):
        result, paths = [], {}
        for i in ids:
            path, data = self.v.find(course, record, i, 'lec')
            try:
                x = self.extract(path, data, deadline)
            except Error as e:
                if e.body['code'] in ('execution_timeout', 'worker_interrupted', 'runner_output_limit'):
                    raise
                raise Error('lecture_unreadable') from None
            segments, unreadable = readable(x['segments'])
            require(segments, 'lecture_unreadable')
            result.append(dict(id=i, segments=segments, unreadable=unreadable))
            paths[i] = path
        return result, paths

    @staticmethod
    def skipped(lectures):
        """A line for the student when some lecture pages could not be read, else nothing."""
        pages = [f"강의 {n}: {', '.join(l['unreadable'])}" for n, l in enumerate(lectures, 1) if l['unreadable']]
        return ['글자를 읽지 못해 제외한 쪽이 있습니다. ' + ' / '.join(pages)] if pages else []

    @staticmethod
    def check_questions(questions, lectures, allowed=None):
        refs = {l['id']: l['segments'] for l in lectures}
        problems = [] if unique(questions, 'id') else [dict(at='questions', why='duplicate_id')]
        for i, q in enumerate(questions):
            if not unique(q['criteria'], 'id'):
                problems.append(dict(at=f'questions.{i}.criteria', why='duplicate_id'))
            if allowed is not None and not set(q['target_issue_ids']) <= allowed:
                problems.append(dict(at=f'questions.{i}.target_issue_ids', why='not_in_priority_issues'))
            problems.extend(dict(at=f'questions.{i}.source_refs.{j}', why='quote_not_in_lecture') for j, r in enumerate(q['source_refs']) if not referenced(r, refs.get(r['lecture_id'], ())))
        if problems:
            raise Error('runner_output_invalid', details=dict(problems=problems[:10]), rejected=dict(questions=questions))

    @staticmethod
    def check_awards(exam, items, code):
        questions = {q['id']: q for q in exam['questions']}
        require(len(questions) == len(exam['questions']) and unique(items, 'question_id') and {i['question_id'] for i in items} == set(questions), code)
        total = 0
        for item in items:
            rubric = questions[item['question_id']]['criteria']
            criteria = {c['id']: c['points'] for c in rubric}
            awards = item['awards']
            require(len(criteria) == len(rubric) and unique(awards, 'criterion_id') and {a['criterion_id'] for a in awards} == set(criteria) and unique(item['issues'], 'issue_id'), code)
            require(all(a['awarded'] is None or a['awarded'] <= criteria[a['criterion_id']] for a in awards), code)
            total += sum(criteria.values())
        return total

    @staticmethod
    def tags(items):
        return sorted({i['issue_id'] for row in items for i in row['issues'] if i['kind'] == 'misconceptions'})

    def execute(self, jid, req, deadline):
        skill, course, record = (req[k] for k in ('skill', 'course', 'record_type'))
        with self.worker.lock:
            self.recover()
            if skill == 'wiki_curator':
                self.check_execution(deadline)
                return self.curation(jid, course, record, req['feedback_id'], deadline)
            if skill not in ('interviewer', 'memory'):
                stats = self.stats(course, self.snapshot(course))
            guide = {}
            if skill in ('tutor', 'examiner', 'notes') and record == 'live':
                from .memory import profile
                guide = dict(profile=profile(self.v, course))
            if skill in ('tutor', 'examiner'):
                from .interview import weak_points
                guide['interview_weaknesses'] = weak_points(self.v, course, record)
            if skill in ('examiner', 'grader') and (text := self.v.exam_guide(course)).strip():
                guide['course_guide'] = text
        # Set by ask() only when a routed model answered; a result without a model call carries no answered_by.
        answered = {}

        def ask(data, call_deadline=None):
            out, answered_by = runner.execute(self.s, self.worker.stop, req, data | guide, call_deadline or deadline)
            if answered_by:
                answered['answered_by'] = answered_by
            return out
        if skill == 'memory':
            from .memory import execute
            return execute(self, jid, req, deadline, ask, answered)
        if skill == 'interviewer':
            from .interview import execute
            return execute(self, jid, req, deadline, ask, answered)
        if skill == 'tutor':
            attachments = []
            for path in req.get('attachment_paths', []):
                with self.worker.lock:
                    raw = self.v.read(f'{course}/{path}')
                segments, unreadable = readable(self.extract(path, raw, deadline)['segments'])
                attachments.append(dict(segments=segments, unreadable=unreadable))
            require(not attachments or any(a['segments'] for a in attachments), 'attachment_unreadable')
            issues = [dict(kind=k, issue_id=r['issue_id'], title=r['title'], priority=r['priority']) for k in KINDS for r in stats[k] if r['record_type'] == record and r['status'] == 'open']
            response = valid(m.TutorOut, ask({'conversation': self.conversation(jid, course, record), 'attachments': attachments, 'open_issues': issues}))
            answer = visualization.chat(self, course, response['answer'], response['visualizations'], deadline)
            return output(answer=answer, **answered)
        new_id = req['output_id']
        meta = dict(schema_version=1, id=new_id, course=course, record_type=record, created_at=now())
        label = '[샘플 · 가상] ' if record == 'sample' else ''
        if skill == 'examiner':
            prior = [(k, r) for k in ('misconceptions', 'recurring_mistakes', 'unknowns') for r in stats[k] if r['record_type'] == record and r['status'] == 'open']
            prior.sort(key=lambda x: (x[1]['priority'] != 'high', 0 if x[0] == 'misconceptions' else 1 if x[1]['is_recurring'] else 2, -x[1]['distinct_submission_count'] - len(x[1]['chats']), x[1]['issue_id']))
            # What the student rated low still comes up now and then: one of them, when the others leave room.
            prior = ([x for x in prior if x[1]['priority'] != 'low'] + [x for x in prior if x[1]['priority'] == 'low'][:1])[:10]
            priority = [dict(kind=k, issue_id=r['issue_id'], title=r['title'], priority=r['priority']) for k, r in prior]
            recall = req.get('recall')
            if recall:
                from . import planner
                guide['recall'] = planner.brief(self, course, recall)
                lectures, paths = planner.lectures(self, course, [r for _, r in prior if r['priority'] != 'low'], guide['recall']['progress'], deadline)
                req = req | dict(lecture_ids=[l['id'] for l in lectures])
            else:
                lectures, paths = self.lectures(course, record, req['lecture_ids'], deadline)
            given = dict(lectures=lectures, priority_issues=priority, conversation=self.conversation(jid, course, record))
            questions = valid(m.ExamOut, ask(given))['questions']
            self.check_questions(questions, lectures, {i['issue_id'] for i in priority})
            questions, images, warnings, review_status = visualization.exam(
                self, req, questions,
                lambda feedback: valid(m.ExamOut, ask(given | dict(previous_questions=questions, visual_review_feedback=feedback), deadline - 4))['questions'],
                lambda qs: self.check_questions(qs, lectures, {i['issue_id'] for i in priority}), deadline)
            answered.update(visual_review=review_status, visualization_warnings=warnings)
            meta.update(lecture_ids=req['lecture_ids'], questions=questions)
            if recall:
                meta.update(recall=recall)
            body = [f'# {label}{esc(planner.title(recall)) if recall else "시험"}']
            body.extend(self.skipped(lectures) + warnings)
            for q in questions:
                # Two trailing spaces keep the prompt's own line breaks, such as one line per sub-question.
                body.extend(['', f"## {q['id']}", '  \n'.join(esc(line) for line in q['prompt'].splitlines() if line.strip())])
                body.extend(visualization.markdown(i) for i in images if i['key'] == q['id'])
                body.extend(f"- {c['id']} ({c['points']}점): {esc(c['answer'])}" for c in q['criteria'])
                for r in q['source_refs']:
                    path = paths[r['lecture_id']].removesuffix('.md')
                    body.append(f"- [[{course}/{path}|근거]] ({r['locator']}): {esc(r['quote'])}")
            kind, folder, status = 'exam', '02_Exams', None
        elif skill == 'notes':
            lectures, paths = self.lectures(course, record, req['lecture_ids'], deadline)
            made = valid(m.NotesOut, ask(dict(lectures=lectures, conversation=self.conversation(jid, course, record))))
            segments = {l['id']: l['segments'] for l in lectures}
            problems = [dict(at=f'source_refs.{j}', why='quote_not_in_lecture') for j, r in enumerate(made['source_refs']) if not referenced(r, segments.get(r['lecture_id'], ()))]
            if problems:
                raise Error('runner_output_invalid', details=dict(problems=problems[:10]), rejected=made)
            meta.update(lecture_ids=req['lecture_ids'], title=made['title'], source_refs=made['source_refs'])
            body = [f"# {label}{esc(made['title'])}", '', *self.skipped(lectures), '', safe_markdown(made['markdown']), '', '## 근거']
            body.extend(f"- [[{course}/{paths[r['lecture_id']].removesuffix('.md')}|강의]] ({r['locator']}): {esc(r['quote'])}" for r in made['source_refs'])
            kind, folder, status = 'note', ROLES['note'], None
        else:
            ep, exam = self.stored(course, record, req['exam_id'], 'exam')
            sp, src = self.v.find(course, record, req['submission_id'], 'sub')
            lectures, paths = self.lectures(course, record, exam['lecture_ids'], deadline)
            self.check_questions(exam['questions'], lectures)
            try:
                extracted = self.extract(sp, src, deadline)
            except Error as exc:
                if exc.body['code'] in ('execution_timeout', 'worker_interrupted', 'runner_output_limit'):
                    raise
                extracted = dict(segments=[], uncertain=True)
            reasons = []
            known_issues = [dict(kind=k, issue_id=r['issue_id']) for k in KINDS for r in stats[k] if r['record_type'] == record]
            if extracted['uncertain']:
                reasons = ['원본 판독 불확실: 답안의 텍스트 또는 OCR을 확인하세요.']
                items = [dict(question_id=q['id'], answer_refs=[], awards=[dict(criterion_id=c['id'], awarded=None) for c in q['criteria']], comment='수동 확인 필요', issues=[]) for q in exam['questions']]
            else:
                graded = valid(m.GradeOut, ask(dict(exam=exam, lectures=lectures, submission=dict(id=req['submission_id'], segments=extracted['segments']), extraction_warnings=[], known_issues=known_issues)))
                items, reasons = graded['items'], graded['review_reasons']
                for i in items:
                    if any(not referenced(r, extracted['segments']) for r in i['answer_refs']) or (not i['answer_refs'] and any(a['awarded'] for a in i['awards'])):
                        i['answer_refs'], i['issues'] = [], []
                        for a in i['awards']:
                            a['awarded'] = None
                        if len(reasons) < 10:
                            reasons.append(f"{i['question_id']}: 답안 근거 확인 필요")
            total = self.check_awards(exam, items, 'runner_output_invalid')
            known = {r['issue_id']: r['kind'] for r in known_issues}
            for item in items:
                kept = []
                for i in item['issues']:
                    if known.setdefault(i['issue_id'], i['kind']) == i['kind']:
                        kept.append(i)
                    else:
                        # Kind drift is a review case, not a failed job: drop the observation and flag the feedback.
                        if len(reasons) < 10:
                            reasons.append(f"{item['question_id']}: 기존 분류와 다른 issue_id 관측, 수동 확인 필요")
                item['issues'] = kept
            marks = [a['awarded'] for i in items for a in i['awards']]
            if None in marks and not reasons:
                reasons.append('일부 배점을 자동으로 판정하지 못했습니다.')
            status = 'manual_review_required' if reasons else 'graded'
            meta.update(exam_id=req['exam_id'], submission_id=req['submission_id'], status=status, items=items, total_awarded=None if reasons else sum(marks), total_possible=total, misconception_tags=self.tags(items), review_reasons=reasons)
            body = [f'# {label}피드백', f"{status} · {meta['total_awarded']}/{total}", f"[[{course}/{ep.removesuffix('.md')}|시험]] · [[{course}/{sp.removesuffix('.md')}|답안]]"]
            body.extend(f"- [[{course}/{p.removesuffix('.md')}|강의]]" for p in paths.values())
            body.extend(f'- {esc(r)}' for r in reasons)
            for i in items:
                body.extend(['', f"## {i['question_id']}", esc(i['comment'])])
                body.extend(f"- {r['locator']}: {esc(r['quote'])}" for r in i['answer_refs'])
            kind, folder = 'feedback', '04_Feedback'
        path = f'{folder}/{record}/{new_id}.md'
        with self.worker.lock:
            self.check_execution(deadline)
            return self.commit(jid, output([artifact(course, path, kind, new_id)], True, status, **answered), [(f'{course}/{path}', None, note(meta, '\n'.join(body) + '\n'))])
