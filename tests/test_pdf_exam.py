import json
import os
import sys
from pathlib import Path

import pymupdf

from study_engine import runner
from test_api import COURSE, LECTURE, client, complete  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'study_engine'))
from media_child import render  # noqa: E402

FONT = os.environ.get('TEST_PDF_FONT', '/Library/Fonts/Arial Unicode.ttf')
PROMPT = '[30점] 강성 방정식 dy/dt = −1000y + 3000 − 2000e⁻ᵗ 를 보자. (a) 명시적 Euler로 한 스텝 계산하시오. (b) implicit Euler 식을 세우시오.\n(c) yᵢ₊₁ 과 비교하시오.'


def exam_with_prompt(monkeypatch, c, prompt):
    original = runner.execute

    def run(s, stop, req, data, deadline):
        out, by = original(s, stop, req, data, deadline)
        if req['skill'] == 'examiner':
            out['questions'][0]['prompt'] = prompt
        return out, by
    monkeypatch.setattr(runner, 'execute', run)
    return complete(c, 'examiner', lecture_ids=[LECTURE])['artifacts'][0]['download_url']


def pages(pdf):
    with pymupdf.open(stream=pdf, filetype='pdf') as doc:
        return [p.get_text() for p in doc]


def test_exam_pdf_is_laid_out_as_an_exam_sheet(client, monkeypatch):  # noqa: F811
    c, _ = client
    url = exam_with_prompt(monkeypatch, c, PROMPT)
    title = next(x['title'] for x in c.get('/api/courses').json()['courses'] if x['id'] == COURSE)
    r = c.get(url + '?format=pdf')
    assert r.status_code == 200, r.text
    text = pages(r.content)
    first = text[0]
    assert title in first and '샘플 시험지' in first
    assert all(field in first for field in ('이름', '학번', '점수', 'Q1', '풀이'))
    lines = [line.strip() for line in first.splitlines()]
    # Each sub-question starts its own line; the points tag moved out of the stem into the badge.
    assert any(line.startswith('(a) 명시적') for line in lines) and any(line.startswith('(b) implicit') for line in lines)
    assert any(line.startswith('(c)') for line in lines)
    assert '[30점]' not in first
    grading = next(i for i, page in enumerate(text) if '채점 기준 · 모범답안' in page)
    assert grading > 0 and '이름' not in text[grading]
    assert '근거 ·' in ''.join(text[grading:]) and '근거 ·' not in ''.join(text[:grading])


def test_live_round_and_course_title_come_from_the_header():
    exam = ('---\nid: exam-10000000-0000-4000-8000-000000000009\ncourse: 01_Sample_Course\nrecord_type: live\ncreated_at: "2026-12-20T09:37:00Z"\n'
            'questions:\n- id: q01\n  prompt: 문제\n  criteria:\n  - {id: c01, answer: 답, points: 5}\n  source_refs: []\n---\n# 시험\n')
    first = pages(render(exam.encode(), FONT, {}, dict(course='공학수학', round=3)))[0]
    assert '공학수학' in first and '3회차 시험지' in first and '5점 만점' in first


def test_modifier_letters_the_font_lacks_still_render():
    out = render('# 수식\ne⁻ᵗ, yᵢ₊₁, xₙ'.encode(), FONT)
    with pymupdf.open(stream=out, filetype='pdf') as doc:
        spans = [s for b in doc[0].get_text('dict')['blocks'] for line in b.get('lines', []) for s in line['spans']]
    body = max(s['size'] for s in spans if 'e⁻' in s['text'])
    # Arial Unicode has no U+1D57/U+1D62/U+2099, so each prints as a smaller raised or lowered letter, not a full-size one.
    assert {s['text'] for s in spans if s['size'] < body} >= {'t', 'i', 'n'}


def test_prompt_line_breaks_survive_into_the_web_body(client, monkeypatch):  # noqa: F811
    c, _ = client
    url = exam_with_prompt(monkeypatch, c, PROMPT)
    body = c.get(url).text.split('\n---\n', 1)[1]
    assert '세우시오.  \n\\(c\\) yᵢ₊₁' in body


def one_question_exam(prompt):
    return ('---\nid: exam-10000000-0000-4000-8000-000000000009\ncourse: 01_Sample_Course\nrecord_type: live\ncreated_at: "2026-12-20T09:37:00Z"\n'
            f'questions:\n- id: q01\n  prompt: {json.dumps(prompt, ensure_ascii=False)}\n  criteria:\n  - {{id: c01, answer: 답, points: 12}}\n'
            '  source_refs: []\n---\n# 시험\n').encode()


def test_symbols_and_lookalikes_the_font_lacks_still_render():
    # Models write superscript q, which Unicode lacks, as U+146B (Canadian Syllabics KE): no glyph in either font.
    out = render(one_question_exam('[4차 시험 · 2번 · 12점] 오차 지배항 C₂·hᑫ, 수렴 ⟶ 0, 내적 ⟨x⟩'), FONT, {}, {})
    assert isinstance(out, bytes), out
    with pymupdf.open(stream=out, filetype='pdf') as doc:
        first = doc[0].get_text()
        spans = [s for b in doc[0].get_text('dict')['blocks'] for line in b.get('lines', []) for s in line['spans']]
    assert '4차 시험' not in first and '2번' not in first and '12점]' not in first
    body = max(s['size'] for s in spans if '오차' in s['text'])
    assert any(s['text'] == 'q' and s['size'] < body for s in spans)
    assert any('⟶' in s['text'] and 'Symbols' in s['font'] for s in spans)
    assert all(c in first for c in '⟨⟩')


def test_a_leading_bracket_that_is_not_a_number_tag_stays():
    first = pages(render(one_question_exam('[단위: m/s] 속도를 구하시오.'), FONT, {}, {}))[0]
    assert '[단위: m/s] 속도를 구하시오.' in first
