import json
import time
from threading import Event

import pytest

from test_api import client, BASE, LECTURE, COURSE, SUB
from test_model_routing import CHOICES, ROUTES
from konkuk_engine import runner, fixture_runner
from konkuk_engine.core import parse_models

URL = BASE + '/interviews'
START = dict(lecture_ids=[LECTURE], record_type='sample')
WIKI = BASE + '/interview-weaknesses'


def finish(c, response, status='succeeded'):
    assert response.status_code == 202, response.text
    for _ in range(200):
        job = c.get(response.headers['location']).json()
        if job['status'] not in ('queued', 'running'):
            assert job['status'] == status, job
            return job
        time.sleep(.025)
    pytest.fail('timeout')


def start(c, **options):
    r = c.post(URL, json=START | options)
    finish(c, r)
    return URL + '/' + r.json()['session_id']


def turn(c, url, action='answer', message='', **extra):
    r = c.post(url + '/turns', json=dict(action=action, message=message, **extra))
    return finish(c, r)['result']


@pytest.mark.parametrize('msg', ['', '뭘 모르는지 모르겠어'])
def test_start_resume_return_end(client, msg):
    c, vault = client
    url = start(c, message=msg)
    first = c.get(url).json()
    assert first['state']['last_question'].count('?') == 1
    assert c.get(URL).json()['sessions'][0]['id'] == first['id']
    turn(c, url, message='힌트 줘')
    assert c.get(url).json()['state']['hint_used']
    for _ in range(2):
        turn(c, url, 'explain')
    assert len(c.get(url).json()['state']['return_to']) == 2
    turn(c, url, 'back')
    assert not c.get(url).json()['state']['return_to']
    turn(c, url, 'skip')
    result = turn(c, url, message='인터뷰 종료')
    assert set(result['summary']) == {'independent', 'fixed_with_help', 'still_stuck', 'not_asked'}
    assert result['next_question'].endswith('?')
    assert c.get(url).json()['status'] == 'ended'
    assert c.get(URL).json()['sessions'] == []
    assert c.post(url + '/turns', json={'action': 'hint'}).status_code == 409
    assert c.get(WIKI).json()['issues'] == []
    assert not (vault / COURSE / '05_Wiki/interview_weaknesses.md').exists()


@pytest.mark.parametrize('options,code', [
    ({'lecture_ids': []}, 422), ({'lecture_ids': [SUB]}, 422), ({'lecture_ids': [LECTURE]*2}, 422),
    ({'record_type': 'live'}, 404), ({'model': 'unknown'}, 400), ({'course': COURSE}, 422)])
def test_invalid(client, options, code):
    c, _ = client
    assert c.post(URL, json=START | options).status_code == code


def test_confirmed_history(client):
    c, vault = client
    url = start(c)
    quote = c.get(url).json()['state']['evidence']['quote']
    turn(c, url, message='모르겠어')
    turn(c, url, 'hint')
    turn(c, url, message=quote)
    assert not c.get(WIKI).json()['issues']
    turn(c, url, 'end')
    url = start(c)
    turn(c, url, message=quote)
    turn(c, url, 'end')
    issue, = c.get(WIKI).json()['issues']
    assert issue['priority'] == 'low'
    assert [a['help_status'] for a in issue['history']] == ['stuck', 'after_hint', 'independent']
    assert '학생의 표현' in (vault / COURSE / '05_Wiki/interview_weaknesses.md').read_text()


def test_busy_failure_retry(client, monkeypatch):
    c, _ = client
    url = start(c)
    before = c.get(url).json()
    gate = Event()

    def fail(settings, stop, req, data, deadline):
        gate.wait(3)
        out = fixture_runner.run(dict(skill='interviewer', input=data))['output']
        out['evidence']['lecture_id'] = LECTURE[:-1] + '9'
        return out, None

    with monkeypatch.context() as patch:
        patch.setattr(runner, 'execute', fail)
        r = c.post(url + '/turns', json=dict(message='x'))
        assert c.post(url + '/turns', json=dict(action='end')).json()['error']['code'] == 'interview_busy'
        gate.set()
        assert finish(c, r, 'failed')['error']['code'] == 'runner_output_invalid'
    assert c.get(url).json() == before
    turn(c, url, message='다시')
    assert c.post(url + '/turns', json=dict(action='hint', revision=2)).status_code == 409


def test_changed_material(client):
    c, vault = client
    url = start(c)
    turn(c, url, message='모르겠어')
    (vault / COURSE / f'01_Lectures/sample/{LECTURE}.md').write_text('다른 자료')
    turn(c, url, 'end')
    assert not c.get(WIKI).json()['issues']


def test_routing(client, monkeypatch):
    c, _ = client
    settings = c.app.state.worker.s
    choices, routes = parse_models(json.dumps(CHOICES), json.dumps(ROUTES))
    settings.choices.update(choices)
    settings.routes.update(routes)
    original = runner.invoke

    def invoke(s, stop, argv, raw, deadline, **kwargs):
        if '--model' not in argv:
            return original(s, stop, argv, raw, deadline, **kwargs)
        req = json.loads(raw)
        assert not req['course'] and 'course_guide' not in req['input']
        assert argv[argv.index('--reasoning')+1] == 'medium'
        return json.dumps(fixture_runner.run(req)).encode()
    monkeypatch.setattr(runner, 'invoke', invoke)
    from dataclasses import replace
    p = c.app.state.worker.execute.__self__
    monkeypatch.setattr(p, 's', replace(settings, runner_mode='live'))
    url = start(c)
    assert c.get(url).json()['turns'][-1]['answered_by']['id'] == 'sol'
    assert turn(c, url, 'hint', model='astra')['answered_by']['id'] == 'astra'
