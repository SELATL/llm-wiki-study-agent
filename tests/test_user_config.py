import json
import os
import shutil
import stat
import sys
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from study_engine import backends, user_config
from study_engine.app import create_app
from study_engine.core import Settings
from test_api import COURSE, SOURCE
from test_model_routing import finish, flags, live

FONT = os.environ.get('TEST_PDF_FONT', '/Library/Fonts/Arial Unicode.ttf')
KEY = 'sk-test-0000000000001234'


@contextmanager
def app(tmp_path, **kw):
    vault = tmp_path / 'vault'
    shutil.copytree(SOURCE, vault)
    with TestClient(create_app(Settings(vault=vault, runtime=tmp_path / 'runtime', font=FONT, **kw))) as c:
        yield c


def stored(tmp_path):
    return tmp_path / 'runtime' / 'user_config.json'


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def direct(**extra):
    return dict(llm=dict(backend='direct', direct=dict(provider='openai', model='gpt-test') | extra))


def test_without_file_reports_env_settings_and_writes_nothing(tmp_path):
    with app(tmp_path) as c:
        body = c.get('/api/settings').json()
    assert body['config_error'] is False and body['needs_setup'] is True
    assert body['sources'] == {'llm': 'env', 'vault': 'env', 'branding': 'env'}
    assert body['llm']['backend'] == 'fixture'
    assert body['llm']['direct'] == {'provider': 'openai', 'base_url': None, 'model': None, 'has_api_key': False, 'api_key_masked': None}
    assert body['vault'] == {'path': str(tmp_path / 'vault'), 'ready': True, 'workspace_default': str(user_config.WORKSPACE)}
    assert not stored(tmp_path).exists()


def test_key_is_masked_and_file_stays_0600(tmp_path):
    with app(tmp_path) as c:
        r = c.put('/api/settings', json=direct(api_key=KEY))
        assert r.status_code == 200, r.text
        assert KEY not in r.text and KEY not in c.get('/api/settings').text
        body = r.json()
        assert body['llm']['direct']['has_api_key'] is True and body['llm']['direct']['api_key_masked'] == 'sk-...1234'
        assert body['llm']['backend'] == 'direct' and body['sources']['llm'] == 'user_config' and body['needs_setup'] is False
        assert mode(stored(tmp_path)) == 0o600
        assert json.loads(stored(tmp_path).read_text())['llm']['direct']['api_key'] == KEY

        stored(tmp_path).chmod(0o644)
        r = c.put('/api/settings', json=dict(branding=dict(app_name='My Study', workspace_name=None)))
        assert r.status_code == 200 and mode(stored(tmp_path)) == 0o600
        assert r.json()['llm']['direct']['has_api_key'] is True  # omitted key is kept
        assert r.json()['branding'] == {'app_name': 'My Study', 'workspace_name': None}

        r = c.put('/api/settings', json=direct(api_key=''))
        assert r.json()['llm']['direct'] == {'provider': 'openai', 'base_url': None, 'model': 'gpt-test', 'has_api_key': False, 'api_key_masked': None}
    assert [p.name for p in stored(tmp_path).parent.iterdir() if p.name.startswith('.user_config')] == []



def test_a_stored_key_is_not_carried_to_another_service(tmp_path):
    with app(tmp_path) as c:
        c.put('/api/settings', json=direct(api_key=KEY))
        moved = dict(llm=dict(backend='direct', direct=dict(provider='openai_compatible', base_url='https://ai.example.ac.kr/v1', model='m')))
        assert c.put('/api/settings', json=moved).json()['llm']['direct']['has_api_key'] is False
        assert KEY not in stored(tmp_path).read_text()
        moved['llm']['direct'] |= dict(provider='anthropic', api_key=KEY)
        assert c.put('/api/settings', json=moved).json()['llm']['direct']['has_api_key'] is True


@pytest.mark.parametrize('key, masked', [(KEY, 'sk-...1234'), ('short-key9', '...y9'), ('abc', '...'), (None, None)])
def test_mask(key, masked):
    assert user_config.mask(key) == masked


