import shutil
import threading
import time

import pytest
from fastapi.testclient import TestClient

from konkuk_engine import user_config
from konkuk_engine.app import create_app
from konkuk_engine.core import Settings
from test_api import COURSE, SOURCE
from test_model_routing import finish
from test_user_config import FONT, app

STARTER = ['00_System/courses.yml', '00_System/weakness_log.md']


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    path = tmp_path / 'workspace_vault'
    monkeypatch.setattr(user_config, 'WORKSPACE', path)
    return path


def validate(c, path):
    r = c.post('/api/settings/vault/validate', json={'path': str(path)})
    assert r.status_code == 200, r.text
    return r.json()


def test_validate_reports_without_creating(tmp_path):
    (tmp_path / 'file.md').write_text('x')
    (tmp_path / 'link').symlink_to(SOURCE)
    obsidian = tmp_path / 'obsidian'
    (obsidian / '.obsidian').mkdir(parents=True)
    locked = tmp_path / 'locked'
    locked.mkdir(mode=0o500)
    with app(tmp_path) as c:
        assert validate(c, tmp_path / 'missing') == dict(path=str(tmp_path / 'missing'), exists=False, is_dir=False, writable=False, obsidian=False, initialized=False, error=None)
        assert not (tmp_path / 'missing').exists()
        assert validate(c, tmp_path / 'file.md') | {'path': None} == dict(path=None, exists=True, is_dir=False, writable=False, obsidian=False, initialized=False, error=None)
        assert validate(c, 'relative/vault')['error'] == 'not_absolute'
        assert validate(c, '/a/../b')['error'] == 'not_absolute'
        assert validate(c, tmp_path / 'runtime' / 'vault')['error'] == 'inside_runtime'
        assert validate(c, tmp_path)['error'] == 'inside_runtime'
        assert validate(c, tmp_path / 'link')['error'] == 'symlink'
        assert validate(c, tmp_path / 'link' / 'sub')['error'] == 'symlink'
        assert validate(c, obsidian) | {'path': None} == dict(path=None, exists=True, is_dir=True, writable=True, obsidian=True, initialized=False, error=None)
        assert validate(c, locked)['writable'] is False
        assert validate(c, tmp_path / 'vault')['initialized'] is True
        r = c.post('/api/settings/vault/validate', json={'path': 3})
        assert r.json()['error'] == 'invalid_path'
    locked.chmod(0o700)


def test_init_creates_only_missing_files_and_never_overwrites(tmp_path):
    target = tmp_path / 'notes'
    (target / '00_System').mkdir(parents=True)
    custom = b'schema_version: 1\ncourses:\n  - id: Mine\n    title: mine  # hand edited\n'
    (target / '00_System' / 'courses.yml').write_bytes(custom)
    (target / 'diary.md').write_bytes(b'private')
    with app(tmp_path) as c:
        r = c.post('/api/settings/vault/init', json={'path': str(target)})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body['created'] == ['00_System/weakness_log.md'] and body['existing'] == ['00_System', '00_System/courses.yml']
        assert (target / '00_System' / 'courses.yml').read_bytes() == custom and (target / 'diary.md').read_bytes() == b'private'
        assert body['validate']['initialized'] is True
        log = (target / '00_System' / 'weakness_log.md').read_bytes()
        again = c.post('/api/settings/vault/init', json={'path': str(target)}).json()
        assert again['created'] == [] and again['existing'] == ['00_System', *STARTER]
        assert (target / '00_System' / 'weakness_log.md').read_bytes() == log
        assert sorted(p.name for p in target.iterdir()) == ['00_System', 'diary.md']


def test_init_rejects_unsafe_targets(tmp_path):
    (tmp_path / 'link').symlink_to(tmp_path / 'vault')
    with app(tmp_path) as c:
        for body in ({'path': str(tmp_path / 'no' / 'parent')}, {'path': str(tmp_path / 'link')}, {'path': 'relative'}, {'path': str(tmp_path / 'runtime')}):
            r = c.post('/api/settings/vault/init', json=body)
            assert r.status_code == 422 and r.json()['error']['code'] == 'vault_invalid'
        assert c.post('/api/settings/vault/init', json={'use_workspace_default': 1}).status_code == 422
    assert not (tmp_path / 'no').exists()


