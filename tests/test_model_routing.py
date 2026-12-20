import json
import os
import shutil
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from study_engine.app import create_app
from study_engine.core import Settings, parse_models

SOURCE = Path(__file__).resolve().parent / 'fixtures' / 'vault'
RUNNER = Path(__file__).resolve().parent.parent / 'study_engine' / 'hermes_runner.py'
COURSE = '01_Sample_Course'
FONT = os.environ.get('TEST_PDF_FONT', '/Library/Fonts/Arial Unicode.ttf')

# Provider names drive the fake hermes below: 'broke' answers like an exhausted provider balance, 'limited' and 'gone' like a
# rate limit (in a result event, or on stderr with no result event), 'flaky' like any other provider error.
CHOICES = [
    dict(id='astra', label='GPT Astra', provider='openai-codex', model='gpt-astra-test'),
    dict(id='sol', label='GPT Sol', provider='openai-codex', model='gpt-sol-test'),
    dict(id='sonnet', label='Claude Sonnet', provider='broke', model='claude-sonnet-test'),
    dict(id='flaky', label='Flaky', provider='flaky', model='flaky-test'),
    dict(id='limited', label='Limited', provider='limited', model='limited-test'),
    dict(id='gone', label='Gone', provider='gone', model='gone-test'),
]
ROUTES = {
    'examiner': dict(choice='astra', reasoning='medium'),
    'grader': dict(choice='sol', reasoning='medium'),
    'tutor': dict(choice='sonnet', reasoning='medium', fallback='sol'),
    'interviewer': dict(choice='sol', reasoning='medium'),
}

FAKE_HERMES = '''#!{python}
import json, sys
argv = sys.argv[1:]
sys.stdin.read()
with open({log!r}, 'a') as f:
    f.write(json.dumps(argv) + '\\n')
provider = argv[argv.index('--provider') + 1] if '--provider' in argv else None
if provider == 'broke':
    event = dict(type='result', exit_code=1, text='Billing or credits exhausted: HTTP 402 insufficient_quota')
elif provider == 'limited':
    event = dict(type='result', exit_code=1, text='Rate limited after 3 retries', error='HTTP 429: The usage limit has been reached')
elif provider == 'gone':
    sys.stderr.write('HTTP 429: Too Many Requests\\n')
    sys.exit(1)
elif provider == 'flaky':
    event = dict(type='result', exit_code=1, text='HTTP 500 upstream error')
else:
    event = dict(type='result', exit_code=0, text=json.dumps(dict(answer='routed answer')))
print(json.dumps(event))
'''


def models(choices=CHOICES, routes=ROUTES):
    return parse_models(json.dumps(choices), json.dumps(routes))


@contextmanager
def live(tmp_path, routes=ROUTES):
    log = tmp_path / 'hermes_calls.jsonl'
    fake = tmp_path / 'hermes'
    fake.write_text(FAKE_HERMES.format(python=sys.executable, log=str(log)))
    fake.chmod(0o755)
    vault = tmp_path / 'vault'
    shutil.copytree(SOURCE, vault)
    choices, routes = models(routes=routes)
    settings = Settings(vault=vault, runtime=tmp_path / 'runtime', runner_mode='live', command=(sys.executable, str(RUNNER), '--hermes', str(fake)), font=FONT, choices=choices, routes=routes)
    with TestClient(create_app(settings)) as c:
        yield c, lambda: [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def finish(c, **extra):
    r = c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type='sample', prompt='요약') | extra)
    assert r.status_code == 202, r.text
    for _ in range(400):
        job = c.get(r.headers['location']).json()
        if job['status'] not in ('queued', 'running'):
            return job
        time.sleep(.05)
    pytest.fail('worker did not finish')


def flags(argv):
    return {k: argv[argv.index(k) + 1] for k in ('--provider', '--model', '--reasoning') if k in argv}


def test_env_config_parses_into_routes(monkeypatch):
    monkeypatch.setenv('MODEL_CHOICES', json.dumps(CHOICES))
    monkeypatch.setenv('TASK_MODELS', json.dumps(ROUTES))
    s = Settings.from_env()
    assert s.choices['astra'].model == 'gpt-astra-test'
    assert s.routes['tutor'] == ('sonnet', 'medium', 'sol')
    assert s.routes['interviewer'].choice == 'sol'


def test_config_is_optional(monkeypatch):
    monkeypatch.delenv('MODEL_CHOICES', raising=False)
    monkeypatch.delenv('TASK_MODELS', raising=False)
    s = Settings.from_env()
    assert (s.choices, s.routes) == ({}, {})


@pytest.mark.parametrize('choices, routes', [
    ('not json', '{}'),
    ('{}', '{}'),
    (json.dumps([CHOICES[0] | dict(extra=1)]), '{}'),
    (json.dumps([CHOICES[0], CHOICES[0]]), '{}'),
    (json.dumps([CHOICES[0] | dict(model='--api-key')]), '{}'),
    (json.dumps([CHOICES[0] | dict(provider='')]), '{}'),
    (json.dumps([CHOICES[0] | dict(label=' ')]), '{}'),
    (json.dumps(CHOICES), json.dumps({'wiki_curator': dict(choice='sol')})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(choice='gemini')})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(choice=['sol'])})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(reasoning='medium')})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(choice='sol', reasoning='extreme')})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(choice='sol', fallback='sol')})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(choice='sol', fallback='gemini')})),
    (json.dumps(CHOICES), json.dumps({'tutor': dict(choice='sol', effort='medium')})),
])
def test_invalid_config_fails_at_startup(monkeypatch, choices, routes):
    monkeypatch.setenv('MODEL_CHOICES', choices)
    monkeypatch.setenv('TASK_MODELS', routes)
    with pytest.raises(ValueError):
        Settings.from_env()


