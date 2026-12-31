import logging
import os

from test_api import COURSE, LECTURE, SEED_FB, SUB, client, complete  # noqa: F401

URL = f'/api/courses/{COURSE}/exams'
SEED_EXAM = 'exam-10000000-0000-4000-8000-000000000002'
FILES = f'/api/courses/{COURSE}/files'


def sample_exams(c):
    r = c.get(URL)
    assert r.status_code == 200, r.text
    return [e for e in r.json()['exams'] if e['record_type'] == 'sample']


def test_seeded_exam_lists_its_feedback(client):
    c, _ = client
    seed = next(e for e in sample_exams(c) if e['id'] == SEED_EXAM)
    assert seed == {
        'id': SEED_EXAM, 'record_type': 'sample', 'created_at': '2026-01-01T00:00:00Z', 'question_count': 1, 'total_possible': 2, 'recall': None,
        'download_url': f'{FILES}/02_Exams/sample/{SEED_EXAM}.md',
        'feedbacks': [{'id': SEED_FB, 'submission_id': SUB, 'created_at': '2026-01-01T00:00:00Z', 'status': 'graded', 'total_awarded': 1,
                       'total_possible': 2, 'download_url': f'{FILES}/04_Feedback/sample/{SEED_FB}.md'}],
    }
    assert c.get(seed['download_url']).status_code == 200
    assert c.get(seed['feedbacks'][0]['download_url']).status_code == 200


def test_new_exam_then_its_feedback_appear_in_round_order(client):
    c, _ = client
    exam = complete(c, 'examiner', attachment_paths=[f'01_Lectures/sample/{LECTURE}.md'])['artifacts'][0]
    *earlier, new = sample_exams(c)
    assert new['id'] == exam['id'] and SEED_EXAM in [e['id'] for e in earlier]
    assert (new['question_count'], new['total_possible'], new['feedbacks'], new['download_url']) == (1, 2, [], exam['download_url'])

    fb = complete(c, 'grader', exam_id=exam['id'], submission_id=SUB)['artifacts'][0]
    *earlier, new = sample_exams(c)
    assert [f['id'] for e in earlier if e['id'] == SEED_EXAM for f in e['feedbacks']] == [SEED_FB]
    assert [(f['id'], f['submission_id'], f['status'], f['total_awarded'], f['total_possible'], f['download_url']) for f in new['feedbacks']] == [
        (fb['id'], SUB, 'graded', 1, 2, fb['download_url'])]


def test_bad_files_are_skipped_not_fatal(client, caplog):
    c, vault = client
    root = vault / COURSE
    seed_exam = (root / f'02_Exams/sample/{SEED_EXAM}.md').read_text()
    corrupt = 'exam-20000000-0000-4000-8000-000000000001.md'
    (root / '02_Exams/sample' / corrupt).write_text('---\nnot: [valid\n---\n')
    renamed = 'exam-20000000-0000-4000-8000-000000000002.md'
    (root / '02_Exams/sample' / renamed).write_text(seed_exam)
    (root / '02_Exams/live').mkdir(exist_ok=True)
    (root / f'02_Exams/live/{SEED_EXAM}.md').write_text(seed_exam)
    os.symlink(root / f'02_Exams/sample/{SEED_EXAM}.md', root / '02_Exams/sample/exam-20000000-0000-4000-8000-000000000003.md')
    (root / '02_Exams/sample/notes.md').write_text('ignored')
    orphan = 'fb-20000000-0000-4000-8000-000000000004'
    seed_fb = (root / f'04_Feedback/sample/{SEED_FB}.md').read_text()
    (root / f'04_Feedback/sample/{orphan}.md').write_text(
        seed_fb.replace(SEED_FB, orphan).replace(SEED_EXAM, 'exam-20000000-0000-4000-8000-000000000009'))

    with caplog.at_level(logging.WARNING, logger='study_engine.pipeline'):
        r = c.get(URL)
    assert r.status_code == 200, r.text
    exams = r.json()['exams']
    assert SEED_EXAM in [e['id'] for e in exams]
    assert not [e for e in exams if e['id'].startswith('exam-20000000')]
    assert not [e for e in exams if e['id'] == SEED_EXAM and e['record_type'] == 'live']
    assert orphan not in [f['id'] for e in exams for f in e['feedbacks']]
    assert corrupt in caplog.text and renamed in caplog.text


def test_missing_record_folders_are_empty_and_archived_course_allowed(client):
    c, _ = client
    created = c.post('/api/courses', json={'display_name': '운영체제', 'course_id': 'OS_2026-1'})
    assert created.status_code == 201, created.text
    assert c.patch('/api/courses/OS_2026-1', json={'archived': True}).status_code == 200
    r = c.get('/api/courses/OS_2026-1/exams')
    assert r.status_code == 200, r.text
    assert r.json() == {'exams': []}


def test_unknown_or_invalid_course(client):
    c, _ = client
    r = c.get('/api/courses/No_Such_Course/exams')
    assert (r.status_code, r.json()['error']['code']) == (404, 'course_not_found')
    r = c.get('/api/courses/bad.id/exams')
    assert (r.status_code, r.json()['error']['code']) == (400, 'invalid_path')


def test_feedback_attaches_only_within_its_record_type(client):
    c, vault = client
    root = vault / COURSE
    (root / '02_Exams/live').mkdir(exist_ok=True)
    seed_exam = (root / f'02_Exams/sample/{SEED_EXAM}.md').read_text()
    (root / f'02_Exams/live/{SEED_EXAM}.md').write_text(seed_exam.replace('record_type: sample', 'record_type: live'))
    r = c.get(URL)
    assert r.status_code == 200, r.text
    by_record = {e['record_type']: e for e in r.json()['exams'] if e['id'] == SEED_EXAM}
    assert [f['id'] for f in by_record['sample']['feedbacks']] == [SEED_FB]
    assert by_record['live']['feedbacks'] == []
