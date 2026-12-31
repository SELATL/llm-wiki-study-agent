"""The student rates how much each weakness needs review, and exams follow the rating."""
import pytest
from test_api import client, BASE, COURSE
from test_memory import grade, issues, replies, study, weak


@pytest.fixture
def three(study, replies):
    """Three open weaknesses, a, b and c, from three chats."""
    for name in 'abc':
        replies.update(weaknesses=[weak('said_confused', '이게 헷갈려', issue=name, title=name)])
        study.ask('이게 헷갈려')
        study.ask('다음')
    replies.clear()
    return study


def rate(study, issue, priority, **other):
    return study.c.patch(f'{BASE}/wiki/{issue}', json=dict(record_type='live', priority=priority) | other)


def examined(study):
    return [(i['issue_id'], i['priority']) for i in study.given('examiner')['priority_issues']]


def test_exams_put_high_first_and_carry_one_low(three):
    assert {i['priority'] for i in issues(three).values()} == {'medium'}
    assert rate(three, 'c', 'high').json() == dict(issue_id='c', record_type='live', priority='high')
    grade(three)
    assert examined(three) == [('c', 'high'), ('a', 'medium'), ('b', 'medium')]
    rate(three, 'a', 'low'), rate(three, 'b', 'low')
    grade(three)
    assert [x for x in examined(three) if x[1] == 'low'] == [('a', 'low')] and examined(three)[0] == ('c', 'high')
    assert '복습 상' in three.read(f'{COURSE}/05_Wiki/unknowns.md')


def test_a_rating_survives_new_evidence(three, replies):
    rate(three, 'a', 'low')
    replies.update(weaknesses=[weak('said_confused', '또 헷갈려', issue='a')])
    three.ask('또 헷갈려')
    three.ask('다음')
    row = issues(three)['a']
    assert len(row['chats']) == 2 and row['priority'] == 'low'


def test_questions_see_the_rating(three):
    rate(three, 'b', 'high')
    three.ask('질문')
    assert {i['issue_id']: i['priority'] for i in three.given()['open_issues']} == dict(a='medium', b='high', c='medium')


def test_bad_ratings_are_refused(three):
    assert rate(three, 'nope', 'high').json()['error']['code'] == 'issue_not_found'
    assert rate(three, 'a', 'high', record_type='sample').status_code == 404
    assert rate(three, 'a', 'top').status_code == 422
    assert rate(three, 'a', ['high']).status_code == 422
    assert issues(three)['a']['priority'] == 'medium'
