"""Course-local interviews. Only a successful paired turn enters the vault."""
import json
import re
from typing import Literal

from . import backends
from .core import Error, RECORDS, UUID, identifier, match, note, now, require
from .pipeline import digest, esc, output, parse, readable, referenced, valid
from .schemas import Visualization, Course, LectureRef, Record, Stamp, Strict, id_type, series, text

Lecture = id_type('lec')
SessionID = id_type('int')
Action = Literal['start', 'answer', 'hint', 'explain', 'back', 'skip', 'end']
LABELS = dict(hint='힌트', explain='여기부터 설명', back='원래 질문으로', skip='넘기기', end='인터뷰 종료')
SECTIONS = dict(independent='혼자 해낸 것', fixed_with_help='도움을 받아 고친 것',
                still_stuck='아직 막힌 것', not_asked='아직 안 물어본 것')
INVALID = 'runner_output_invalid'


class Assessment(Strict):
    goal: text(500)
    student: text(2000)
    understood: text(2000)
    remaining: text(2000)
    support: text(1000)
    help_status: Literal['independent', 'after_hint', 'after_explanation', 'imitation_only', 'stuck']
    next_question: text(2000)
    evidence: LectureRef


class Reply(Strict):
    visualizations: series(Visualization, 0, 4) = []
    reply: text(4000)
    goal: text(500)
    scope: text(2000)
    move: Literal['down', 'up', 'stay', 'skip'] = 'stay'
    help: Literal['none', 'hint', 'explain'] = 'none'
    evidence: LectureRef
    assessment: Assessment | None = None
    retract: list[int] = []
    deferred: bool = False
    scope_changed: bool = False


class Summary(Strict):
    independent: list[text(1000)]
    fixed_with_help: list[text(1000)]
    still_stuck: list[text(1000)]
    not_asked: list[text(1000)]


class Ending(Strict):
    summary: Summary
    next_question: text(2000)
    retain: list[int]


class Frame(Strict):
    current_goal: text(500)
    last_question: text(4000)
    evidence: LectureRef
    hint_used: bool = False
    explained: bool = False


class State(Frame):
    scope: text(2000)
    return_to: list[Frame]
    last_answer: str
    asked_goals: list[text(500)]


class Model(Strict):
    id: str
    label: str
    reasoning: str | None
    fallback_from: str | None


class Turn(Strict):
    role: Literal['student', 'assistant']
    text: str
    at: Stamp
    action: Action
    answered_by: Model | None = None
    assessment: Assessment | None = None
    evidence: LectureRef | None = None


class Session(Strict):
    id: SessionID
    course: Course
    record_type: Record
    created_at: Stamp
    updated_at: Stamp
    status: Literal['active', 'ended']
    lecture_ids: series(Lecture, 1, 10)
    versions: dict[Lecture, str]
    turns: list[Turn]
    state: State
    summary: Summary | None
    next_question: str | None


class Observation(Assessment):
    session_id: SessionID
    turn: int
    at: Stamp
    path: str


class Issue(Strict):
    goal: text(500)
    record_type: Record
    priority: Literal['normal', 'low']
    history: series(Observation, 1, 10000)


class Wiki(Strict):
    course: Course
    issues: list[Issue]


def optional(vault, path):
    try:
        return vault.read(path)
    except Error as e:
        if e.status != 404:
            raise
        return None


def load(vault, course, sid, records=RECORDS):
    require(match(rf'int-{UUID}', sid), 'invalid_path', 400)
    for record in records:
        path = f'{course}/06_Interviews/{record}/{sid}.md'
        raw = optional(vault, path)
        if raw is not None:
            s, _ = parse(Session, raw)
            require((s['course'], s['record_type'], s['id']) == (course, record, sid))
            require(set(s['versions']) == set(s['lecture_ids']) and len(s['turns']) % 2 == 0)
            return path, raw, s
    raise Error('interview_not_found', 404)


def listing(vault, course):
    rows = []
    for record in RECORDS:
        try:
            names = vault.names(f'{course}/06_Interviews/{record}')
        except Error as e:
            if e.status == 404:
                continue
            raise
        for name in names:
            if not match(rf'int-{UUID}\.md', name):
                continue
            try:
                s = load(vault, course, name[:-3], [record])[2]
            except Error:
                continue
            if s['status'] == 'active':
                rows.append(dict(id=s['id'], record_type=record, updated_at=s['updated_at'],
                                 lecture_ids=s['lecture_ids'], scope=s['state']['scope'],
                                 last_question=s['state']['last_question']))
    return dict(sessions=sorted(rows, key=lambda x: x['updated_at'], reverse=True))