@pytest.mark.parametrize('content', [b'{not json', b'{"version": 2}', b'{"version": 1, "extra": true}', json.dumps({'version': 1, 'llm': {'backend': 'shell'}}).encode()])
def test_invalid_file_is_ignored(tmp_path, content):
    stored(tmp_path).parent.mkdir()
    stored(tmp_path).write_bytes(content)
    with app(tmp_path) as c:
        body = c.get('/api/settings').json()
        assert body['config_error'] is True and body['llm']['backend'] == 'fixture' and body['sources']['llm'] == 'env'
        assert finish(c)['status'] == 'succeeded'
        # Saving replaces the broken file.
        assert c.put('/api/settings', json=dict(branding=dict(app_name='Fixed'))).json()['config_error'] is False


@pytest.mark.parametrize('patch', [
    dict(unknown=1),
    dict(llm=dict(backend='bash')),
    dict(llm=dict(direct=dict(provider='azure'))),
    dict(llm=dict(direct=dict(base_url='http://example.com/v1'))),
    dict(llm=dict(direct=dict(base_url='https://user:pw@example.com/v1'))),
    dict(llm=dict(direct=dict(model='--dangerous'))),
    dict(llm=dict(claude_cli=dict(model='x' * 129))),
    dict(branding=dict(app_name='a\nb')),
    dict(branding=dict(app_name='x' * 81)),
    dict(llm=dict(direct=dict(api_key=KEY + ' extra'))),
    [1],
])
def test_invalid_patch_is_rejected_without_echo(tmp_path, patch):
    with app(tmp_path) as c:
        r = c.put('/api/settings', json=patch)
        assert r.status_code == 422 and r.json()['error']['code'] == 'validation_error'
        assert KEY not in r.text
    assert not stored(tmp_path).exists()


def test_loopback_http_base_url_is_allowed(tmp_path):
    with app(tmp_path) as c:
        r = c.put('/api/settings', json=dict(llm=dict(backend='direct', direct=dict(provider='openai_compatible', base_url='http://localhost:11434/v1', model='llama3'))))
        assert r.status_code == 200 and r.json()['llm']['direct']['base_url'] == 'http://localhost:11434/v1'


def test_no_file_keeps_env_hermes_routing_and_a_stored_backend_overrides_it(tmp_path, monkeypatch):
    fake = tmp_path / 'claude'
    fake.write_text(f'#!{sys.executable}\nimport json,sys\nsys.stdin.read()\nprint(json.dumps(dict(type="result",subtype="success",is_error=False,result=json.dumps(dict(answer="from claude")))))\n')
    fake.chmod(0o755)
    monkeypatch.setattr(backends, 'find', lambda name: str(fake) if name == 'claude' else None)
    with live(tmp_path) as (c, calls):
        assert c.get('/api/settings').json()['llm']['backend'] == 'hermes'
        job = finish(c)
        assert job['result']['answer'] == 'routed answer' and [flags(a)['--provider'] for a in calls()] == ['broke', 'openai-codex']
        assert c.get('/api/models').json()['choices']

        assert c.put('/api/settings', json=dict(llm=dict(backend='claude_cli'))).status_code == 200
        n = len(calls())
        assert finish(c)['result']['answer'] == 'from claude' and len(calls()) == n
        assert c.get('/api/models').json() == {'choices': [], 'defaults': {}}
        r = c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type='sample', prompt='요약', model='sol'))
        assert r.status_code == 400 and r.json()['error']['code'] == 'unknown_model'

        # backend null hands control back to .env.
        assert c.put('/api/settings', json=dict(llm=dict(backend=None))).json()['llm']['backend'] == 'hermes'
        assert finish(c)['result']['answer'] == 'routed answer' and len(calls()) == n + 2


def test_cross_site_settings_writes_are_blocked(tmp_path):
    with app(tmp_path) as c:
        for path, body in (('/api/settings', direct(api_key=KEY)), ('/api/settings/vault/init', {'path': str(tmp_path / 'x')}), ('/api/settings/test-llm', {})):
            r = c.put(path, json=body, headers={'Origin': 'https://evil.example'}) if path == '/api/settings' else c.post(path, json=body, headers={'Origin': 'https://evil.example'})
            assert r.status_code == 403 and r.json()['error']['code'] == 'forbidden_origin'
        r = c.put('/api/settings', json=direct(), headers={'Host': 'evil.example'})
        assert r.status_code == 400
    assert not stored(tmp_path).exists() and not (tmp_path / 'x').exists()
