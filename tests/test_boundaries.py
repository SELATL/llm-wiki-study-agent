import io
import json
import os
import shutil
import sys
import time
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from study_engine.app import create_app
from study_engine import pipeline
from study_engine.core import Error, KINDS, Settings, Vault, identifier, now
from study_engine.pipeline import LOG, digest
from test_api import BASE, COURSE, LECTURE, SEED_FB, SOURCE, SUB, complete


def setup(tmp_path, **kw):
    vault = tmp_path / 'vault'
    shutil.copytree(SOURCE, vault)
    return Settings(vault=vault, runtime=tmp_path / 'runtime', **kw)


def wait(c, url, terminal=True):
    limit = time.monotonic() + 5
    while time.monotonic() < limit:
        j = c.get(url).json()
        if (j['status'] not in ('queued', 'running')) if terminal else (j['status'] == 'running'):
            return j
        time.sleep(.02)
    raise AssertionError('job wait expired')


def post(c, skill, **fields):
    return c.post('/api/jobs', json=dict(course=COURSE, record_type='sample', skill=skill, **fields))


def upload(c, name, data, mime, kind='submission'):
    return c.post('/api/uploads', data=dict(course=COURSE, record_type='sample', kind=kind), files={'file': (name, data, mime)})


def test_queue_full_and_timeouts(tmp_path):
    command = (sys.executable, '-c', 'import time; time.sleep(10)')
    app = create_app(setup(tmp_path, runner_mode='live', command=command, timeout=1, queue_timeout=.25, queue_size=1))
    with TestClient(app) as c:
        first = post(c, 'tutor', prompt='first')
        wait(c, first.headers['location'], terminal=False)
        second = post(c, 'tutor', prompt='second')
        third = post(c, 'tutor', prompt='third')
        assert third.status_code == 429
        assert wait(c, first.headers['location'])['error']['code'] == 'execution_timeout'
        assert wait(c, second.headers['location'])['error']['code'] == 'queue_timeout'
    assert not list(app.state.worker.s.runtime.glob('process-*'))


def test_reject_duplicate_runner_output_without_artifact(tmp_path):
    command = (sys.executable, '-c', 'print(\'{"protocol_version":1,"skill":"examiner","output":{"questions":[],"questions":[]}}\')')
    s = setup(tmp_path, runner_mode='live', command=command)
    dst = s.vault / COURSE / '02_Exams/sample'
    before = sorted(dst.iterdir())
    with TestClient(create_app(s)) as c:
        r = post(c, 'examiner', lecture_ids=[LECTURE])
        assert wait(c, r.headers['location'])['error']['code'] == 'runner_output_invalid'
    assert sorted(dst.iterdir()) == before



def exam_reply(points=3, issues=(), quote='nowhere in the lecture'):
    q = dict(id='q01', prompt='Explain.', criteria=[dict(id='c01', answer='A', points=points)],
             source_refs=[dict(lecture_id=LECTURE, locator='line:1', quote=quote)], target_issue_ids=list(issues))
    return json.dumps(dict(protocol_version=1, skill='examiner', output=dict(questions=[q])))


@pytest.mark.parametrize('reply, problems', [
    (exam_reply(points=12), [dict(at='questions.0.criteria.0.points', why='less_than_equal')]),
    (exam_reply(issues=['made-up']), [dict(at='questions.0.target_issue_ids', why='not_in_priority_issues'),
                                     dict(at='questions.0.source_refs.0', why='quote_not_in_lecture')]),
])
def test_rejected_exam_names_the_broken_field_and_keeps_the_output(tmp_path, reply, problems):
    s = setup(tmp_path, runner_mode='live', command=(sys.executable, '-c', f'print({reply!r})'))
    dst = s.vault / COURSE / '02_Exams/sample'
    before = sorted(dst.iterdir())
    with TestClient(create_app(s)) as c:
        r = post(c, 'examiner', lecture_ids=[LECTURE])
        job = wait(c, r.headers['location'])
    assert job['error']['code'] == 'runner_output_invalid'
    assert job['error']['details'] == dict(problems=problems)
    kept = json.loads((s.runtime / 'rejected' / f"{job['job_id']}.json").read_text())
    sent = json.loads(reply)['output']['questions'][0]
    assert sent.items() <= kept['output']['questions'][0].items()
    assert sorted(dst.iterdir()) == before

