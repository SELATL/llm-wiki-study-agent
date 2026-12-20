"""A hand-edited weakness wiki or one failed extraction must not break or erase an interview."""
import pytest
from test_api import client, COURSE, LECTURE
from test_interview import start, turn, finish, WIKI
from konkuk_engine.core import Error

OTHER = 'lec-10000000-0000-4000-8000-000000000005'
WIKI_FILE = f'{COURSE}/05_Wiki/interview_weaknesses.md'


def stuck_session(c):
    url = start(c)
    turn(c, url, message='모르겠어')
    turn(c, url, 'end')


@pytest.mark.parametrize('edit', [
    lambda raw: raw + '\n내 메모: 다음 주에 다시 볼 것\n',
    lambda raw: '그냥 적어 둔 메모\n',
])
def test_hand_edited_wiki(client, edit):
    c, vault = client
    stuck_session(c)
    path = vault / WIKI_FILE
    path.write_text(edit(path.read_text()))
    before = path.read_bytes()
    url = start(c)
    turn(c, url, message='모르겠어')
    result = turn(c, url, 'end')
    assert result['wiki_warning']
    assert c.get(url).json()['status'] == 'ended'
    assert path.read_bytes() == before


def test_clean_wiki_has_no_warning(client):
    c, _ = client
    url = start(c)
    turn(c, url, message='모르겠어')
    assert turn(c, url, 'end')['wiki_warning'] is None


@pytest.fixture
def two_lectures(client, monkeypatch):
    c, vault = client
    (vault / COURSE / f'01_Lectures/sample/{OTHER}.md').write_text('정규화는 중복을 줄이는 설계 과정이다.\n')
    p = c.app.state.worker.execute.__self__
    extract, broken = p.extract, set()

    def flaky(path, raw, deadline):
        if any(i in path for i in broken):
            raise Error('media_failed')
        return extract(path, raw, deadline)
    monkeypatch.setattr(p, 'extract', flaky)
    return c, start(c, lecture_ids=[LECTURE, OTHER]), broken


def test_failed_extraction_keeps_judgments(two_lectures):
    c, url, broken = two_lectures
    turn(c, url, message='모르겠어')
    turn(c, url, 'explain')
    before = c.get(url).json()
    assert before['turns'][2]['assessment']['evidence']['lecture_id'] == LECTURE
    assert before['state']['return_to'][0]['evidence']['lecture_id'] == LECTURE
    broken.add(LECTURE)
    turn(c, url, 'hint')
    after = c.get(url).json()
    assert after['turns'][2]['assessment'] == before['turns'][2]['assessment']
    assert after['state']['return_to'] == before['state']['return_to']
    assert after['turns'][-1]['evidence']['lecture_id'] == OTHER
    broken.clear()
    turn(c, url, 'end')
    issue, = c.get(WIKI).json()['issues']
    assert issue['history'][0]['evidence'] == before['turns'][2]['assessment']['evidence']


def test_back_to_unreadable_frame_fails_without_change(two_lectures):
    c, url, broken = two_lectures
    turn(c, url, 'explain')
    before = c.get(url).json()
    broken.add(LECTURE)
    r = c.post(url + '/turns', json=dict(action='back', message=''))
    assert finish(c, r, 'failed')['error']['code'] == 'lecture_unreadable'
    assert c.get(url).json() == before


def test_end_while_unreadable_keeps_judgment(two_lectures):
    c, url, broken = two_lectures
    turn(c, url, message='모르겠어')
    broken.add(LECTURE)
    turn(c, url, 'end')
    session = c.get(url).json()
    assert session['status'] == 'ended'
    assert session['turns'][2]['assessment']['evidence']['lecture_id'] == LECTURE
    assert not c.get(WIKI).json()['issues']
