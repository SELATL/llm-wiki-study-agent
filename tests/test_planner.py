"""The weekly planner, and the recall exams it makes 3, 7 and 30 days after a week was studied."""
import json
import shutil
import sqlite3
import time
from datetime import date, timedelta

import pytest
from test_api import client, BASE, COURSE, LECTURE
from test_interview import finish
from test_memory import study
from study_engine import planner, runner
from study_engine.core import Error

URL = f'{BASE}/planner'
DAY = date(2026, 3, 2)


class Term:
    """A course on a calendar the test moves by hand."""

    def __init__(self, study, monkeypatch):
        self.study, self.c, self.vault, self.day = study, study.c, study.vault, DAY
        monkeypatch.setattr(planner, 'today', lambda: self.day)

    def weeks(self, n):
        return self.c.put(URL, json=dict(weeks=n))

    def week(self, n, **changes):
        r = self.c.patch(f'{URL}/{n}', json=changes)
        assert r.status_code == 200, r.text
        return self.row(n)

    def row(self, n):
        return self.c.get(URL).json()['rows'][n - 1]

    def states(self, n=1):
        return [r['state'] for r in self.row(n)['recalls']]

    def lecture(self, name='1주차.md'):
        data = (self.vault / COURSE / f'01_Lectures/sample/{LECTURE}.md').read_bytes()
        return self.c.post('/api/uploads', data=dict(course=COURSE, record_type='live', kind='lecture'), files=dict(file=(name, data, 'text/plain'))).json()['id']

    def upload(self, name, text):
        return self.c.post('/api/uploads', data=dict(course=COURSE, record_type='live', kind='lecture'), files=dict(file=(name, text.encode(), 'text/plain'))).json()['id']

    def go(self, days):
        """Moves to that many days after the first and lets the schedule run until it has nothing left to do."""
        self.day, worker = DAY + timedelta(days=days), self.c.app.state.worker
        for _ in range(200):
            worker.check_schedule()
            time.sleep(.03)
            with sqlite3.connect(self.study.runtime / 'jobs.sqlite3') as db:
                busy = db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running')").fetchone()
            if not busy and not {'due', 'making'} & {s['state'] for r in self.c.get(URL).json()['rows'] for s in r['recalls']}:
                return
        pytest.fail('recall exams did not finish')

    def exams(self):
        return [e for e in self.c.get(f'{BASE}/exams').json()['exams'] if e['record_type'] == 'live']


@pytest.fixture
def term(study, monkeypatch):
    return Term(study, monkeypatch)


def test_the_planner_starts_empty_and_takes_1_to_99_weeks(term):
    assert term.c.get(URL).json() == dict(weeks=None, rows=[])
    for bad in (0, 100, -1, '15', True, None):
        assert term.weeks(bad).status_code == 422, bad
    assert not (term.vault / COURSE / 'planner.md').exists()
    for good in (1, 99, 15):
        assert len(term.weeks(good).json()['rows']) == good
    assert term.row(15) == dict(week=15, progress='', difficulty=None, studied_on=None, status='planned', recalls=[])


def test_a_week_is_saved_to_the_vault_and_a_smaller_count_loses_nothing(term):
    term.weeks(15)
    term.week(15, progress='반복문 | while', difficulty='high', studied_on='2026-03-01', status='in_progress')
    assert '| 15주차 | 반복문 \\| while | 상 | 2026-03-01 | 진행중 |' in (term.vault / COURSE / 'planner.md').read_text()
    term.weeks(3)
    assert term.c.patch(f'{URL}/15', json=dict(progress='x')).status_code == 404
    term.weeks(20)
    assert (term.row(15)['progress'], term.row(15)['difficulty']) == ('반복문 | while', 'high')


@pytest.mark.parametrize('bad', [dict(week=2), dict(status='끝'), dict(difficulty='top'), dict(studied_on='2026-02-30'), dict(studied_on=['x']), dict(progress='a\nb'),
                                 dict(progress='x' * 501), dict(scheduled_on='2026-03-01'), {}, dict(status='done', studied_on=5)])
