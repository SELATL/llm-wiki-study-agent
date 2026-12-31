"""Finished chats become summary notes and a learning profile that later requests adapt to."""
import json
import sqlite3
import time

import pytest
from test_api import client, BASE, COURSE, LECTURE
from test_interview import finish
from study_engine import interview, memory, runner

COMMON, OWN = memory.COMMON, memory.OWN.format(COURSE)


class Study:
    def __init__(self, c, vault, runtime, seen):
        self.c, self.vault, self.runtime, self.seen = c, vault, runtime, seen

    def ask(self, prompt, chat='new', record='live'):
        """Asks a question, then waits until no summary is left to write. Returns the chat's id."""
        job = finish(self.c, self.c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type=record, prompt=prompt, chat_id=chat)))
        for _ in range(400):
            if not self.jobs("status IN ('queued','running')"):
                return job['chat_id']
            time.sleep(.025)
        pytest.fail('summary did not finish')

    def jobs(self, where):
        with sqlite3.connect(self.runtime / 'jobs.sqlite3') as db:
            return [json.loads(r[0]) for r in db.execute(f"SELECT data FROM jobs WHERE json_extract(request, '$.skill')='memory' AND {where}")]

    def read(self, path):
        return (self.vault / path).read_text()

    def edit(self, path, old, new):
        assert old in self.read(path)
        (self.vault / path).write_text(self.read(path).replace(old, new))

    def given(self, skill='tutor'):
        return next(d for s, d in reversed(self.seen) if s == skill)


@pytest.fixture
def study(client, monkeypatch, tmp_path):
    seen, original = [], runner.execute
    monkeypatch.setattr(runner, 'execute', lambda s, stop, req, data, deadline: (seen.append((req['skill'], data)), original(s, stop, req, data, deadline))[1])
    return Study(*client, tmp_path / 'runtime', seen)


@pytest.fixture
def replies(monkeypatch):
    """Replaces what the memory model answers with the given fields."""
    original, fields = runner.execute, {}

    def execute(s, stop, req, data, deadline):
        if req['skill'] != 'memory' or not fields:
            return original(s, stop, req, data, deadline)
        return dict(title='t', asked=[], understood=[], stuck=[], next_steps=[], add=[], remove=[]) | fields, None
    monkeypatch.setattr(runner, 'execute', execute)
    return fields


def note(chat):
    return memory.NOTE.format(COURSE, chat)


def test_starting_a_new_chat_saves_the_previous_one_and_teaches_the_profile(study):
    first = study.ask('예시로 설명해 줘')
    study.ask('기본키랑 NULL이 헷갈려', first)
    assert not (study.vault / note(first)).exists()
    study.ask('새 주제')
    assert '# 예시로 설명해 줘' in study.read(note(first)) and '- 기본키랑 NULL이 헷갈려' in study.read(note(first))
    assert '예시를 먼저 보여 주는 설명을 좋아함' in study.read(COMMON)
    study.ask('다음 질문')
    given = study.given()['profile']
    assert '예시를 먼저 보여 주는 설명을 좋아함' in given['common']
    assert '[[' not in given['common']


def test_a_chat_is_summarised_again_only_after_new_answers(study):
    first = study.ask('예시로 설명해 줘')
    second = study.ask('둘째')
    study.ask('셋째')
    assert len(study.jobs('1')) == 2
    study.ask('첫 대화 이어서', first)
    study.ask('넷째')
    assert len(study.jobs('1')) == 4
    assert '첫 대화 이어서' in study.read(note(first))
    assert study.read(COMMON).count('예시를 먼저') == 1 and second


def test_edited_lines_stay_and_deleted_lines_do_not_come_back(study):
    study.ask('예시로, 이해했어')
    study.ask('둘째')
    study.edit(COMMON, '예시를 먼저 보여 주는 설명을 좋아함', '그림을 먼저 보여 주는 설명을 좋아함')
    line = next(x for x in study.read(OWN).split('\n') if '기본키의 역할' in x)
    study.edit(OWN, line + '\n', '')
    study.edit(OWN, '## 이해한 것', '## 내 메모\n\n직접 쓴 글\n\n## 이해한 것')
    study.ask('또 예시로, 이해했어')
    study.ask('넷째')
    assert '그림을 먼저' in study.read(COMMON) and '예시를 먼저' not in study.read(COMMON)
    own = study.read(OWN)
    assert '직접 쓴 글' in own and '기본키의 역할' not in own
    assert '직접 쓴 글' in study.given()['profile']['course'] or study.ask('다섯째') and '직접 쓴 글' in study.given()['profile']['course']


