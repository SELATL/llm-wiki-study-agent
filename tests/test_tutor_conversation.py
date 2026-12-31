"""Chats keep their questions apart, remember them, and outlive the job retention period."""
import sqlite3

import pytest
from fastapi.testclient import TestClient
from test_api import client, BASE, COURSE, LECTURE
from test_interview import finish
from study_engine import pipeline, runner
from study_engine.app import create_app
from study_engine.core import Settings

ASK = dict(skill='tutor', course=COURSE, record_type='sample')
UNKNOWN = 'chat-10000000-0000-4000-8000-000000000001'


@pytest.fixture
def chat(client, monkeypatch):
    """Asks a question and returns (chat id, the conversation the model was given)."""
    c, _ = client
    seen, original = [], runner.execute
    monkeypatch.setattr(runner, 'execute', lambda s, stop, req, data, deadline: (seen.append(data), original(s, stop, req, data, deadline))[1])

    def ask(prompt, chat_id='new', **other):
        job = finish(c, c.post('/api/jobs', json=ASK | dict(prompt=prompt, chat_id=chat_id) | other))
        return job['chat_id'], [(t['prompt'], t.get('answer')) for t in seen[-1]['conversation']]
    return ask


def titles(c):
    return [t['title'] for t in c.get(f'{BASE}/chats').json()['chats']]


def test_earlier_questions_and_answers_reach_the_model_oldest_first(chat):
    first, given = chat('기본키가 뭐야?')
    assert given == []
    assert chat('예시는?', first)[0] == first
    _, given = chat('방금 그거 다시', first)
    assert [q for q, _ in given] == ['기본키가 뭐야?', '예시는?']
    assert all(a.startswith('Fixture') for _, a in given)


def test_only_the_latest_ten_questions_are_sent(chat):
    first, _ = chat('질문 0')
    for n in range(1, 11):
        chat(f'질문 {n}', first)
    assert [q for q, _ in chat('마지막', first)[1]] == [f'질문 {n}' for n in range(1, 11)]


def test_chats_do_not_see_each_other(client, chat):
    c, _ = client
    keys, _ = chat('기본키가 뭐야?')
    joins, given = chat('조인이 뭐야?')
    assert given == [] and joins != keys
    assert titles(c) == ['조인이 뭐야?', '기본키가 뭐야?']
    assert [q for q, _ in chat('예시는?', keys)[1]] == ['기본키가 뭐야?']
    assert titles(c) == ['기본키가 뭐야?', '조인이 뭐야?']


def test_a_chat_lists_its_requests_with_their_sources(client, chat):
    c, _ = client
    path = f'01_Lectures/sample/{LECTURE}.md'
    first, _ = chat('요약해 줘', attachment_paths=[path])
    finish(c, c.post('/api/jobs', json=dict(skill='examiner', course=COURSE, record_type='sample', lecture_ids=[LECTURE], chat_id=first)))
    turns = c.get(f'{BASE}/chats/{first}').json()['turns']
    assert [(t['job']['skill'], t['prompt'], t['source_ids']) for t in turns] == [('tutor', '요약해 줘', [LECTURE]), ('examiner', None, [LECTURE])]
    assert turns[0]['job']['result']['answer']


def test_a_chat_outlives_the_job_retention_period(client, chat, tmp_path):
    c, _ = client
    kept, _ = chat('오래된 질문')
    loose = finish(c, c.post('/api/jobs', json=ASK | dict(prompt='대화 밖 질문')))['job_id']
    with sqlite3.connect(tmp_path / 'runtime/jobs.sqlite3') as db:
        db.execute('UPDATE jobs SET created=created-?, finished=finished-?', (30 * 86400,) * 2)
    assert [q for q, _ in chat('이어서', kept)[1]] == ['오래된 질문']
    assert c.get(f'/api/jobs/{loose}').status_code == 404


def test_deleting_a_chat_removes_it_and_its_memory(client, chat, tmp_path):
    c, _ = client
    gone, _ = chat('지울 질문')
    chat('남길 질문')
    assert c.delete(f'{BASE}/chats/{gone}').status_code == 204
    assert titles(c) == ['남길 질문']
    assert c.get(f'{BASE}/chats/{gone}').status_code == 404
    assert c.post('/api/jobs', json=ASK | dict(prompt='이어서', chat_id=gone)).json()['error']['code'] == 'chat_not_found'
    assert c.delete(f'{BASE}/chats/{gone}').status_code == 404


def test_a_chat_belongs_to_one_course_and_record_type(client, chat):
    c, _ = client
    mine, _ = chat('질문')
    other = c.post('/api/courses', json=dict(display_name='다른 과목')).json()['id']
    assert c.get(f'/api/courses/{other}/chats').json() == {'chats': []}
    assert c.get(f'/api/courses/{other}/chats/{mine}').status_code == 404
    assert c.delete(f'/api/courses/{other}/chats/{mine}').status_code == 404
    for place in (dict(course=other), dict(record_type='live')):
        assert c.post('/api/jobs', json=ASK | dict(prompt='질문', chat_id=mine) | place).status_code == 404