def test_bad_week_values_are_refused(term, bad):
    term.weeks(3)
    assert term.c.patch(f'{URL}/1', json=bad).status_code == 422
    assert term.row(1)['status'] == 'planned'


def test_weeks_outside_the_planner_do_not_exist(term):
    assert term.c.patch(f'{URL}/1', json=dict(progress='x')).status_code == 404
    term.weeks(3)
    for week in ('0', '4', '100', 'x'):
        assert term.c.patch(f'{URL}/{week}', json=dict(progress='x')).status_code == 404


def test_a_hand_broken_planner_is_reported_and_left_alone(term):
    term.weeks(3)
    path = term.vault / COURSE / 'planner.md'
    path.write_text(path.read_text().replace('weeks: 3', 'weeks: 300'))
    before = path.read_bytes()
    assert term.c.get(URL).json()['error']['code'] == 'planner_schema_conflict'
    assert term.weeks(5).status_code == 409 and path.read_bytes() == before
    path.write_text(before.decode().replace('weeks: 300', 'weeks: 3') + '\n내가 쓴 메모\n')
    term.week(1, progress='반복문')
    assert '내가 쓴 메모' in path.read_text() and '| 1주차 | 반복문 |' in path.read_text()


def test_a_finished_week_gets_one_exam_on_each_day(term):
    lecture = term.lecture()
    term.weeks(3)
    row = term.week(1, status='done', progress='기본키')
    assert row['studied_on'] == '2026-03-02'
    assert [(r['stage'], r['due_on'], r['state']) for r in row['recalls']] == [(3, '2026-03-05', 'scheduled'), (7, '2026-03-09', 'scheduled'), (30, '2026-04-01', 'scheduled')]
    term.go(2)
    assert term.exams() == []
    for day, made in ((3, 1), (4, 1), (7, 2), (29, 2), (30, 3), (60, 3)):
        term.go(day)
        assert len(term.exams()) == made, day
    assert sorted((e['recall'] for e in term.exams()), key=lambda r: r['stage']) == [dict(week=1, stage=s, studied_on='2026-03-02') for s in (3, 7, 30)]
    assert term.states() == ['ready'] * 3
    first = next(e for e in term.exams() if e['recall']['stage'] == 3)
    text = term.c.get(first['download_url']).text
    assert lecture in text and '3일 액티브 리콜' in text.partition('\n---\n')[2]


def test_a_recall_is_built_from_the_weaknesses_and_the_week(term):
    term.lecture('개론.md')
    named = term.lecture('기본키 정리.md')
    term.lecture('나중.md')
    term.study.ask('기본키랑 NULL이 헷갈려')
    term.study.ask('다음')
    term.weeks(3)
    term.week(1, status='done', progress='기본키', difficulty='high')
    term.go(3)
    given = term.study.given('examiner')
    assert [i['issue_id'] for i in given['priority_issues']] == ['pk-null']
    assert given['lectures'][0]['id'] == named
    assert given['recall'] == dict(after='3일', progress='기본키', difficulty='상', earlier_questions=[])
    term.go(7)
    assert term.study.given('examiner')['recall']['earlier_questions']


def test_lectures_are_chosen_by_what_they_say(term, monkeypatch):
    robot = term.upload('4.txt', '월드는 로봇이 사는 세상이다.\n비퍼는 월드에 놓는 물건이다.')
    loop = term.upload('2.txt', 'while 반복문은 조건이 참인 동안 되풀이한다.')
    for n in range(6):
        term.upload(f'x{n}.txt', f'데이터 분석 {n}. 조건을 정리한다.')
    monkeypatch.setattr(planner, 'LECTURES', 2)
    term.weeks(3)
    term.week(1, status='done', progress='비퍼의 뜻, while 반복문')
    term.go(3)
    assert {l['id'] for l in term.study.given('examiner')['lectures']} == {robot, loop}


