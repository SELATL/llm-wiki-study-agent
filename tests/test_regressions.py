import io
import json
import sys
from dataclasses import replace

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

from konkuk_engine.app import create_app
from test_api import BASE, COURSE, LECTURE, SEED_FB, SUB, complete
from test_boundaries import post, setup, upload, wait


def test_dangling_feedback_reference_is_wiki_conflict_not_404(tmp_path):
    s = setup(tmp_path)
    (s.vault / COURSE / f'04_Feedback/sample/{SEED_FB}.md').unlink()
    with TestClient(create_app(s)) as c:
        r = c.get(f'{BASE}/wiki')
        assert r.status_code == 409
        assert r.json()['error']['code'] == 'wiki_schema_conflict'


def test_resolved_issue_reopens_on_new_observation(tmp_path):
    s = setup(tmp_path)
    path = s.vault / COURSE / '05_Wiki/misconceptions.md'
    text = path.read_text(encoding='utf-8')
    assert text.count('\n    status: open\n') == 1
    path.write_text(text.replace('\n    status: open\n', '\n    status: resolved\n'), encoding='utf-8')
    with TestClient(create_app(s)) as c:
        assert c.get(f'{BASE}/wiki').json()['misconceptions'][0]['status'] == 'resolved'
        exam = complete(c, 'examiner', attachment_paths=[f'01_Lectures/sample/{LECTURE}.md'])['artifacts'][0]
        fb = complete(c, 'grader', exam_id=exam['id'], submission_id=SUB)['artifacts'][0]
        assert complete(c, 'wiki_curator', feedback_id=fb['id'])['changed']
        assert c.get(f'{BASE}/wiki').json()['misconceptions'][0]['status'] == 'open'


def test_kind_drift_demotes_to_manual_review(tmp_path):
    s = setup(tmp_path)
    with TestClient(create_app(s)) as c:
        exam = complete(c, 'examiner', attachment_paths=[f'01_Lectures/sample/{LECTURE}.md'])['artifacts'][0]
    # Seed says pk-allows-null is a misconception; this live runner reports it as unknowns.
    out = {'protocol_version': 1, 'skill': 'grader', 'output': {'items': [{'question_id': 'q01', 'answer_refs': [], 'awards': [{'criterion_id': 'c01', 'awarded': 0}, {'criterion_id': 'c02', 'awarded': 0}], 'comment': 'drift', 'issues': [{'kind': 'unknowns', 'issue_id': 'pk-allows-null', 'title': '기본키는 NULL을 허용한다'}]}], 'review_reasons': []}}
    cmd = (sys.executable, '-c', 'import sys; sys.stdout.write(' + repr(json.dumps(out, ensure_ascii=False)) + ')')
    with TestClient(create_app(replace(s, runner_mode='live', command=cmd))) as c:
        r = post(c, 'grader', exam_id=exam['id'], submission_id=SUB)
        assert r.status_code == 202
        j = wait(c, r.headers['location'])
        assert j['status'] == 'succeeded', j
        assert j['result']['grading_status'] == 'manual_review_required'
        assert 'manual_review_required' in c.get(j['result']['artifacts'][0]['download_url']).text


def test_cors_exposes_location_for_cross_origin_polling(tmp_path):
    s = replace(setup(tmp_path), origins=['http://localhost:5173'])
    with TestClient(create_app(s)) as c:
        r = c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type='sample', prompt='hi'), headers={'Origin': 'http://localhost:5173'})
        assert r.status_code == 202
        assert r.headers['access-control-expose-headers'] == 'Location'


def test_upload_mime_aliases_and_cp949_fallback(tmp_path):
    s = setup(tmp_path)
    buf = io.BytesIO()
    Image.new('RGB', (8, 8)).save(buf, format='JPEG')
    with TestClient(create_app(s)) as c:
        assert upload(c, 'photo.jpg', buf.getvalue(), 'image/jpg').status_code == 201
        assert upload(c, 'note.md', '# 기본키\n행을 고유하게 식별한다.\n'.encode(), 'text/plain').status_code == 201
        r = upload(c, 'legacy.txt', '기본키는 행을 고유하게 식별한다.'.encode('cp949'), 'text/plain')
        assert r.status_code == 201, r.text
        stored = (s.vault / COURSE / r.json()['path']).read_bytes()
        assert '기본키는 행을 고유하게 식별한다.' in stored.decode('utf-8')


def test_pdf_page_limit_has_dedicated_code(tmp_path):
    s = setup(tmp_path)
    doc = pymupdf.open()
    for _ in range(101):
        doc.new_page()
    data = doc.tobytes()
    doc.close()
    with TestClient(create_app(s)) as c:
        r = upload(c, 'long.pdf', data, 'application/pdf')
        assert r.status_code == 422
        assert r.json()['error']['code'] == 'pdf_page_limit'