def test_a_model_cannot_remove_the_students_lines_or_invent_evidence(study, replies):
    study.ask('예시로 설명해 줘')
    study.ask('둘째')
    study.edit(COMMON, '\n## 좋아하는', '\n- 내가 쓴 줄\n\n## 좋아하는')
    replies.update(remove=[1, 2, 3], add=[dict(area='known', text='지어낸 것', quote='하지 않은 말'), dict(area='known', text='진짜', quote='셋째')])
    study.ask('셋째', study.ask('셋째'))
    study.ask('넷째')
    assert '내가 쓴 줄' in study.read(COMMON) and '예시를 먼저' not in study.read(COMMON)
    assert '지어낸 것' not in study.read(OWN) and '진짜' in study.read(OWN)


def test_the_profile_stays_short(study, replies):
    for n in range(4):
        replies.update(add=[dict(area='style', text=f'{n}번 {i}', quote='질문') for i in range(4)])
        study.ask('질문')
    bullets = [x for x in study.read(COMMON).split('\n') if x.startswith('- ')]
    assert len(bullets) == 10 and '2번 3' not in bullets[0] and all('0번' not in x for x in bullets)


def test_deleting_a_chat_forgets_it_but_keeps_what_the_student_edited(study):
    first = study.ask('예시로, 이해했어')
    second = study.ask('이해했어')
    study.ask('셋째')
    study.edit(OWN, '기본키의 역할', '기본키가 하는 일')
    study.edit(note(second), '# 이해했어', '# 내가 고친 제목')
    for chat in (first, second):
        assert study.c.delete(f'{BASE}/chats/{chat}').status_code == 204
    assert not (study.vault / note(first)).exists() and '내가 고친 제목' in study.read(note(second))
    assert '예시를 먼저' not in study.read(COMMON)
    assert '기본키가 하는 일' in study.read(OWN)


def test_an_edited_summary_is_not_overwritten(study):
    first = study.ask('첫째')
    study.ask('둘째')
    study.edit(note(first), '# 첫째', '# 내 제목')
    study.ask('이어서', first)
    study.ask('셋째')
    assert '# 내 제목' in study.read(note(first)) and '이어서' not in study.read(note(first))


def test_a_failed_summary_never_reaches_the_student_and_is_retried_three_times(study, replies):
    replies.update(title='')
    study.ask('첫째')
    first = study.jobs('1')
    for n in range(5):
        study.ask(f'{n}', record='live')
    assert first == [] and all(j['status'] == 'failed' for j in study.jobs('1'))
    replies.clear()
    study.ask('이제 됨')
    assert any(j['status'] == 'succeeded' for j in study.jobs('1'))


def test_an_unreadable_profile_does_not_stop_answers(study):
    (study.vault / COMMON).write_bytes(b'\xff\xfe')
    study.ask('질문')
    assert study.given()['profile']['common'] == ''


def test_sample_chats_and_grading_do_not_touch_the_profile(study):
    study.ask('예시로 설명해 줘', record='sample')
    study.ask('둘째', record='sample')
    assert not (study.vault / COMMON).exists() and study.jobs('1') == [] and 'profile' not in study.given()
    finish(study.c, study.c.post('/api/jobs', json=dict(skill='grader', course=COURSE, record_type='sample', exam_id='exam-10000000-0000-4000-8000-000000000002', submission_id='sub-10000000-0000-4000-8000-000000000003')))
    assert 'profile' not in study.given('grader')


def test_summaries_wait_for_the_students_requests(client, monkeypatch):
    c, _ = client
    order, original = [], runner.execute

    def execute(s, stop, req, data, deadline):
        order.append(req.get('prompt', req['skill']))
        time.sleep(.2)
        return original(s, stop, req, data, deadline)
    monkeypatch.setattr(runner, 'execute', execute)
    body = dict(skill='tutor', course=COURSE, record_type='live', chat_id='new')
    finish(c, c.post('/api/jobs', json=body | dict(prompt='첫째')))
    second = c.post('/api/jobs', json=body | dict(prompt='둘째'))
    third = c.post('/api/jobs', json=body | dict(prompt='셋째'))
    finish(c, second), finish(c, third)
    assert order[:3] == ['첫째', '둘째', '셋째']
    assert c.post('/api/jobs', json=dict(skill='memory', course=COURSE, record_type='live')).status_code == 422


