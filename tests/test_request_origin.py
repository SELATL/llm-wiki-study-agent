from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from konkuk_engine.app import create_app
from test_api import BASE, COURSE
from test_boundaries import setup

EVIL = 'https://evil.example'
WRITES = [
    ('POST', '/api/courses', {'json': {'display_name': 'Injected'}}),
    ('PATCH', BASE, {'json': {'archived': True}}),
    ('PUT', f'{BASE}/exam-guide', {'json': {'content': 'injected'}}),
    ('DELETE', BASE, {}),
    # A cross-site HTML form posts multipart without a preflight.
    ('POST', '/api/uploads', {'data': {'course': COURSE, 'record_type': 'sample', 'kind': 'submission'}, 'files': {'file': ('a.md', b'# x\n', 'text/markdown')}}),
]


@pytest.fixture
def c(tmp_path):
    with TestClient(create_app(replace(setup(tmp_path), origins=['http://localhost:5173']))) as client:
        yield client


def vault_state(c):
    return c.get('/api/courses').json(), c.get(f'{BASE}/exam-guide').json(), c.get(f'{BASE}/sources').json()


@pytest.mark.parametrize('host', ['evil.example', 'evil.example:8000', '127.0.0.1.evil.example:8000'])
def test_rebound_host_is_rejected(c, host):
    before = vault_state(c)
    r = c.get('/health', headers={'Host': host})
    assert (r.status_code, r.json()['error']['code']) == (400, 'invalid_request')
    assert c.get('/api/courses', headers={'Host': host}).status_code == 400
    assert c.post('/api/courses', json={'display_name': 'Rebound'}, headers={'Host': host}).status_code == 400
    assert vault_state(c) == before


@pytest.mark.parametrize('method,path,body', WRITES, ids=[f'{m} {p}' for m, p, _ in WRITES])
@pytest.mark.parametrize('origin', [EVIL, 'null', 'http://127.0.0.1:5173'])
def test_cross_site_write_is_forbidden(c, method, path, body, origin):
    before = vault_state(c)
    r = c.request(method, path, headers={'Host': '127.0.0.1:8000', 'Origin': origin}, **body)
    assert (r.status_code, r.json()['error']['code']) == (403, 'forbidden_origin')
    assert vault_state(c) == before


@pytest.mark.parametrize('host', ['100.64.0.42:5173', '100.64.0.7:5173', 'mac.tail1234.ts.net:5173', '127.0.0.1:5173', 'localhost:5173', '[::1]:8000'])
def test_same_origin_write_through_proxy_succeeds(c, host):
    r = c.post('/api/courses', json={'display_name': f'Via {host}'}, headers={'Host': host, 'Origin': f'http://{host}'})
    assert r.status_code == 201, r.text
    assert r.json()['id'] in {x['id'] for x in c.get('/api/courses').json()['courses']}


def test_listed_cors_origin_and_origin_less_writes_succeed(c):
    listed = c.patch(BASE, json={'archived': True}, headers={'Origin': 'http://localhost:5173'})
    assert listed.status_code == 200, listed.text
    plain = c.patch(BASE, json={'archived': False})
    assert plain.status_code == 200, plain.text
    assert plain.json()['archived'] is False


def test_reads_and_health_ignore_origin(c):
    for headers in ({'Host': '127.0.0.1:8000'}, {'Host': '127.0.0.1:8000', 'Origin': EVIL}):
        assert c.get('/health', headers=headers).json() == {'status': 'ok', 'runner_mode': 'fixture'}
    r = c.get('/api/courses', headers={'Origin': EVIL})
    assert r.status_code == 200
    assert 'access-control-allow-origin' not in r.headers