def test_requests_from_before_chats_become_one_chat(client, tmp_path):
    c, vault = client
    for prompt in ('첫 질문', '둘째 질문'):
        finish(c, c.post('/api/jobs', json=ASK | dict(prompt=prompt)))
    c.__exit__(None, None, None)
    settings = Settings(vault=vault, runtime=tmp_path / 'runtime')
    with sqlite3.connect(tmp_path / 'runtime/jobs.sqlite3') as db:
        db.execute('DROP TABLE chat_jobs')
    for _ in range(2):
        with TestClient(create_app(settings)) as again:
            [old] = again.get(f'{BASE}/chats').json()['chats']
            assert (old['title'], old['turns']) == ('첫 질문', 2)
    c.__enter__()


@pytest.mark.parametrize('chat_id', ['x', '', None, 1, ['new']])
def test_a_bad_chat_id_is_refused(client, chat_id):
    c, _ = client
    assert c.post('/api/jobs', json=ASK | dict(prompt='질문', chat_id=chat_id)).status_code == 422


def test_an_unknown_chat_is_not_found(client):
    c, _ = client
    assert c.post('/api/jobs', json=ASK | dict(prompt='질문', chat_id=UNKNOWN)).status_code == 404
    assert c.get(f'{BASE}/chats/{UNKNOWN}').status_code == 404
    assert c.post('/api/jobs', json=dict(skill='wiki_curator', course=COURSE, record_type='sample', feedback_id='fb-10000000-0000-4000-8000-000000000004', chat_id='new')).status_code == 422


@pytest.fixture
def modes(client, monkeypatch):
    """Runs any request in one chat and returns (job, what the model was given)."""
    c, vault = client
    seen, original, state = [], runner.execute, dict(chat='new')
    monkeypatch.setattr(runner, 'execute', lambda s, stop, req, data, deadline: (seen.append((req['skill'], data)), original(s, stop, req, data, deadline))[1])

    def run(skill, **fields):
        job = finish(c, c.post('/api/jobs', json=dict(skill=skill, course=COURSE, record_type='sample', chat_id=state['chat']) | fields))
        state['chat'] = job['chat_id']
        return job, next(data for s, data in reversed(seen) if s == skill)
    run.vault = vault
    return run


def test_a_question_sees_the_exam_grading_and_note_of_its_chat(modes):
    exam = modes('examiner', lecture_ids=[LECTURE], prompt='쉽게')[0]['result']['artifacts'][0]['id']
    modes('grader', exam_id=exam, submission_id='sub-10000000-0000-4000-8000-000000000003')
    modes('notes', lecture_ids=[LECTURE])
    made, graded, note = modes('tutor', prompt='1번 설명해 줘')[1]['conversation']
    assert (made['skill'], made['prompt']) == ('examiner', '쉽게')
    assert made['exam']['round'] == 2
    assert '기본키' in made['exam']['questions'][0]['prompt'] and made['exam']['questions'][0]['criteria']
    assert graded['exam'] == made['exam']
    assert graded['feedback']['total_possible'] == 2 and graded['feedback']['items'][0]['comment']
    assert note['note'].startswith('# ') and '핵심 개념' in note['note']


def test_exams_and_notes_see_the_chat_but_grading_does_not(modes):
    modes('tutor', prompt='NULL이 헷갈려')
    job, given = modes('examiner', lecture_ids=[LECTURE])
    assert [t['prompt'] for t in given['conversation']] == ['NULL이 헷갈려']
    assert [t['skill'] for t in modes('notes', lecture_ids=[LECTURE])[1]['conversation']] == ['tutor', 'examiner']
    given = modes('grader', exam_id=job['result']['artifacts'][0]['id'], submission_id='sub-10000000-0000-4000-8000-000000000003')[1]
    assert 'conversation' not in given


def test_a_deleted_result_file_is_left_out(modes):
    note = modes('notes', lecture_ids=[LECTURE])[0]['result']['artifacts'][0]['path']
    modes('tutor', prompt='질문')
    (modes.vault / COURSE / note).unlink()
    assert [t['skill'] for t in modes('tutor', prompt='이어서')[1]['conversation']] == ['tutor']


def test_a_long_chat_drops_its_oldest_requests(chat, monkeypatch):
    first, _ = chat('가' * 500)
    chat('짧은 질문', first)
    monkeypatch.setattr(pipeline, 'CONVERSATION_MAX', 400)
    assert [q for q, _ in chat('이어서', first)[1]] == ['짧은 질문']
