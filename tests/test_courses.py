import os

import pytest
import yaml

from konkuk_engine.core import KINDS
from test_api import COURSE, client  # noqa: F401


def snapshot_tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in sorted(root.rglob('*'))}


def courses(c):
    r = c.get('/api/courses')
    assert r.status_code == 200, r.text
    return {row['id']: row for row in r.json()['courses']}


def test_existing_registry_lists_archived_false(client):
    c, _ = client
    assert courses(c)[COURSE] == {'id': COURSE, 'title': '샘플 — 데이터베이스 기초', 'archived': False}


def test_create_with_explicit_id(client):
    c, vault = client
    r = c.post('/api/courses', json={'display_name': '  운영체제  ', 'course_id': 'OS_2026-1'})
    assert r.status_code == 201, r.text
    assert r.json() == {'id': 'OS_2026-1', 'title': '운영체제', 'archived': False}
    root = vault / 'OS_2026-1'
    for folder in ('01_Lectures', '02_Exams', '03_Submissions', '04_Feedback', '05_Wiki'):
        assert (root / folder).is_dir()
    assert (root / 'COURSE.md').read_text().startswith('# 운영체제\n')
    wiki = c.get('/api/courses/OS_2026-1/wiki')
    assert wiki.status_code == 200, wiki.text
    assert wiki.json() == {'schema_version': 1, 'course': 'OS_2026-1', **{k: [] for k in KINDS}}
    assert courses(c)['OS_2026-1'] == {'id': 'OS_2026-1', 'title': '운영체제', 'archived': False}
    assert not [p for p in vault.iterdir() if p.name.startswith('.engine')]


def test_create_generates_id_from_name(client):
    c, vault = client
    korean = c.post('/api/courses', json={'display_name': '자료구조'})
    assert korean.status_code == 201, korean.text
    assert korean.json()['id'] == '02_Course'
    mixed = c.post('/api/courses', json={'display_name': 'Computer Networks (컴퓨터네트워크) 2'})
    assert mixed.json()['id'] == '03_Computer_Networks_2'
    long = c.post('/api/courses', json={'display_name': 'x' * 120}).json()['id']
    assert long == '04_' + 'x' * 45
    assert set(courses(c)) == {COURSE, '02_Course', '03_Computer_Networks_2', long}
    assert (vault / '02_Course' / '05_Wiki' / 'unknowns.md').is_file()
    assert c.get(f'/api/courses/{long}/wiki').status_code == 200


@pytest.mark.parametrize('course_id', [COURSE, '01_sample_course', '00_System', '00_SYSTEM'])
def test_create_duplicate_is_conflict(client, course_id):
    c, vault = client
    before = snapshot_tree(vault)
    r = c.post('/api/courses', json={'display_name': '중복', 'course_id': course_id})
    assert r.status_code == 409, r.text
    assert r.json()['error']['code'] == 'course_exists'
    assert snapshot_tree(vault) == before


def test_create_conflicts_with_unregistered_folder(client):
    c, vault = client
    (vault / 'Stray').mkdir()
    (vault / 'Stray' / 'note.md').write_text('keep')
    r = c.post('/api/courses', json={'display_name': 'x', 'course_id': 'stray'})
    assert r.status_code == 409
    assert (vault / 'Stray' / 'note.md').read_text() == 'keep'
    assert 'stray' not in {k.lower() for k in courses(c)}


@pytest.mark.parametrize('course_id', ['../evil', 'a/b', '.x', '한글', '', 'x' * 49, '-x', 'a b', None, 7])
def test_create_rejects_unsafe_id(client, tmp_path, course_id):
    c, vault = client
    before, outside = snapshot_tree(vault), sorted(p.name for p in tmp_path.iterdir())
    r = c.post('/api/courses', json={'display_name': '위험', 'course_id': course_id})
    assert r.status_code == 400, r.text
    assert r.json()['error']['code'] == 'invalid_path'
    assert snapshot_tree(vault) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == outside


@pytest.mark.parametrize('body', [{}, {'display_name': '과목', 'extra': 1}, {'display_name': ''}, {'display_name': '   '}, {'display_name': 'x' * 121}, {'display_name': 3}, {'display_name': '줄\n바꿈'}, ['display_name']])
def test_create_rejects_invalid_body(client, body):
    c, vault = client
    before = snapshot_tree(vault)
    r = c.post('/api/courses', json=body)
    assert r.status_code == 422, r.text
    assert r.json()['error']['code'] == 'validation_error'
    assert snapshot_tree(vault) == before