# Weaknesses

def issues(study, status=None):
    wiki = study.c.get(f'{BASE}/wiki').json()
    return {i['issue_id']: i | dict(kind=k) for k in ('unknowns', 'misconceptions', 'recurring_mistakes') for i in wiki[k]
            if i['record_type'] == 'live' and status in (None, i['status'])}


def weak(signal, *quotes, solved=None, issue='pk', title='기본키'):
    return dict(issue_id=issue, title=title, signal=signal, quotes=list(quotes), resolved_quote=solved)


def test_a_confusion_in_a_chat_lands_in_the_weakness_wiki_and_steers_later_requests(study):
    first = study.ask('기본키랑 NULL이 헷갈려')
    study.ask('새 주제')
    row = issues(study)['pk-null']
    assert (row['kind'], row['status'], row['origin'], row['count'], row['is_recurring']) == ('unknowns', 'open', 'chat', 0, False)
    assert [(c['chat_id'], c['quote']) for c in row['chats']] == [(first, '기본키랑 NULL이 헷갈려')]
    page = study.read(f'{COURSE}/05_Wiki/unknowns.md')
    assert f'08_Chats/live/{first}' in page and '기본키랑 NULL이 헷갈려' in page
    study.ask('다음')
    assert [i['issue_id'] for i in study.given()['open_issues']] == ['pk-null']


def test_the_same_weakness_in_two_chats_is_one_repeated_entry(study):
    study.ask('기본키가 헷갈려')
    study.ask('아직도 헷갈려')
    study.ask('셋째')
    row = issues(study)['pk-null']
    assert len(row['chats']) == 2 and row['is_recurring']


@pytest.mark.parametrize('prompts, found, kind', [
    (['기본키는 NULL이어도 되잖아'], weak('wrong_claim', '기본키는 NULL이어도 되잖아'), 'misconceptions'),
    (['기본키가 뭔지 모르겠어'], weak('said_confused', '기본키가 뭔지 모르겠어'), 'unknowns'),
    (['기본키가 뭐야?', '그래서 기본키가 뭐라고?'], weak('asked_again', '기본키가 뭐야?', '그래서 기본키가 뭐라고?'), 'unknowns'),
    # One plain question is not a weakness, whatever the model calls it.
    (['기본키가 뭐야?'], weak('said_confused', '기본키가 뭐야?'), None),
    (['기본키가 뭐야?'], weak('asked_again', '기본키가 뭐야?', '기본키가'), None),
    (['기본키가 뭐야?'], weak('wrong_claim', '하지 않은 말'), None),
    # Solved needs an explanation in a later prompt, not a claim of understanding.
    (['기본키가 헷갈려', '아 기본키는 행을 하나로 정해 주는 값이구나'], weak('said_confused', '기본키가 헷갈려', solved='아 기본키는 행을 하나로 정해 주는 값이구나'), None),
    (['기본키가 헷갈려', '이제 이해했어'], weak('said_confused', '기본키가 헷갈려', solved='이제 이해했어'), 'unknowns'),
    (['아 기본키는 행을 하나로 정해 주는 값이구나', '기본키가 또 헷갈려'], weak('said_confused', '기본키가 또 헷갈려', solved='아 기본키는 행을 하나로 정해 주는 값이구나'), 'unknowns'),
])
def test_fixed_rules_decide_what_counts_as_a_weakness(study, replies, prompts, found, kind):
    replies.update(weaknesses=[found])
    chat = 'new'
    for prompt in prompts:
        chat = study.ask(prompt, chat)
    study.ask('새 주제')
    assert {i: r['kind'] for i, r in issues(study).items()} == ({'pk': kind} if kind else {})


def test_a_later_chat_can_solve_a_chat_weakness_and_a_new_one_reopens_it(study, replies):
    replies.update(weaknesses=[weak('said_confused', '기본키가 헷갈려', solved='기본키는 행을 하나로 정해 주는 값')])
    study.ask('기본키가 헷갈려')
    study.ask('기본키는 행을 하나로 정해 주는 값', study.ask('기본키가 헷갈려'))
    assert issues(study, 'open')
    study.ask('셋째')
    assert issues(study, 'resolved')
    study.ask('또 기본키가 헷갈려')
    study.ask('다섯째')
    assert issues(study, 'open')