def wiki(vault, course):
    path = f'{course}/05_Wiki/interview_weaknesses.md'
    raw = optional(vault, path)
    meta = dict(course=course, issues=[])
    if raw is not None:
        meta, body = parse(Wiki, raw, 'wiki_schema_conflict', 409)
        require(meta['course'] == course and body == wiki_body(meta), 'wiki_schema_conflict', 409)
    return path, raw, meta


def weak_points(vault, course, record):
    """The latest weak points interviews found and have not seen solved, for questions and exams to attend to."""
    try:
        issues = wiki(vault, course)[2]['issues']
    except Error:
        return []  # hand-edited out of shape: the student's note, never read as data
    rows = [dict(goal=i['goal'], remaining=i['history'][-1]['remaining'], at=i['history'][-1]['at']) for i in issues if i['record_type'] == record and i['priority'] == 'normal']
    return [dict(goal=r['goal'], remaining=r['remaining']) for r in sorted(rows, key=lambda r: r['at'], reverse=True)[:10]]


def wiki_body(meta):
    lines = ['# 인터뷰 약점', '']
    for row in meta['issues']:
        lines += [f"## {esc(row['goal'])} · {row['record_type']} · {row['priority']}", '',
                  '| 목표 | 학생의 표현 | 확인된 이해 | 아직 확인할 지점 | 도움과 상태 | 다음 질문 | 근거 |',
                  '|---|---|---|---|---|---|---|']
        for a in row['history']:
            ref = a['evidence']
            cells = [a[k] for k in ('goal', 'student', 'understood', 'remaining', 'support', 'next_question')]
            cells.append(f"{a['path']} {ref['locator']} “{ref['quote']}” · {a['session_id']} 턴 {a['turn']}")
            lines.append('| ' + ' | '.join(map(esc, cells)) + ' |')
        lines.append('')
    return '\n'.join(lines)


def render(s):
    lines = ['# Interview', '', '범위 · ' + esc(s['state']['scope']), '']
    for n, t in enumerate(s['turns'], 1):
        if t['text']:
            lines.extend([f"### {n} · " + ('학생' if t['role'] == 'student' else '선생님'), '\n'.join(line if re.fullmatch(r'!\[[^\]]*\]\(/api/courses/[A-Za-z0-9_-]+/files/assets/vis-' + UUID + r'\.png\)', line) else esc(line) for line in t['text'].splitlines()), ''])
        if ref := t.get('evidence'):
            lines.extend([f"{ref['lecture_id']} · {ref['locator']}", ''])
    if s['summary']:
        for key, label in SECTIONS.items():
            lines.extend(['## ' + label, *['- ' + esc(x) for x in s['summary'][key] or ['없음']], ''])
        lines.extend(['## 다음에 바로 물어볼 한 문제', esc(s['next_question']), ''])
    return '\n'.join(lines)


def command(message):
    compact = re.sub(r'[\s.!?~]+', '', message)
    for action, pattern in {
        'end': r'(?:인터뷰|과외|오늘은)?(?:종료|끝|그만|여기까지)(?:하자|할래|해줘|하자고|내자|낼래)?',
        'skip': r'(?:이건|이거|이번문제)?(?:넘기기|넘겨|건너뛰기|건너뛰자|패스|다음문제)(?:줘|해줘)?',
        'back': r'(?:원래|처음)(?:질문|문제)(?:으로|로)(?:돌아가자|돌아가|가자|돌아가줘)?',
        'hint': r'힌트(?:좀|하나|만)*(?:줘|줄래)?',
        'explain': r'(?:여기부터|이거|이것부터)?(?:해설|설명)(?:좀)?(?:해줘|해줄래)?',
    }.items():
        if re.fullmatch(pattern, compact):
            return action
    return 'answer'


def submit(p, course, data, sid=None):
    require(isinstance(data, dict))
    allowed = {'message', 'model'} | ({'action', 'revision'} if sid else {'lecture_ids', 'record_type'})
    require(set(data) <= allowed)
    msg = data.get('message', '')
    require(isinstance(msg, str) and len(msg) <= 2000 and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]', msg))
    req = dict(skill='interviewer', course=course, message=msg.strip())
    if 'model' in data:
        require(isinstance(data['model'], str) and data['model'] in backends.choices(p.s), 'unknown_model', 400)
        req['model'] = data['model']
    with p.worker.lock:
        p.recover()
        if sid:
            require(match(rf'int-{UUID}', sid), 'invalid_path', 400)
            with p.worker.db() as db:
                pending = db.execute("SELECT request FROM jobs WHERE status IN ('queued','running')")
                require(not any(json.loads(r[0]).get('session_id') == sid for r in pending), 'interview_busy', 409)
            _, raw, s = load(p.v, course, sid)
            require(s['status'] == 'active', 'interview_ended', 409)
            require(data.get('revision', len(s['turns'])) == len(s['turns']), 'interview_changed', 409)
            action = data.get('action', 'answer')
            require(action in ('answer', *LABELS) and (action != 'answer' or msg.strip()))
            req.update(action=command(msg) if action == 'answer' else action, previous=digest(raw),
                       lecture_ids=s['lecture_ids'], record_type=s['record_type'])
        else:
            ids, record = data.get('lecture_ids'), data.get('record_type', 'live')
            require(record in RECORDS and isinstance(ids, list) and 1 <= len(ids) <= 10
                    and all(match(rf'lec-{UUID}', i) for i in ids) and len(set(ids)) == len(ids))
            for i in ids:
                p.v.find(course, record, i, 'lec')
            sid = identifier('int')
            req.update(action='start', lecture_ids=ids, record_type=record)
        req['session_id'] = sid
        return dict(session_id=sid, job=p.worker.submit(req))