def test_create_rejects_non_json(client):
    c, _ = client
    assert c.post('/api/courses', content=b'display_name=x', headers={'content-type': 'application/x-www-form-urlencoded'}).status_code == 400
    assert c.post('/api/courses', content=b'{"display_name":"a","display_name":"b"}', headers={'content-type': 'application/json'}).status_code == 400


def test_archive_and_restore_keep_files(client):
    c, vault = client
    before = snapshot_tree(vault / COURSE)
    registry = vault / '00_System' / 'courses.yml'
    for _ in range(2):
        r = c.patch(f'/api/courses/{COURSE}', json={'archived': True})
        assert r.status_code == 200, r.text
        assert r.json() == {'id': COURSE, 'title': '샘플 — 데이터베이스 기초', 'archived': True}
    assert courses(c)[COURSE]['archived'] is True
    assert snapshot_tree(vault / COURSE) == before
    assert c.get(f'/api/courses/{COURSE}/wiki').status_code == 200
    r = c.patch(f'/api/courses/{COURSE}', json={'archived': False})
    assert r.status_code == 200 and r.json()['archived'] is False
    assert courses(c)[COURSE]['archived'] is False
    assert snapshot_tree(vault / COURSE) == before
    assert yaml.safe_load(registry.read_text()) == {'schema_version': 1, 'courses': [{'id': COURSE, 'title': '샘플 — 데이터베이스 기초'}]}


def test_archive_unknown_or_invalid_course(client):
    c, _ = client
    r = c.patch('/api/courses/99_Missing', json={'archived': True})
    assert r.status_code == 404 and r.json()['error']['code'] == 'course_not_found'
    assert c.patch('/api/courses/.hidden', json={'archived': True}).status_code == 400


@pytest.mark.parametrize('body', [{}, {'archived': 'yes'}, {'archived': 1}, {'archived': True, 'title': 'x'}, [True]])
def test_archive_rejects_invalid_body(client, body):
    c, _ = client
    r = c.patch(f'/api/courses/{COURSE}', json=body)
    assert r.status_code == 422 and r.json()['error']['code'] == 'validation_error'
    assert courses(c)[COURSE]['archived'] is False


def test_created_course_can_be_archived(client):
    c, _ = client
    created = c.post('/api/courses', json={'display_name': '알고리즘', 'course_id': 'Algo'}).json()
    assert c.patch(f"/api/courses/{created['id']}", json={'archived': True}).json()['archived'] is True
    assert courses(c) == {COURSE: courses(c)[COURSE], 'Algo': {'id': 'Algo', 'title': '알고리즘', 'archived': True}}


@pytest.mark.parametrize('archived', ['"yes"', '1', 'null'])
def test_registry_rejects_non_bool_archived(client, archived):
    c, vault = client
    registry = vault / '00_System' / 'courses.yml'
    registry.write_text(registry.read_text() + f'    archived: {archived}\n')
    assert c.get('/api/courses').status_code == 503


def test_registry_accepts_bool_archived(client):
    c, vault = client
    registry = vault / '00_System' / 'courses.yml'
    registry.write_text(registry.read_text() + '    archived: true\n')
    assert courses(c)[COURSE]['archived'] is True
    assert os.path.isdir(vault / COURSE)


def test_failed_registration_removes_new_skeleton(client, monkeypatch):
    from konkuk_engine.core import Error, Vault
    c, vault = client
    before = snapshot_tree(vault)

    def conflict(*_, **__):
        raise Error('wiki_recovery_conflict', 503)

    monkeypatch.setattr(Vault, 'write', conflict)
    r = c.post('/api/courses', json={'display_name': '실패', 'course_id': 'Fails'})
    assert r.status_code == 503
    assert snapshot_tree(vault) == before


def test_create_conflicts_with_registered_id_in_any_case(client):
    c, vault = client
    registry = vault / '00_System' / 'courses.yml'
    registry.write_text(registry.read_text() + "  - id: Ghost\n    title: '폴더 없는 과목'\n")
    r = c.post('/api/courses', json={'display_name': 'x', 'course_id': 'GHOST'})
    assert r.status_code == 409
    assert not (vault / 'GHOST').exists()