def test_pdf_and_image_upload_and_manual_review(tmp_path):
    s = setup(tmp_path, tesseract='/nonexistent/tesseract')
    with TestClient(create_app(s)) as c:
        with pymupdf.open() as pdf:
            p = pdf.new_page()
            p.insert_text((50, 50), 'Text lecture evidence')
            original = pdf.tobytes()
        uploaded = upload(c, 'lec.pdf', original, 'application/pdf', 'lecture')
        assert uploaded.status_code == 201, uploaded.text
        assert c.get(f'{BASE}/files/{uploaded.json()["path"]}?format=pdf').content == original
        assert complete(c, 'examiner', lecture_ids=[uploaded.json()['id']])['changed']
        exam = complete(c, 'examiner', lecture_ids=[LECTURE])['artifacts'][0]['id']
        for ext in ('png', 'jpeg'):
            buf = io.BytesIO()
            Image.new('RGB', (64, 64), 'white').save(buf, format=ext.upper())
            response = upload(c, 'answer.' + ext, buf.getvalue(), 'image/' + ext)
            assert response.status_code == 201, response.text
            if ext == 'jpeg':
                assert response.json()['path'].endswith('.jpg')
            result = complete(c, 'grader', exam_id=exam, submission_id=response.json()['id'])
            assert result['grading_status'] == 'manual_review_required'
            assert wait(c, post(c, 'wiki_curator', feedback_id=result['artifacts'][0]['id']).headers['location'])['error']['code'] == 'feedback_not_final'


def test_upload_limit(tmp_path):
    with TestClient(create_app(setup(tmp_path, upload_limit=16))) as c:
        assert upload(c, 'small.txt', b'x' * 17, 'text/plain').status_code == 413
        assert upload(c, 'large.txt', b'x' * 70000, 'text/plain').status_code == 413


def test_restart_recovers_intent_and_interrupts_uncommitted_job(tmp_path):
    s = setup(tmp_path)
    app = create_app(s)
    success, interrupted = identifier('job'), identifier('job')
    path = f'{COURSE}/05_Wiki/unknowns.md'
    target = s.vault / path
    old = target.read_bytes()
    changed = old + b'\nOperator-approved recovery test.\n'
    result = dict(artifacts=[], changed=True, grading_status=None)
    with TestClient(app):
        with app.state.worker.db() as db:
            for jid in (success, interrupted):
                data = dict(job_id=jid, skill='wiki_curator', course=COURSE, record_type='sample', status='running', created_at=now(), started_at=now(), finished_at=None, result=None, error=None)
                db.execute('INSERT INTO jobs VALUES (?,?,?,NULL,?,?)', (jid, 'running', time.time(), '{}', json.dumps(data)))
            db.execute('INSERT INTO intents VALUES (?,?,?)', (success, json.dumps(result), json.dumps([[path, digest(old), digest(changed), changed.decode()]])))
    with TestClient(create_app(s)) as c:
        assert c.get('/api/jobs/' + success).json()['status'] == 'succeeded'
        assert c.get('/api/jobs/' + interrupted).json()['error']['code'] == 'worker_interrupted'
        assert target.read_bytes() == changed


@pytest.mark.parametrize(('skill', 'prefix', 'folder'), [
    ('examiner', 'exam', '02_Exams'), ('grader', 'fb', '04_Feedback'),
])
@pytest.mark.parametrize('state', ['published', 'changed', 'extra_link', 'wrong_alias'])
def test_restart_after_exclusive_publish(tmp_path, skill, prefix, folder, state):
    s = setup(tmp_path)
    app = create_app(s)
    jid = identifier('job')
    rel = f'{folder}/sample/{identifier(prefix)}.md'
    path = f'{COURSE}/{rel}'
    target = s.vault / path
    temp = target.with_name(f'.engine-{jid}-0')
    data = b'# Published artifact\n'
    result = dict(artifacts=[], changed=True, grading_status=None)
    with TestClient(app), app.state.worker.db() as db:
        job = dict(job_id=jid, skill=skill, status='running', result=None, error=None)
        db.execute('INSERT INTO jobs VALUES (?,?,?,NULL,?,?)', (jid, 'running', time.time(), '{}', json.dumps(job)))
        db.execute('INSERT INTO intents VALUES (?,?,?)', (jid, json.dumps(result), json.dumps([[path, None, digest(data), data.decode()]])))

    # Inject the on-disk state left after link() but before unlink().
    written = b'# Changed artifact\n' if state == 'changed' else data
    temp.write_bytes(written)
    os.link(temp, target)
    other = temp.with_name('.other')
    if state == 'extra_link':
        os.link(target, other)
    if state == 'wrong_alias':
        temp.rename(other)
        temp.write_bytes(written)
    with pytest.raises(Error, match='invalid_path'):
        Vault(s.vault).read(path)

    restarted = create_app(s)
    with TestClient(restarted) as c:
        response = c.get(f'{BASE}/files/{rel}')
        job = c.get('/api/jobs/' + jid).json()
        with restarted.state.worker.db() as db:
            intent = db.execute('SELECT 1 FROM intents WHERE id=?', (jid,)).fetchone()
        if state == 'published':
            assert job['status'] == 'succeeded', job
            assert job['result'] == result
            assert intent is None
            assert response.status_code == 200 and response.content == data
            assert target.stat().st_nlink == 1 and not temp.exists()
        else:
            assert response.status_code == 503 and response.json()['error']['code'] == 'wiki_recovery_conflict'
            assert job['status'] == 'running' and intent is not None
            assert target.read_bytes() == temp.read_bytes() == written
            if state in ('extra_link', 'wrong_alias'):
                assert other.read_bytes() == written and os.path.samefile(other, target)


