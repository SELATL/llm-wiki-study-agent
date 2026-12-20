import json
import time

import pytest

from test_api import COURSE, LECTURE, SUB, client, complete  # noqa: F401
from test_courses import snapshot_tree

GUIDE_URL = f'/api/courses/{COURSE}/exam-guide'
KOREAN = '# 출제 가이드\n\n- 경계조건을 반드시 묻는다.\n- 단위 누락 시 1점 감점.\r\n\t들여쓰기 유지\n'


def put(c, content, url=GUIDE_URL):
    return c.put(url, json={'content': content})


def test_get_missing_guide_is_empty(client):
    c, vault = client
    assert not (vault / COURSE / 'exam_guide.md').exists()
    r = c.get(GUIDE_URL)
    assert r.status_code == 200, r.text
    assert r.json() == {'content': ''}


def test_put_then_get_round_trip(client):
    c, vault = client
    r = put(c, KOREAN)
    assert r.status_code == 200, r.text
    assert r.json() == {'content': KOREAN}
    assert c.get(GUIDE_URL).json() == {'content': KOREAN}
    assert (vault / COURSE / 'exam_guide.md').read_bytes() == KOREAN.encode()
    assert not [p for p in (vault / COURSE).iterdir() if p.name.startswith('.engine')]


def test_put_is_idempotent_and_overwrites(client):
    c, vault = client
    assert put(c, 'first').status_code == 200
    assert put(c, KOREAN).status_code == 200
    assert put(c, KOREAN).status_code == 200
    assert c.get(GUIDE_URL).json() == {'content': KOREAN}
    assert put(c, '').status_code == 200
    assert (vault / COURSE / 'exam_guide.md').read_bytes() == b''
    assert c.get(GUIDE_URL).json() == {'content': ''}


def test_put_full_length_guide_fits_body_limit_even_ascii_escaped(client):
    c, _ = client
    content = '가' * 20000
    r = c.put(GUIDE_URL, content=json.dumps({'content': content}, ensure_ascii=True), headers={'content-type': 'application/json'})
    assert r.status_code == 200, r.text
    assert c.get(GUIDE_URL).json() == {'content': content}


@pytest.mark.parametrize('body', [
    {'content': 'x' * 20001},
    {'content': 'bad\x00byte'},
    {'content': 'bell\x07'},
    {'content': 'ok', 'extra': 1},
    {'content': None},
    {'content': 7},
    {},
    ['content'],
])
def test_put_rejects_invalid_body(client, body):
    c, vault = client
    before = snapshot_tree(vault)
    r = c.put(GUIDE_URL, json=body)
    assert r.status_code == 422, r.text
    assert r.json()['error']['code'] == 'validation_error'
    assert snapshot_tree(vault) == before


def test_put_rejects_non_json(client):
    c, _ = client
    r = c.put(GUIDE_URL, content='content', headers={'content-type': 'text/plain'})
    assert r.status_code == 400


@pytest.mark.parametrize('method', ['get', 'put'])
def test_unknown_or_invalid_course(client, method):
    c, _ = client
    call = getattr(c, method)
    kwargs = {'json': {'content': 'x'}} if method == 'put' else {}
    missing = call('/api/courses/Nope/exam-guide', **kwargs)
    assert missing.status_code == 404, missing.text
    assert missing.json()['error']['code'] == 'course_not_found'
    bad = call('/api/courses/.x/exam-guide', **kwargs)
    assert bad.status_code == 400, bad.text
    assert bad.json()['error']['code'] == 'invalid_path'


def test_archived_course_guide_is_readable(client):
    c, _ = client
    assert put(c, KOREAN).status_code == 200
    assert c.patch(f'/api/courses/{COURSE}', json={'archived': True}).status_code == 200
    r = c.get(GUIDE_URL)
    assert r.status_code == 200
    assert r.json() == {'content': KOREAN}


def test_hand_written_invalid_guide_is_reported(client):
    c, vault = client
    (vault / COURSE / 'exam_guide.md').write_bytes('가'.encode('cp949'))
    r = c.get(GUIDE_URL)
    assert r.status_code == 422
    assert r.json()['error']['code'] == 'exam_guide_invalid'
    (vault / COURSE / 'exam_guide.md').write_text('x' * 20001)
    assert c.get(GUIDE_URL).json()['error']['code'] == 'exam_guide_invalid'
    assert put(c, KOREAN).status_code == 200
    assert c.get(GUIDE_URL).json() == {'content': KOREAN}


