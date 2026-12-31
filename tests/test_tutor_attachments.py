"""A lecture whose cover is a picture must still be usable in a question; one with no readable page must not."""
import sys

import pymupdf
import pytest
from test_api import client, complete, COURSE
from test_interview import finish
from study_engine import runner


def upload(c, *pages):
    """A PDF with one page per string; an empty string makes a page without text, like an image-only cover."""
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
        data = doc.tobytes()
    r = c.post('/api/uploads', data={'course': COURSE, 'record_type': 'sample', 'kind': 'lecture'}, files={'file': ('lecture.pdf', data, 'application/pdf')})
    assert r.status_code == 201, r.text
    return r.json()['path']


def test_unreadable_pages_are_left_out_and_reported(client, monkeypatch):
    c, _ = client
    seen, original = [], runner.execute
    monkeypatch.setattr(runner, 'execute', lambda s, stop, req, data, deadline: (seen.append(data), original(s, stop, req, data, deadline))[1])
    path = upload(c, '', 'primary key')
    assert 'primary key' in complete(c, 'tutor', prompt='요약', attachment_paths=[path])['answer']
    attachment, = seen[0]['attachments']
    assert [s['locator'] for s in attachment['segments']] == ['page:2']
    assert attachment['unreadable'] == ['page:1']


def test_unreadable_attachment_does_not_block_a_readable_one(client):
    c, _ = client
    paths = [upload(c, ''), upload(c, 'primary key')]
    assert 'primary key' in complete(c, 'tutor', prompt='요약', attachment_paths=paths)['answer']


def test_no_readable_page_still_fails(client):
    c, _ = client
    r = c.post('/api/jobs', json=dict(skill='tutor', course=COURSE, record_type='sample', prompt='요약', attachment_paths=[upload(c, '', '')]))
    assert finish(c, r, 'failed')['error']['code'] == 'attachment_unreadable'


def test_exam_and_notes_leave_out_unreadable_pages(client):
    c, vault = client
    lecture = upload(c, '', 'primary key').split('/')[-1].removesuffix('.pdf')
    for skill in ('examiner', 'notes'):
        artifact = complete(c, skill, lecture_ids=[lecture])['artifacts'][0]
        assert '제외한 쪽이 있습니다. 강의 1: page:1' in (vault / COURSE / artifact['path']).read_text()


def test_exam_needs_a_readable_page_in_every_lecture(client):
    c, _ = client
    ids = [upload(c, *pages).split('/')[-1].removesuffix('.pdf') for pages in (['primary key'], [''])]
    r = c.post('/api/jobs', json=dict(skill='examiner', course=COURSE, record_type='sample', lecture_ids=ids))
    assert finish(c, r, 'failed')['error']['code'] == 'lecture_unreadable'


def picture_pdf(text):
    """A PDF whose only page is a picture of the text."""
    with pymupdf.open() as source, pymupdf.open() as doc:
        source.new_page(width=600, height=200).insert_text((40, 100), text, fontsize=28, fontname='korea')
        doc.new_page(width=600, height=200).insert_image((0, 0, 600, 200), pixmap=source[0].get_pixmap(dpi=200))
        return doc.tobytes()


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS text recogniser')
def test_picture_page_is_recognised_once(client, monkeypatch):
    c, _ = client
    calls, original = [], runner.media
    monkeypatch.setattr(runner, 'media', lambda s, stop, op, *rest: (calls.append(op), original(s, stop, op, *rest))[1])
    r = c.post('/api/uploads', data={'course': COURSE, 'record_type': 'sample', 'kind': 'lecture'}, files={'file': ('scan.pdf', picture_pdf('기본키는 행을 식별한다'), 'application/pdf')})
    for _ in range(2):
        assert '기본키' in complete(c, 'tutor', prompt='요약', attachment_paths=[r.json()['path']])['answer']
    assert calls.count('extract') == 1