def materials(p, req, deadline):
    lectures, versions, paths = [], {}, {}
    for i in req['lecture_ids']:
        path, raw = p.v.find(req['course'], req['record_type'], i, 'lec')
        versions[i], paths[i] = digest(raw), path
        try:
            rows = p.extract(path, raw, deadline)['segments']
        except Error as exc:
            if exc.body['code'] in ('execution_timeout', 'worker_interrupted', 'runner_output_limit'):
                raise
            rows = []
        segments, unreadable = readable(rows)
        lectures.append(dict(id=i, segments=segments, unreadable=unreadable))
    require(any(l['segments'] for l in lectures), 'lecture_unreadable')
    return lectures, versions, paths


def question(text):
    require(text.endswith(('?', '？')) and len(re.findall('[?？]', text)) == 1, INVALID)


def advance(s, out, action, msg, refs):
    previous = s.get('state')
    stack = previous['return_to'] if previous else []
    move = out['move']
    restored = None
    if out['scope_changed']:
        stack.clear()
        move = 'stay'
    if action == 'skip' or move == 'skip':
        stack.clear()
    elif (action == 'back' or move == 'up') and stack:
        frame = stack[0] if action == 'back' else stack[-1]
        del stack[0 if action == 'back' else -1:]
        out.update(goal=frame['current_goal'], reply=frame['last_question'], evidence=frame['evidence'])
        restored = frame
        require(refs.get(frame['evidence']['lecture_id']), 'lecture_unreadable')
    elif move == 'down' and previous:
        stack.append({k: previous[k] for k in Frame.model_fields})
    question(out['reply'])
    ref = out['evidence']
    require(referenced(ref, refs.get(ref['lecture_id'], ())), INVALID)
    for n in out['retract']:
        require(1 <= n <= len(s['turns']) and n % 2, INVALID)
        s['turns'][n-1]['assessment'] = None
    a = out['assessment']
    if (action != 'answer' or move == 'skip' or out['deferred'] or out['scope_changed']
            or re.fullmatch(r'(?:잠깐|잠시|일단)?(?:멈춰|중단|쉬자|중단하자|멈추자|나중에하자|자료부족|자료가없어)[.!~]*',
                            re.sub(r'\s+', '', msg))):
        a = None
    if a:
        r = a['evidence']
        question(a['next_question'])
        require(a['student'] in msg and referenced(r, refs.get(r['lecture_id'], ())), INVALID)
        if a['help_status'] == 'independent' and previous and a['goal'] == previous['current_goal']:
            if previous['explained'] or previous['hint_used']:
                a['help_status'] = 'after_explanation' if previous['explained'] else 'after_hint'
    old = s.get('state', {})
    goals = old.get('asked_goals', [])
    if out['goal'] not in goals:
        goals.append(out['goal'])
    s['state'] = dict(current_goal=out['goal'], last_question=out['reply'], scope=out['scope'],
                      last_answer=msg if action == 'answer' else old.get('last_answer', ''),
                      asked_goals=goals, return_to=stack, evidence=ref,
                      hint_used=restored['hint_used'] if restored else action == 'hint' or out['help'] == 'hint',
                      explained=restored['explained'] if restored else action == 'explain' or out['help'] == 'explain')
    return out['reply'], a, ref


def accumulate(s, retained, meta, paths, refs):
    changed = False
    for n in sorted(set(retained)):
        require(1 <= n <= len(s['turns']) and n % 2, INVALID)
        t = s['turns'][n-1]
        a = t.get('assessment')
        if not a or t['action'] != 'answer' or a['student'] not in t['text']:
            continue
        r = a['evidence']
        if not refs.get(r['lecture_id']):
            continue  # unreadable this turn: the judgment stays in the session, unpublished
        require(referenced(r, refs.get(r['lecture_id'], ())), INVALID)
        row = next((i for i in meta['issues'] if i['record_type'] == s['record_type'] and i['goal'] == a['goal']), None)
        independent = a['help_status'] == 'independent'
        if not row:
            if independent:
                continue
            row = dict(goal=a['goal'], record_type=s['record_type'], history=[])
            meta['issues'].append(row)
        row['priority'] = 'low' if independent else 'normal'
        row['history'].append(dict(**a, session_id=s['id'], turn=n, at=t['at'], path=paths[r['lecture_id']]))
        changed = True
    return changed