def test_create_course_with_guide(client):
    c, vault = client
    r = c.post('/api/courses', json={'display_name': '동역학', 'course_id': 'Dyn', 'exam_guide': KOREAN})
    assert r.status_code == 201, r.text
    assert r.json() == {'id': 'Dyn', 'title': '동역학', 'archived': False}
    assert (vault / 'Dyn' / 'exam_guide.md').read_bytes() == KOREAN.encode()
    assert (vault / 'Dyn' / '05_Wiki' / 'unknowns.md').is_file()
    assert c.get('/api/courses/Dyn/exam-guide').json() == {'content': KOREAN}


@pytest.mark.parametrize('guide', ['', '  \n\t '])
def test_create_course_with_blank_guide_writes_no_file(client, guide):
    c, vault = client
    assert c.post('/api/courses', json={'display_name': '열역학', 'course_id': 'Thermo', 'exam_guide': guide}).status_code == 201
    assert not (vault / 'Thermo' / 'exam_guide.md').exists()
    assert c.get('/api/courses/Thermo/exam-guide').json() == {'content': ''}


@pytest.mark.parametrize('guide', ['x' * 20001, 'a\x1bb', None, 3])
def test_create_course_rejects_invalid_guide(client, guide):
    c, vault = client
    before = snapshot_tree(vault)
    r = c.post('/api/courses', json={'display_name': '유체역학', 'course_id': 'Fluid', 'exam_guide': guide})
    assert r.status_code == 422, r.text
    assert r.json()['error']['code'] == 'validation_error'
    assert snapshot_tree(vault) == before


@pytest.fixture
def seen(monkeypatch):
    from konkuk_engine import runner
    calls = []
    real = runner.execute

    def spy(s, stop, request, input_data, deadline):
        calls.append((request['skill'], input_data))
        return real(s, stop, request, input_data, deadline)

    monkeypatch.setattr(runner, 'execute', spy)
    return calls


def run_all(c):
    exam = complete(c, 'examiner', lecture_ids=[LECTURE])['artifacts'][0]
    complete(c, 'grader', exam_id=exam['id'], submission_id=SUB)
    complete(c, 'tutor', prompt='요약')


def test_guide_reaches_examiner_and_grader_only(client, seen):
    c, _ = client
    assert put(c, KOREAN).status_code == 200
    run_all(c)
    assert [(skill, data.get('course_guide')) for skill, data in seen] == [('examiner', KOREAN), ('grader', KOREAN), ('tutor', None)]
    assert 'course_guide' not in seen[2][1]


@pytest.mark.parametrize('guide', [None, '', ' \n\t'])
def test_missing_or_blank_guide_is_omitted(client, seen, guide):
    c, _ = client
    if guide is not None:
        assert put(c, guide).status_code == 200
    run_all(c)
    assert [skill for skill, _ in seen] == ['examiner', 'grader', 'tutor']
    assert all('course_guide' not in data for _, data in seen)


def test_invalid_guide_fails_examiner_job(client):
    c, vault = client
    (vault / COURSE / 'exam_guide.md').write_bytes(b'\xff\xfe')
    r = c.post('/api/jobs', json=dict(skill='examiner', course=COURSE, record_type='sample', lecture_ids=[LECTURE]))
    assert r.status_code == 202, r.text
    for _ in range(200):
        j = c.get(r.headers['location']).json()
        if j['status'] not in ('queued', 'running'):
            break
        time.sleep(.025)
    assert j['status'] == 'failed'
    assert j['error']['code'] == 'exam_guide_invalid'


def test_system_prompts_carry_guide_rule_before_schema_rules():
    from konkuk_engine import hermes_runner, inference_runner
    from konkuk_engine.inference_runner import GUIDE, STRICT, SYSTEM
    for skill in ('examiner', 'grader'):
        prompt = SYSTEM[skill]
        assert 'course_guide' in GUIDE and GUIDE in prompt
        assert prompt.index(GUIDE) < prompt.index(STRICT)
    assert 'course_guide' not in SYSTEM['tutor']
    assert hermes_runner.SYSTEM is inference_runner.SYSTEM