def test_models_endpoint_lists_choices_and_defaults(tmp_path):
    with live(tmp_path) as (c, _):
        body = c.get('/api/models').json()
    assert body['choices'] == CHOICES
    assert body['defaults'] == {
        'examiner': dict(choice='astra', label='GPT Astra', reasoning='medium', fallback=None),
        'grader': dict(choice='sol', label='GPT Sol', reasoning='medium', fallback=None),
        'tutor': dict(choice='sonnet', label='Claude Sonnet', reasoning='medium', fallback='sol'),
        'interviewer': dict(choice='sol', label='GPT Sol', reasoning='medium', fallback=None),
    }


@pytest.mark.parametrize('body, status', [
    (dict(skill='tutor', prompt='요약', model='gemini'), 400),
    (dict(skill='tutor', prompt='요약', model=None), 400),
    (dict(skill='tutor', prompt='요약', model=['sol']), 400),
    (dict(skill='wiki_curator', feedback_id='fb-10000000-0000-4000-8000-000000000004', model='sol'), 422),
])
def test_model_override_is_validated(tmp_path, body, status):
    with live(tmp_path) as (c, calls):
        r = c.post('/api/jobs', json=dict(course=COURSE, record_type='sample') | body)
        assert r.status_code == status, r.text
        assert calls() == []


def test_hermes_gets_provider_before_chat(tmp_path):
    with live(tmp_path) as (c, calls):
        assert finish(c, model='astra')['status'] == 'succeeded'
    [argv] = calls()
    assert argv[:3] == ['--provider', 'openai-codex', 'chat']
    assert argv.index('--model') > argv.index('chat') and argv.index('--reasoning') > argv.index('chat')


def test_automatic_route_falls_back_on_exhausted_credit(tmp_path):
    with live(tmp_path) as (c, calls):
        job = finish(c)
    assert job['status'] == 'succeeded', job
    assert job['result']['answer'] == 'routed answer'
    assert job['result']['answered_by'] == dict(id='sol', label='GPT Sol', reasoning='medium', fallback_from='sonnet')
    assert [flags(a) for a in calls()] == [
        {'--provider': 'broke', '--model': 'claude-sonnet-test', '--reasoning': 'medium'},
        {'--provider': 'openai-codex', '--model': 'gpt-sol-test', '--reasoning': 'medium'},
    ]


@pytest.mark.parametrize('choice', ['limited', 'gone'])
def test_rate_limit_falls_back_like_exhausted_credit(tmp_path, choice):
    with live(tmp_path, ROUTES | dict(tutor=dict(choice=choice, reasoning='medium', fallback='sol'))) as (c, calls):
        job = finish(c)
    assert job['status'] == 'succeeded', job
    assert job['result']['answered_by']['fallback_from'] == choice
    assert [flags(a)['--provider'] for a in calls()] == [choice, 'openai-codex']


def test_explicit_pick_never_falls_back(tmp_path):
    with live(tmp_path) as (c, calls):
        job = finish(c, model='sonnet')
    assert (job['status'], job['error']['code'], job['result']) == ('failed', 'model_unavailable', None)
    assert [flags(a)['--provider'] for a in calls()] == ['broke']


def test_override_replaces_the_route_model(tmp_path):
    with live(tmp_path) as (c, calls):
        job = finish(c, model='astra')
    assert job['result']['answered_by'] == dict(id='astra', label='GPT Astra', reasoning='medium', fallback_from=None)
    assert [flags(a) for a in calls()] == [{'--provider': 'openai-codex', '--model': 'gpt-astra-test', '--reasoning': 'medium'}]


def test_other_failures_do_not_fall_back(tmp_path):
    with live(tmp_path, ROUTES | {'tutor': dict(choice='flaky', fallback='sol')}) as (c, calls):
        job = finish(c)
    assert (job['status'], job['error']['code']) == ('failed', 'runner_failed')
    assert [flags(a)['--provider'] for a in calls()] == ['flaky']


def test_exhausted_route_without_fallback_reports_model_unavailable(tmp_path):
    with live(tmp_path, {'tutor': dict(choice='sonnet')}) as (c, calls):
        job = finish(c)
    assert (job['status'], job['error']['code']) == ('failed', 'model_unavailable')
    assert len(calls()) == 1


def test_unrouted_skill_runs_profile_default(tmp_path):
    with live(tmp_path, {}) as (c, calls):
        job = finish(c)
        assert 'answered_by' not in job['result']
        picked = finish(c, model='astra')
    assert picked['result']['answered_by'] == dict(id='astra', label='GPT Astra', reasoning=None, fallback_from=None)
    default, override = calls()
    assert flags(default) == {} and default[0] == 'chat'
    assert flags(override) == {'--provider': 'openai-codex', '--model': 'gpt-astra-test'}


def test_fixture_mode_ignores_routing(tmp_path):
    vault = tmp_path / 'vault'
    shutil.copytree(SOURCE, vault)
    choices, routes = models()
    with TestClient(create_app(Settings(vault=vault, runtime=tmp_path / 'runtime', font=FONT, choices=choices, routes=routes))) as c:
        job = finish(c, model='sonnet')
    assert job['status'] == 'succeeded', job
    assert 'answered_by' not in job['result']