def test_put_rejects_invalid_or_uninitialized_vault(tmp_path):
    (tmp_path / 'empty').mkdir()
    with app(tmp_path) as c:
        assert c.put('/api/settings', json={'vault_path': str(tmp_path / 'empty')}).json()['error']['code'] == 'vault_not_initialized'
        for path in (tmp_path / 'missing', 'relative'):
            r = c.put('/api/settings', json={'vault_path': str(path)})
            assert r.status_code == 422 and r.json()['error']['code'] == 'vault_invalid'
    assert not (tmp_path / 'runtime' / 'user_config.json').exists()


def test_fresh_clone_onboarding(tmp_path, workspace):
    settings = Settings(vault=tmp_path / 'not-there', runtime=tmp_path / 'runtime', font=FONT)
    with TestClient(create_app(settings)) as c:
        assert c.get('/health').status_code == 503 and c.get('/api/courses').status_code == 503
        body = c.get('/api/settings').json()
        assert body['needs_setup'] is True and body['vault'] == dict(path=str(tmp_path / 'not-there'), ready=False, workspace_default=str(workspace))
        init = c.post('/api/settings/vault/init', json={'use_workspace_default': True}).json()
        assert init['path'] == str(workspace) and init['created'] == ['.', '00_System', *STARTER]
        assert c.get('/health').status_code == 503  # init alone does not switch
        r = c.put('/api/settings', json={'vault_path': str(workspace)})
        assert r.status_code == 200, r.text
        assert r.json()['vault'] | {'workspace_default': None} == dict(path=str(workspace), ready=True, workspace_default=None)
        assert r.json()['sources']['vault'] == 'user_config'
        assert c.get('/health').status_code == 200 and c.get('/api/courses').json() == {'courses': []}
        course = c.post('/api/courses', json={'display_name': 'First', 'course_id': 'First'})
        assert course.status_code == 201
        assert c.get('/api/courses/First/wiki').status_code == 200
    # A restart adopts the stored vault although VAULT_PATH still points nowhere.
    with TestClient(create_app(Settings(vault=tmp_path / 'not-there', runtime=tmp_path / 'runtime', font=FONT))) as c:
        assert c.get('/health').status_code == 200 and [x['id'] for x in c.get('/api/courses').json()['courses']] == ['First']


def test_unusable_stored_vault_falls_back_to_env(tmp_path):
    user_config.save(tmp_path / 'runtime', user_config.UserConfig(vault_path=str(tmp_path / 'gone')))
    with app(tmp_path) as c:
        body = c.get('/api/settings').json()
        assert body['vault']['path'] == str(tmp_path / 'vault') and body['sources']['vault'] == 'env'
        assert c.get('/health').status_code == 200


def test_switching_vault_waits_for_running_jobs(tmp_path):
    other = tmp_path / 'other'
    shutil.copytree(SOURCE, other)
    (other / '00_System' / 'courses.yml').write_text("schema_version: 1\ncourses:\n  - id: 01_Sample_Course\n    title: 'Other copy'\n")
    with app(tmp_path) as c:
        worker = c.app.state.worker
        release, started = threading.Event(), threading.Event()
        original = worker.execute

        def held(*args):
            started.set()
            release.wait(10)
            return original(*args)
        worker.execute = held
        r = c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type='sample', prompt='요약'))
        assert r.status_code == 202 and started.wait(5)
        busy = c.put('/api/settings', json={'vault_path': str(other)})
        assert busy.status_code == 409 and busy.json()['error']['code'] == 'settings_busy'
        assert c.get('/api/courses').json()['courses'][0]['title'] != 'Other copy'
        release.set()
        for _ in range(200):
            if c.get(r.headers['location']).json()['status'] == 'succeeded':
                break
            time.sleep(.025)
        assert c.put('/api/settings', json={'vault_path': str(other)}).status_code == 200
        assert c.get('/api/courses').json()['courses'][0]['title'] == 'Other copy'
        assert finish(c)['status'] == 'succeeded'
        # null returns to VAULT_PATH.
        assert c.put('/api/settings', json={'vault_path': None}).json()['vault']['path'] == str(tmp_path / 'vault')
        assert c.get('/api/courses').json()['courses'][0]['title'] != 'Other copy'
