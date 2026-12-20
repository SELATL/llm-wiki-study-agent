"""'자료 만들기': study notes made from chosen lectures, saved to the vault and exported as a themed PDF."""
import pymupdf

from study_engine import runner
from study_engine.core import parse_models
from study_engine.pipeline import safe_markdown
from test_api import BASE, COURSE, LECTURE, client, complete  # noqa: F401
from test_pdf_exam import pages


def make_notes(monkeypatch, c, **change):
    original = runner.execute

    def run(s, stop, req, data, deadline):
        out, by = original(s, stop, req, data, deadline)
        if req['skill'] == 'notes':
            out.update(change)
        return out, by
    monkeypatch.setattr(runner, 'execute', run)
    return complete(c, 'notes', lecture_ids=[LECTURE], prompt='핵심 개념 위주로 정리해 줘')


def test_notes_are_saved_to_the_vault_with_their_sources(client, monkeypatch):  # noqa: F811
    c, vault = client
    result = make_notes(monkeypatch, c)
    note = result['artifacts'][0]
    assert note['kind'] == 'note' and note['path'].startswith('07_Notes/sample/note-')
    text = (vault / COURSE / note['path']).read_text()
    assert text.startswith('---\n') and 'title: 요점 정리' in text
    assert '# [샘플 · 가상] 요점 정리' in text and '## 핵심 개념' in text and '## 근거' in text
    assert c.get(note['download_url']).text == text


def test_notes_pdf_has_the_themed_header_sections_and_callout(client, monkeypatch):  # noqa: F811
    c, _ = client
    url = make_notes(monkeypatch, c)['artifacts'][0]['download_url']
    title = next(x['title'] for x in c.get('/api/courses').json()['courses'] if x['id'] == COURSE)
    r = c.get(url + '?format=pdf')
    assert r.status_code == 200, r.text
    with pymupdf.open(stream=r.content, filetype='pdf') as doc:
        first = doc[0].get_text()
        spans = [s for b in doc[0].get_text('dict')['blocks'] for line in b.get('lines', []) for s in line['spans']]
        fills = {tuple(round(x, 2) for x in d['fill']) for d in doc[0].get_drawings() if d.get('fill')}
    assert title in first and '요점 정리' in first and '학습 자료' in first
    # The title is printed once in the header, not again from the body's own # line.
    assert first.count('요점 정리') == 1
    # Section headings print in the accent green; the callout and table header sit on the light green tint.
    green = (0x03 / 255, 0x6B / 255, 0x3F / 255)
    heading = next(s for s in spans if s['text'] == '핵심 개념')
    assert all(abs(a - b) < .02 for a, b in zip(pymupdf.sRGB_to_pdf(heading['color']), green))
    assert (round(0xEA / 255, 2), round(0xF4 / 255, 2), round(0xEE / 255, 2)) in fills
    assert '꼭 기억할 점' in first and '근거' in first


def test_a_quote_not_in_the_lecture_is_rejected(client, monkeypatch):  # noqa: F811
    c, _ = client
    original = runner.execute

    def run(s, stop, req, data, deadline):
        out, by = original(s, stop, req, data, deadline)
        out['source_refs'][0]['quote'] = '강의에 없는 문장'
        return out, by
    monkeypatch.setattr(runner, 'execute', run)
    r = c.post('/api/jobs', json=dict(skill='notes', course=COURSE, record_type='sample', lecture_ids=[LECTURE]))
    for _ in range(200):
        job = c.get(r.headers['location']).json()
        if job['status'] not in ('queued', 'running'):
            break
    assert job['error']['code'] == 'runner_output_invalid'
    assert job['error']['details'] == dict(problems=[dict(at='source_refs.0', why='quote_not_in_lecture')])


def test_notes_need_lectures(client):  # noqa: F811
    c, _ = client
    assert c.post('/api/jobs', json=dict(skill='notes', course=COURSE, record_type='sample', prompt='정리')).status_code == 422


def test_model_markdown_keeps_no_html_or_remote_images():
    md = safe_markdown('# 제목\n![추적](https://example.com/p.png)\n<script>x</script> a < b\n## 절')
    assert md == '## 제목\n추적\n&lt;script>x&lt;/script> a &lt; b\n## 절'


def test_notes_route_takes_a_fallback():
    choices = '[{"id":"a","label":"A","provider":"p","model":"m"},{"id":"b","label":"B","provider":"q","model":"n"}]'
    _, routes = parse_models(choices, '{"notes":{"choice":"a","reasoning":"medium","fallback":"b"}}')
    assert routes['notes'].choice == 'a' and routes['notes'].fallback == 'b'


def test_notes_pdf_renders_symbols_the_font_lacks(client, monkeypatch):  # noqa: F811
    c, _ = client
    url = make_notes(monkeypatch, c, markdown='## 핵심 공식\n\n오차 C·hᑫ ⟶ 0, yᵢ₊₁ ≤ x²')['artifacts'][0]['download_url']
    r = c.get(url + '?format=pdf')
    assert r.status_code == 200, r.text
    assert '⟶' in pages(r.content)[0]