def test_reading_lectures_stops_in_time_and_continues_at_the_next_exam(term, monkeypatch):
    ids = [term.upload(f'{n}.txt', f'주제{n} 설명') for n in range(3)]
    monkeypatch.setattr(planner, 'READING', -1)
    term.weeks(3)
    term.week(1, status='done', progress='주제0')
    term.go(3)
    assert term.states()[0] == 'ready'
    monkeypatch.setattr(planner, 'READING', .35)
    term.go(7)
    assert [l['id'] for l in term.study.given('examiner')['lectures']][0] == ids[0]


def test_the_study_date_sets_the_days_and_unfinishing_cancels_them(term):
    term.lecture()
    term.weeks(3)
    assert [r['due_on'] for r in term.week(1, status='done', studied_on='2026-03-01')['recalls']] == ['2026-03-04', '2026-03-08', '2026-03-31']
    assert term.week(1, status='in_progress')['recalls'] == []
    term.go(40)
    assert term.exams() == []


def test_days_already_over_when_the_week_is_finished_are_not_made_up(term):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done', studied_on='2026-02-25')
    term.week(2, status='done', studied_on='2026-02-27')
    term.go(0)
    assert term.states(1) == ['passed', 'scheduled', 'scheduled'] and term.states(2) == ['ready', 'scheduled', 'scheduled']


def test_after_a_long_break_only_the_latest_stage_is_made(term):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    term.go(8)
    assert term.states() == ['passed', 'ready', 'scheduled'] and len(term.exams()) == 1


def test_marking_a_week_done_twice_makes_no_second_exam(term):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    term.go(3)
    term.week(1, status='planned')
    term.week(1, status='done', studied_on='2026-03-02')
    term.go(4)
    assert len(term.exams()) == 1


def test_a_course_without_lectures_waits_for_one(term):
    term.weeks(3)
    term.week(1, status='done')
    term.go(3)
    assert term.states()[0] == 'no_lecture'
    term.lecture()
    term.go(3)
    assert term.states()[0] == 'ready'


def test_a_failed_exam_is_tried_again_later_and_then_given_up(term, monkeypatch):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    original, broken = runner.execute, [True]

    def execute(s, stop, req, data, deadline):
        if broken[0] and req['skill'] == 'examiner':
            raise Error('model_unavailable')
        return original(s, stop, req, data, deadline)
    monkeypatch.setattr(runner, 'execute', execute)
    term.go(3)
    assert term.states()[0] == 'retrying'
    term.go(3)
    with sqlite3.connect(term.study.runtime / 'jobs.sqlite3') as db:
        assert db.execute('SELECT tries FROM recalls').fetchall() == [(1,)]
    monkeypatch.setattr(planner, 'RETRY', (0, 0))
    with sqlite3.connect(term.study.runtime / 'jobs.sqlite3') as db:
        db.execute('UPDATE recalls SET retry_at=0')
    for _ in range(6):
        term.go(3)
    assert term.states()[0] == 'failed' and term.c.get('/api/recalls').json() == dict(unread=0, items=[])
    broken[0] = False
    term.go(7)
    assert term.states() == ['passed', 'ready', 'scheduled']


def test_a_hidden_course_makes_and_announces_nothing(term):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    term.go(3)
    assert term.c.get('/api/recalls').json()['unread'] == 1
    term.c.patch(f'/api/courses/{COURSE}', json=dict(archived=True))
    assert term.c.get('/api/recalls').json() == dict(unread=0, items=[])
    term.day = DAY + timedelta(days=7)
    term.c.app.state.worker.check_schedule()
    time.sleep(.3)
    assert len(term.exams()) == 1


def test_a_lost_runtime_database_does_not_repeat_exams(term):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    term.go(3)
    with sqlite3.connect(term.study.runtime / 'jobs.sqlite3') as db:
        db.execute('DELETE FROM recalls')
    term.go(3)
    assert len(term.exams()) == 1 and term.states()[0] == 'ready' and term.c.get('/api/recalls').json()['unread'] == 0


