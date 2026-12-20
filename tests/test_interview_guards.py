"""Exercise the API with intentionally inconsistent model responses."""
import pytest
from test_api import client
from test_interview import start, turn, finish, WIKI
from konkuk_engine import fixture_runner, runner


def scripted(monkeypatch, **fields):
    def invoke(settings, stop, req, data, deadline):
        out = fixture_runner.run(dict(skill='interviewer', input=data))['output']
        if data['action'] == 'answer':
            out.update(fields)
        return out, None
    monkeypatch.setattr(runner, 'execute', invoke)


def test_restore_help(client):
    c, _ = client
    url = start(c)
    turn(c, url, 'hint')
    original = c.get(url).json()['state']
    turn(c, url, 'explain')
    turn(c, url, 'explain')
    turn(c, url, 'back')
    state = c.get(url).json()['state']
    assert state['hint_used'] and state['last_question'] == original['last_question']
    assert not state['return_to']


@pytest.mark.parametrize('flag', ['deferred', 'scope_changed'])
def test_no_judgment(client, monkeypatch, flag):
    c, _ = client
    url = start(c)
    turn(c, url, 'explain')
    scripted(monkeypatch, **{flag: True}, scope='두 번째 절만')
    turn(c, url, message='모르겠어')
    if flag == 'scope_changed':
        assert not c.get(url).json()['state']['return_to']
    turn(c, url, 'end')
    assert not c.get(WIKI).json()['issues']


def test_correction(client, monkeypatch):
    c, _ = client
    url = start(c)
    turn(c, url, message='모르겠어')
    scripted(monkeypatch, retract=[3])
    turn(c, url, message='원문을 다시 확인해 줘')
    turn(c, url, 'end')
    assert not c.get(WIKI).json()['issues']


def test_two_questions_rejected(client, monkeypatch):
    c, _ = client
    url = start(c)
    scripted(monkeypatch, reply='무슨 뜻이야? 왜 그렇게 생각했어?')
    r = c.post(url + '/turns', json={'message': '다시'})
    assert finish(c, r, 'failed')['error']['code'] == 'runner_output_invalid'
    assert len(c.get(url).json()['turns']) == 2