def test_deleting_a_chat_takes_its_weaknesses_along(study):
    first = study.ask('기본키가 헷갈려')
    second = study.ask('또 헷갈려')
    study.ask('셋째')
    study.c.delete(f'{BASE}/chats/{first}')
    assert [c['chat_id'] for c in issues(study)['pk-null']['chats']] == [second]
    study.c.delete(f'{BASE}/chats/{second}')
    assert issues(study) == {} and second not in study.read(f'{COURSE}/05_Wiki/unknowns.md')


def test_a_hand_broken_wiki_is_left_alone_while_the_chat_is_still_saved(study, monkeypatch):
    first = study.ask('기본키가 헷갈려')
    page = f'{COURSE}/05_Wiki/unknowns.md'
    held = study.read(page)
    original = memory.wiki

    def broken(p, course):
        (study.vault / page).write_text('손으로 고침')
        try:
            return original(p, course)
        finally:
            (study.vault / page).write_text(held)
    monkeypatch.setattr(memory, 'wiki', broken)
    study.ask('둘째')
    assert (study.vault / note(first)).exists() and study.read(page) == held


def grade(study, answer='행을 고유하게 식별하며 NULL을 허용한다.'):
    c, seed = study.c, study.vault / COURSE / f'01_Lectures/sample/{LECTURE}.md'

    def upload(kind, name, data):
        return c.post('/api/uploads', data=dict(course=COURSE, record_type='live', kind=kind), files=dict(file=(name, data, 'text/plain'))).json()['id']
    lecture, submission = upload('lecture', 'a.md', seed.read_bytes()), upload('submission', 'a.txt', f'q01: {answer}'.encode())
    body = dict(course=COURSE, record_type='live')
    exam = finish(c, c.post('/api/jobs', json=body | dict(skill='examiner', lecture_ids=[lecture])))['result']['artifacts'][0]['id']
    finish(c, c.post('/api/jobs', json=body | dict(skill='grader', exam_id=exam, submission_id=submission)))
    for _ in range(200):
        with sqlite3.connect(study.runtime / 'jobs.sqlite3') as db:
            if not db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running')").fetchone():
                return lecture
        time.sleep(.025)
    pytest.fail('curation did not finish')


def test_grading_fills_the_same_wiki_by_itself(study, replies):
    grade(study)
    row = issues(study)['pk-allows-null']
    assert (row['kind'], row['count'], row['chats']) == ('misconceptions', 1, [])
    # A chat about the same concept joins the graded entry, and cannot clear it.
    replies.update(weaknesses=[weak('said_confused', '기본키 NULL이 헷갈려', solved='기본키는 NULL을 허용하지 않는 값', issue='pk-allows-null')])
    first = study.ask('기본키 NULL이 헷갈려')
    study.ask('둘째')
    row = issues(study)['pk-allows-null']
    assert (row['kind'], row['count'], len(row['chats']), row['is_recurring'], row['title']) == ('misconceptions', 1, 1, True, '기본키는 NULL을 허용한다')
    study.ask('기본키는 NULL을 허용하지 않는 값', first)
    study.ask('셋째')
    assert issues(study)['pk-allows-null']['status'] == 'open'


def test_exams_favour_weaknesses_from_chats(study):
    study.ask('기본키랑 NULL이 헷갈려')
    study.ask('둘째')
    grade(study)
    assert 'pk-null' in [i['issue_id'] for i in study.given('examiner')['priority_issues']]


def test_unsolved_interview_weaknesses_reach_questions_and_exams(study, monkeypatch):
    row = dict(record_type='live', priority='normal', goal='기본키 설명', history=[dict(remaining='NULL 이유', at='2026-01-01T00:00:00Z')])
    monkeypatch.setattr(interview, 'wiki', lambda *_: ('', None, dict(issues=[row, row | dict(priority='low'), row | dict(record_type='sample')])))
    study.ask('질문')
    assert study.given()['interview_weaknesses'] == [dict(goal='기본키 설명', remaining='NULL 이유')]
    grade(study)
    assert study.given('examiner')['interview_weaknesses'] and 'interview_weaknesses' not in study.given('grader')