def test_notices_are_unread_until_marked(term):
    term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    term.week(2, status='done')
    term.go(3)
    inbox = term.c.get('/api/recalls').json()
    title = next(c['title'] for c in term.c.get('/api/courses').json()['courses'] if c['id'] == COURSE)
    assert inbox['unread'] == 2 and {(i['course_title'], i['week'], i['stage'], i['read']) for i in inbox['items']} == {(title, 1, 3, False), (title, 2, 3, False)}
    first = inbox['items'][0]['exam_id']
    assert term.c.post('/api/recalls/read', json=dict(exam_ids=[first])).json()['unread'] == 1
    assert [i['read'] for i in term.c.get('/api/recalls').json()['items']] == [True, False]
    assert term.c.post('/api/recalls/read', json=dict(exam_ids=['x'])).status_code == 422


def test_recalls_take_no_round_number(term, monkeypatch):
    lecture = term.lecture()
    term.weeks(3)
    term.week(1, status='done')
    body = dict(skill='examiner', course=COURSE, record_type='live', lecture_ids=[lecture])
    finish(term.c, term.c.post('/api/jobs', json=body))
    term.go(3)
    time.sleep(1.1)
    second = finish(term.c, term.c.post('/api/jobs', json=body | dict(chat_id='new')))
    headers, original = [], runner.media

    def media(s, stop, op, ext, data, deadline):
        if op == 'render':
            headers.append(json.loads(data)['header'])
        return original(s, stop, op, ext, data, deadline)
    monkeypatch.setattr(runner, 'media', media)
    for e in term.exams():
        r = term.c.get(e['download_url'] + '?format=pdf')
        assert r.status_code == 200, r.text
    assert sorted((h.get('round') or 0, h.get('title')) for h in headers) == [(0, '<3일 액티브 리콜>'), (1, None), (2, None)]
    term.study.ask('2번 설명해 줘', second['chat_id'])
    assert term.study.given()['conversation'][-1]['exam']['round'] == 2


def test_a_student_cannot_request_a_recall_directly(term):
    r = term.c.post('/api/jobs', json=dict(skill='examiner', course=COURSE, record_type='live', lecture_ids=[term.lecture()], recall=dict(week=1, stage=3, studied_on='2026-03-02')))
    assert r.status_code == 422


def test_a_recall_pdf_shows_its_title():
    import os
    from test_pdf_exam import FONT, pages, render
    exam = ('---\nid: exam-10000000-0000-4000-8000-000000000009\ncourse: 02_Course\nrecord_type: live\ncreated_at: "2026-12-20T09:37:00Z"\n'
            'questions:\n- id: q01\n  prompt: 문제\n  criteria:\n  - {id: c01, answer: 답, points: 5}\n  source_refs: []\n---\n# 시험\n')
    assert '<7일 액티브 리콜>' in pages(render(exam.encode(), FONT, {}, dict(course='데이터베이스', title='<7일 액티브 리콜>')))[0]


def test_a_second_vault_with_the_same_course_sees_none_of_the_first_ones_chats_or_recalls(term, tmp_path):
    other = tmp_path / 'other'
    shutil.copytree(term.vault, other)
    use = lambda path: term.c.put('/api/settings', json=dict(vault_path=path and str(path))).status_code
    term.lecture()
    chat = term.study.ask('기본키랑 NULL이 헷갈려')
    term.weeks(1)
    term.week(1, status='done')
    term.go(3)
    assert term.c.get('/api/recalls').json()['unread'] == 1

    assert use(other) == 200
    assert term.c.get(f'{BASE}/chats').json() == dict(chats=[]) and term.c.get(f'{BASE}/chats/{chat}').status_code == 404
    assert term.c.delete(f'{BASE}/chats/{chat}').status_code == 404
    assert term.c.get('/api/recalls').json() == dict(unread=0, items=[])
    # Starting a chat summarises the earlier ones of this vault only.
    term.study.ask('새 주제')
    assert not list(other.glob('**/08_Chats/**/*.md')) and '헷갈려' not in (other / COURSE / '05_Wiki/unknowns.md').read_text()

    assert use(None) == 200
    assert [x['id'] for x in term.c.get(f'{BASE}/chats').json()['chats']] == [chat] and term.c.get('/api/recalls').json()['unread'] == 1
