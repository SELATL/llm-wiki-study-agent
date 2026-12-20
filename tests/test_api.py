import os
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Fixed seed vault in the repo, so courses added to the real vault cannot change test results.
SOURCE = Path(__file__).resolve().parent / 'fixtures' / 'vault'
COURSE = '01_Sample_Course'
BASE = f'/api/courses/{COURSE}'
LECTURE = 'lec-10000000-0000-4000-8000-000000000001'
SUB = 'sub-10000000-0000-4000-8000-000000000003'
SEED_FB = 'fb-10000000-0000-4000-8000-000000000004'

@pytest.fixture
def client(tmp_path):
    from konkuk_engine.app import create_app
    from konkuk_engine.core import Settings
    vault = tmp_path / 'vault'
    shutil.copytree(SOURCE, vault)
    with TestClient(create_app(Settings(vault=vault, runtime=tmp_path / 'runtime', font=os.environ.get('TEST_PDF_FONT', '/Library/Fonts/Arial Unicode.ttf')))) as c:
        yield c, vault


def complete(c, skill, **args):
    r = c.post('/api/jobs', json=dict(skill=skill, course=COURSE, record_type='sample', **args))
    assert r.status_code == 202, r.text
    for _ in range(200):
        j = c.get(r.headers['location']).json()
        if j['status'] not in ('queued', 'running'):
            assert j['status'] == 'succeeded', j
            return j['result']
        time.sleep(.025)
    pytest.fail('worker did not finish')


def test_seed_health_and_download(client):
    c, _ = client
    assert c.get('/health').json() == {'status': 'ok', 'runner_mode': 'fixture'}
    assert c.get('/api/courses').json()['courses'][0]['id'] == COURSE
    assert '기본키' in c.get(f'{BASE}/files/01_Lectures/sample/{LECTURE}.md').text


def test_fixture_cycle_and_idempotence(client):
    c, vault = client
    seed = complete(c, 'wiki_curator', feedback_id=SEED_FB)
    assert not seed['changed']
    exam = complete(c, 'examiner', attachment_paths=[f'01_Lectures/sample/{LECTURE}.md'])['artifacts'][0]
    fb = complete(c, 'grader', exam_id=exam['id'], submission_id=SUB)['artifacts'][0]
    assert 'total_awarded: 1' in c.get(fb['download_url']).text
    assert complete(c, 'wiki_curator', feedback_id=fb['id'])['changed']
    wiki = vault / COURSE / '05_Wiki/misconceptions.md'
    before = wiki.read_bytes()
    assert not complete(c, 'wiki_curator', feedback_id=fb['id'])['changed']
    assert wiki.read_bytes() == before
    row = c.get(f'{BASE}/wiki').json()['misconceptions'][0]
    assert (row['count'], row['distinct_submission_count']) == (2, 1)


def test_upload_and_tutor(client):
    c, _ = client
    result = c.post('/api/uploads', data={'course': COURSE, 'record_type': 'sample', 'kind': 'lecture'}, files={'file': ('lecture.MD', '# Notes\n기본키'.encode(), 'text/markdown')})
    assert result.status_code == 201, result.text
    path = result.json()['path']
    assert c.get(f'{BASE}/files/{path}').text == '# Notes\n기본키'
    assert '기본키' in complete(c, 'tutor', prompt='요약', attachment_paths=[path])['answer']


def test_pdf_korean(client):
    import pymupdf
    c, _ = client
    r = c.get(f'{BASE}/files/01_Lectures/sample/{LECTURE}.md?format=pdf')
    assert r.status_code == 200, r.text
    with pymupdf.open(stream=r.content, filetype='pdf') as d:
        assert '기본키' in ''.join(p.get_text() for p in d)


def test_tutor_does_not_read_sample_wiki_in_live(client):
    c, _ = client
    r = c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type='live', prompt='요약', attachment_paths=['05_Wiki/misconceptions.md']))
    assert r.status_code == 400


def test_unsafe_files_and_malformed_inputs(client):
    c, v = client
    base = v / COURSE / '01_Lectures/sample'
    seed = base / f'{LECTURE}.md'
    for n, link in enumerate((os.link, os.symlink), 1):
        dst = base / f'lec-20000000-0000-4000-8000-00000000000{n}.md'
        link(seed, dst)
        assert c.get(f'{BASE}/files/01_Lectures/sample/{dst.name}').status_code == 400
        dst.unlink()
    assert c.get(f'{BASE}/files/01_Lectures/sample/%252e%252e/x.md').status_code == 400
    assert c.post('/api/jobs', content=b'{"skill":"examiner","skill":"grader"}', headers={'content-type':'application/json'}).status_code == 400
    r = c.post('/api/uploads', data={'course': COURSE, 'record_type':'sample','kind':'lecture'}, files={'file': ('fake.pdf', b'invalid', 'application/pdf')})
    assert r.status_code == 415
