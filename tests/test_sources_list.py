import io
import logging
import os
import sqlite3
from datetime import UTC, datetime

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

from test_api import COURSE, LECTURE, SOURCE, SUB, client  # noqa: F401

URL = f'/api/courses/{COURSE}/sources'
FILES = f'/api/courses/{COURSE}/files'


def stamp(path, iso):
    t = datetime.strptime(iso, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=UTC).timestamp()
    os.utime(path, (t, t))


def sources(c, course=COURSE):
    r = c.get(f'/api/courses/{course}/sources')
    assert r.status_code == 200, r.text
    return r.json()['sources']


def upload(c, kind, name, data, mime):
    r = c.post('/api/uploads', data={'course': COURSE, 'record_type': 'live', 'kind': kind}, files={'file': (name, data, mime)})
    assert r.status_code == 201, r.text
    return r.json()


def test_seeded_files_list_oldest_first_with_fields(client):
    c, vault = client
    root = vault / COURSE
    stamp(root / f'01_Lectures/sample/{LECTURE}.md', '2026-01-02T03:04:05Z')
    stamp(root / f'03_Submissions/sample/{SUB}.txt', '2026-01-01T00:00:00Z')
    assert sources(c) == [
        {'id': SUB, 'kind': 'submission', 'record_type': 'sample', 'path': f'03_Submissions/sample/{SUB}.txt', 'media_type': 'text/plain',
         'size_bytes': (root / f'03_Submissions/sample/{SUB}.txt').stat().st_size, 'modified_at': '2026-01-01T00:00:00Z',
         'original_name': None, 'download_url': None},
        {'id': LECTURE, 'kind': 'lecture', 'record_type': 'sample', 'path': f'01_Lectures/sample/{LECTURE}.md', 'media_type': 'text/markdown',
         'size_bytes': (root / f'01_Lectures/sample/{LECTURE}.md').stat().st_size, 'modified_at': '2026-01-02T03:04:05Z',
         'original_name': None, 'download_url': f'{FILES}/01_Lectures/sample/{LECTURE}.md'},
    ]


def test_uploads_list_with_original_names_and_download_urls(client):
    c, _ = client
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), 'lecture')
        pdf_bytes = pdf.tobytes()
    buf = io.BytesIO()
    Image.new('RGB', (8, 8), 'white').save(buf, format='PNG')
    lecture = upload(c, 'lecture', '수치해석 1주차.pdf', pdf_bytes, 'application/pdf')
    answer = upload(c, 'submission', '답안 사진.png', buf.getvalue(), 'image/png')

    by_id = {s['id']: s for s in sources(c)}
    assert {k: by_id[lecture['id']][k] for k in ('kind', 'record_type', 'path', 'media_type', 'size_bytes', 'original_name', 'download_url')} == {
        'kind': 'lecture', 'record_type': 'live', 'path': lecture['path'], 'media_type': 'application/pdf', 'size_bytes': len(pdf_bytes),
        'original_name': '수치해석 1주차.pdf', 'download_url': f"{FILES}/{lecture['path']}"}
    assert {k: by_id[answer['id']][k] for k in ('kind', 'record_type', 'media_type', 'original_name', 'download_url')} == {
        'kind': 'submission', 'record_type': 'live', 'media_type': 'image/png', 'original_name': '답안 사진.png', 'download_url': None}
    assert c.get(by_id[lecture['id']]['download_url']).content == pdf_bytes


def test_junk_names_and_links_are_skipped_not_fatal(client, caplog):
    c, vault = client
    folder = vault / COURSE / '01_Lectures/sample'
    seed = folder / f'{LECTURE}.md'
    linked = 'lec-20000000-0000-4000-8000-000000000001.md'
    hard = 'lec-20000000-0000-4000-8000-000000000002.md'
    os.symlink(seed, folder / linked)
    (folder / 'notes.md').write_text('ignored')
    (folder / 'lec-20000000-0000-4000-8000-000000000003.docx').write_text('ignored')
    (folder / 'outside.bin').write_text('# linked')
    os.link(folder / 'outside.bin', folder / hard)
    with caplog.at_level(logging.WARNING, logger='konkuk_engine.pipeline'):
        assert {s['path'] for s in sources(c)} == {f'01_Lectures/sample/{LECTURE}.md', f'03_Submissions/sample/{SUB}.txt'}
    assert linked in caplog.text and hard in caplog.text


def test_unknown_course_404_and_archived_course_lists(client):
    c, _ = client
    r = c.get('/api/courses/No_Such_Course/sources')
    assert (r.status_code, r.json()['error']['code']) == (404, 'course_not_found')
    assert c.get('/api/courses/bad.id/sources').status_code == 400
    assert c.post('/api/courses', json={'display_name': '운영체제', 'course_id': 'OS_2026-1'}).status_code == 201
    assert c.patch('/api/courses/OS_2026-1', json={'archived': True}).status_code == 200
    assert sources(c, 'OS_2026-1') == []


def test_runtime_db_from_before_upload_names_still_works(tmp_path):
    import shutil

    from konkuk_engine.app import create_app
    from konkuk_engine.core import Settings
    vault, runtime = tmp_path / 'vault', tmp_path / 'runtime'
    shutil.copytree(SOURCE, vault)
    runtime.mkdir(mode=0o700)
    with sqlite3.connect(runtime / 'jobs.sqlite3') as db:
        db.executescript('''CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT, created REAL, finished REAL, request TEXT, data TEXT);
        CREATE TABLE intents (id TEXT PRIMARY KEY, result TEXT, files TEXT);''')
    db.close()
    with TestClient(create_app(Settings(vault=vault, runtime=runtime))) as c:
        done = upload(c, 'lecture', 'notes.md', '# 노트'.encode(), 'text/markdown')
        assert [s['original_name'] for s in sources(c) if s['id'] == done['id']] == ['notes.md']