@pytest.mark.parametrize(('limit', 'status', 'code'), [
    ('deadline', 'timed_out', 'execution_timeout'), ('stop', 'failed', 'worker_interrupted'),
])
@pytest.mark.parametrize('already_curated', [False, True])
def test_curator_honors_limits_before_commit(tmp_path, monkeypatch, limit, status, code, already_curated):
    s = setup(tmp_path)
    app = create_app(s)
    worker = app.state.worker
    pipe = worker.execute.__self__
    with TestClient(app) as c:
        fid = SEED_FB
        if not already_curated:
            exam = complete(c, 'examiner', lecture_ids=[LECTURE])['artifacts'][0]['id']
            fid = complete(c, 'grader', exam_id=exam, submission_id=SUB)['artifacts'][0]['id']
        paths = [s.vault / f'{COURSE}/05_Wiki/{kind}.md' for kind in KINDS] + [s.vault / LOG]
        before = [p.read_bytes() for p in paths]
        clock = SimpleNamespace(monotonic=time.monotonic)
        monkeypatch.setattr(pipeline, 'time', clock)
        snapshot = pipe.snapshot

        def reach_limit(course):
            result = snapshot(course)
            if limit == 'deadline':
                clock.monotonic = lambda: float('inf')
            else:
                worker.stop.set()
            return result

        monkeypatch.setattr(pipe, 'snapshot', reach_limit)
        # Let baseline produce an observable job result; record any commit calls.
        entered = []
        commit = pipe.commit

        def record_commit(*args, **kwargs):
            entered.append(True)
            return commit(*args, **kwargs)

        monkeypatch.setattr(pipe, 'commit', record_commit)
        job = wait(c, post(c, 'wiki_curator', feedback_id=fid).headers['location'])
        assert job['status'] == status, job
        assert job['error']['code'] == code
        assert not entered
        assert [p.read_bytes() for p in paths] == before
        with worker.db() as db:
            assert not db.execute('SELECT 1 FROM intents').fetchone()


def test_curator_finishes_started_commit(tmp_path, monkeypatch):
    s = setup(tmp_path)
    app = create_app(s)
    worker = app.state.worker
    pipe = worker.execute.__self__
    with TestClient(app) as c:
        exam = complete(c, 'examiner', lecture_ids=[LECTURE])['artifacts'][0]['id']
        fid = complete(c, 'grader', exam_id=exam, submission_id=SUB)['artifacts'][0]['id']
        write = pipe.v.write
        seen = set()

        def stop_after_intent(path, *args, **kwargs):
            with worker.db() as db:
                seen.update(row['id'] for row in db.execute('SELECT id FROM intents'))
            monkeypatch.setattr(pipeline, 'time', SimpleNamespace(monotonic=lambda: float('inf')))
            worker.stop.set()
            return write(path, *args, **kwargs)

        monkeypatch.setattr(pipe.v, 'write', stop_after_intent)
        job = wait(c, post(c, 'wiki_curator', feedback_id=fid).headers['location'])
        assert seen == {job['job_id']}
        assert job['status'] == 'succeeded' and job['result']['changed']
        assert fid in (s.vault / LOG).read_text()
        with worker.db() as db:
            assert not db.execute('SELECT 1 FROM intents').fetchone()