def execute(p, jid, req, deadline, ask, answered):
    course, record, sid, action, msg = (req[k] for k in ('course', 'record_type', 'session_id', 'action', 'message'))
    stamp = now()
    with p.worker.lock:
        if action == 'start':
            path, raw = f'{course}/06_Interviews/{record}/{sid}.md', None
            s = dict(id=sid, course=course, record_type=record, lecture_ids=req['lecture_ids'], versions={},
                     turns=[], status='active', created_at=stamp, summary=None, next_question=None)
        else:
            path, raw, s = load(p.v, course, sid, [record])
            require(digest(raw) == req['previous'] and s['status'] == 'active', 'interview_changed', 409)
        try:
            wp, old, meta = wiki(p.v, course)
            warning = None
        except Error as e:
            if e.body['code'] != 'wiki_schema_conflict':
                raise
            # A hand-edited wiki is the student's note: never read it as data, never rewrite it.
            meta, warning = dict(course=course, issues=[]), '05_Wiki/interview_weaknesses.md가 직접 수정되어 있어 이번 인터뷰는 이 위키를 읽거나 갱신하지 않았습니다. 파일은 그대로 두었습니다.'
    lectures, versions, paths = materials(p, req, deadline)
    refs = {l['id']: l['segments'] for l in lectures}
    changed = [i for i, v in s['versions'].items() if versions[i] != v]
    # Only a content change invalidates judgments. An unreadable lecture is just unusable this turn.
    stale = set(changed)
    unreadable = {i for i, rows in refs.items() if not rows}
    if s.get('state') and stale:
        for t in s['turns']:
            if t.get('assessment') and t['assessment']['evidence']['lecture_id'] in stale:
                t['assessment'] = None
        s['state']['return_to'] = [f for f in s['state']['return_to'] if f['evidence']['lecture_id'] not in stale]
    prior = [i['goal'] for i in meta['issues'] if i['record_type'] == record and i['priority'] == 'normal'
             and any(referenced(a['evidence'], refs.get(a['evidence']['lecture_id'], ())) for a in i['history'])]
    turns = [dict(turn=n, **{k: t[k] for k in ('role', 'text', 'action', 'assessment') if t.get(k)})
             for n, t in enumerate(s['turns'], 1)]
    result = ask(dict(lectures=lectures, changed=changed, state=s.get('state'), turns=turns,
                      prior=prior[:20], action=action, message=msg))
    updates = []
    if action == 'end':
        end = valid(Ending, result)
        question(end['next_question'])
        # Never publish a diagnosis from a superseded or unreadable source.
        if not warning and accumulate(s, end['retain'], meta, paths, refs):
            updates.append((wp, old, note(valid(Wiki, meta), wiki_body(meta))))
        s.update(status='ended', summary=end['summary'], next_question=end['next_question'])
        reply, a, ref = '오늘은 여기까지 하자. 다음에 이 문제부터 풀어 보자.', None, None
    else:
        reply_data = valid(Reply, result)
        if s.get('state') and s['state']['evidence']['lecture_id'] in stale | unreadable:
            reply_data['deferred'] = True
        reply, a, ref = advance(s, reply_data, action, msg, refs)
        from .visualization import chat
        reply = chat(p, course, reply, reply_data['visualizations'], deadline)
    s.update(updated_at=now(), versions=versions)
    s['turns'].extend([dict(role='student', text=msg or LABELS.get(action, ''), at=stamp, action=action, assessment=a),
                       dict(role='assistant', text=reply, at=s['updated_at'], action=action, evidence=ref, **answered)])
    updates.append((path, raw, note(valid(Session, s), render(s))))
    with p.worker.lock:
        for name, before, data in updates:
            require(len(data.decode().partition('\n---\n')[0]) < 1024**2, 'input_too_large')
            require(optional(p.v, name) == before, 'interview_changed', 409)
        for i, v in versions.items():
            require(digest(p.v.read(f'{course}/{paths[i]}')) == v, 'interview_changed', 409)
        p.check_execution(deadline)
        return p.commit(jid, output(changed=True, session_id=sid, reply=reply, summary=s['summary'],
                                    next_question=s['next_question'], wiki_warning=warning, **answered), updates)
