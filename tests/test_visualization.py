import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pymupdf
import pytest
from PIL import Image

from study_engine import runner, visualization as v
from study_engine.core import Error, ModelChoice, Settings, Vault
from study_engine.visual_child import python_tree, svg_tree
from test_api import client, complete, COURSE, BASE, LECTURE

SVG = '<svg width="800" height="500"><rect x="300" y="200" width="200" height="100" fill="#dddddd"/><line x1="400" y1="200" x2="400" y2="70" stroke="black" stroke-width="3"/><polygon points="400,60 390,80 410,80"/><text x="430" y="100">힘 F = 10 N</text><text x="400" y="350" text-anchor="middle">질량 m, α = 30°</text></svg>'
SPEC = dict(language='svg', code=SVG, alt='물체의 자유물체도')
ASSET = 'assets/vis-10000000-0000-4000-8000-000000000001.png'


def settings(tmp_path):
    return Settings(runtime=tmp_path)


def png(tmp_path, spec=SPEC):
    return v.render(settings(tmp_path), threading.Event(), spec, time.monotonic() + 20)


def test_svg_korean_png_dimensions(tmp_path):
    raw = png(tmp_path)
    with Image.open(io.BytesIO(raw)) as image:
        assert image.size == (1600, 1000)
        assert image.convert('L').getextrema()[0] < 100


def test_python_numpy_mathtext_korean(tmp_path):
    code = 'x = np.linspace(0, 6, 100)\ny = np.sin(x)\nax.plot(x, y, label="변위")\nax.set_title(r"한글 $F=ma$ $\\alpha$")\nax.set_xlabel("시간 (s)")\nax.legend()'
    raw = png(tmp_path, dict(language='python', code=code, alt='그래프'))
    with Image.open(io.BytesIO(raw)) as image:
        assert image.size == (1600, 1000)
        assert len(raw) > 10000


@pytest.mark.parametrize('code', [
    'import os', 'open("/etc/passwd")', '__import__("socket")', 'np.load("secret.npy")',
    'np.save("oops", [1])', 'ax.figure.savefig("oops")', 'ax.set_title("x", usetex=True)',
    'while True: pass', '[x for x in [1]]', 'x = ().__class__', 'ax = 1',
    'np.array([1], **{})', 'ax.plot([1], url="http://example.com")',
])
def test_python_capabilities_rejected(code):
    with pytest.raises(ValueError):
        python_tree(code)


@pytest.mark.parametrize('body', [
    '<script>alert(1)</script>', '<image href="file:///etc/passwd"/>', '<use href="#a"/>',
    '<rect style="fill:url(http://example.com)"/>', '<path fill="url(file:///etc/passwd)"/>',
    '<foreignObject/>', '<text onclick="x">x</text>', '<g transform="scale(2)"/>',
])
def test_svg_capabilities_rejected(body):
    with pytest.raises(ValueError):
        svg_tree('<svg width="800" height="500">' + body + '</svg>')


def test_entity_and_dimensions_rejected():
    for code in ('<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg>&x;</svg>', '<svg width="999999" height="500"/>'):
        with pytest.raises(ValueError):
            svg_tree(code)


def test_child_audit_denies_files_network_and_process(tmp_path):
    script = '''
import socket, subprocess
from study_engine.visual_child import restrict
restrict()
for action in [lambda: open('/etc/passwd'), lambda: open('oops','w'), lambda: socket.socket(), lambda: subprocess.run(['true'])]:
    try: action()
    except PermissionError: continue
    raise RuntimeError('capability available')
print('blocked')
'''
    result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'blocked'
    assert not (tmp_path / 'oops').exists()


def test_renderer_deadline_and_cancellation(tmp_path):
    with pytest.raises(Error, match='execution_timeout'):
        v.render(settings(tmp_path), threading.Event(), SPEC, time.monotonic() - 1)
    stop = threading.Event(); stop.set()
    with pytest.raises(Error, match='worker_interrupted'):
        v.render(settings(tmp_path), stop, SPEC, time.monotonic() + 10)


def with_visuals(monkeypatch):
    original = runner.execute
    def run(s, stop, req, data, deadline):
        out, by = original(s, stop, req, data, deadline)
        if req['skill'] == 'examiner':
            out['questions'][0]['visualization'] = SPEC
        elif req['skill'] == 'tutor':
            out['visualizations'] = [SPEC]
        elif req['skill'] == 'interviewer' and data['action'] != 'end':
            out['visualizations'] = [SPEC]
        return out, by
    monkeypatch.setattr(runner, 'execute', run)


def test_exam_png_api_pdf_and_grading_remain_usable(client, monkeypatch):
    with_visuals(monkeypatch)
    c, vault = client
    result = complete(c, 'examiner', attachment_paths=[f'01_Lectures/sample/{LECTURE}.md'])
    assert result['visual_review'] == 'skipped'
    assert result['visualization_warnings']
    url = result['artifacts'][0]['download_url']
    text = c.get(url).text
    images = v.IMAGE.findall(text)
    assert len(images) == 1
    path = images[0][1].removeprefix('../../')
    response = c.get(f'{BASE}/files/{path}')
    assert response.status_code == 200 and response.headers['content-type'] == 'image/png'
    pdf = c.get(url + '?format=pdf')
    assert pdf.status_code == 200, pdf.text
    with pymupdf.open(stream=pdf.content, filetype='pdf') as doc:
        image_info = [i for page in doc for i in page.get_image_info()]
        assert len(image_info) == 1
        x0, y0, x1, y1 = image_info[0]['bbox']
        assert (x1 - x0) / (y1 - y0) == pytest.approx(1.6, rel=.001)
        assert '기본키' in ''.join(p.get_text() for p in doc)
    from test_api import SUB
    graded = complete(c, 'grader', exam_id=result['artifacts'][0]['id'], submission_id=SUB)
    assert graded['grading_status'] == 'graded'


def test_tutor_inline_image(client, monkeypatch):
    with_visuals(monkeypatch)
    c, _ = client
    answer = complete(c, 'tutor', prompt='그래프로 설명해 줘')['answer']
    url = v.IMAGE.findall(answer)[0][1]
    assert c.get(url).status_code == 200


def test_interview_inline_image_persisted(client, monkeypatch):
    with_visuals(monkeypatch)
    c, _ = client
    response = c.post(f'{BASE}/interviews', json=dict(record_type='sample', lecture_ids=[LECTURE], message='그림으로 보여줘'))
    assert response.status_code == 202, response.text
    for _ in range(200):
        job = c.get(response.headers['location']).json()
        if job['status'] not in ('queued', 'running'): break
        time.sleep(.025)
    assert job['status'] == 'succeeded', job
    url = v.IMAGE.findall(job['result']['reply'])[0][1]
    assert c.get(url).status_code == 200
    session = c.get(f"{BASE}/interviews/{job['result']['session_id']}").json()
    assert url in session['turns'][-1]['text']


def test_render_failure_keeps_answer(client, monkeypatch):
    with_visuals(monkeypatch)
    def failed(*args): raise Error('visualization_failed')
    monkeypatch.setattr(v, 'render', failed)
    c, _ = client
    answer = complete(c, 'tutor', prompt='FBD')['answer']
    assert '시각화를 생성하지 못했습니다' in answer
    assert not v.IMAGE.findall(answer)


def test_asset_symlink_and_cross_course_rejected(client, tmp_path):
    c, root = client
    folder = root / COURSE / 'assets'; folder.mkdir()
    (root / COURSE / ASSET).symlink_to(root / '00_System/courses.yml')
    assert c.get(f'{BASE}/files/{ASSET}').status_code == 400
    payload = v.pdf_payload(Vault(root), COURSE, b'![x](/api/courses/02_Other/files/assets/vis-10000000-0000-4000-8000-000000000001.png)')
    assert not json.loads(payload)['images']


def fake_pipeline(tmp_path):
    root = tmp_path / 'vault'; root.mkdir(); (root / COURSE).mkdir()
    return SimpleNamespace(s=settings(tmp_path), v=Vault(root), worker=SimpleNamespace(stop=threading.Event(), lock=threading.RLock()))


def test_review_regenerates_at_most_once(tmp_path, monkeypatch):
    p = fake_pipeline(tmp_path)
    calls = []
    def review(*args):
        calls.append('review')
        assert args[3][0]['png'].startswith(b'\x89PNG')
        return {'needs_revision': True, 'feedback': '축 단위 수정'}, {'id': 'claude-sonnet'}
    def regenerate(feedback):
        calls.append('regenerate')
        assert feedback == '축 단위 수정'
        return [dict(id='q01', visualization=SPEC, prompt='수정')]
    monkeypatch.setattr(v, 'review', review)
    qs, images, warnings, status = v.exam(p, dict(course=COURSE), [dict(id='q01', visualization=SPEC)], regenerate, lambda qs: None, time.monotonic() + 20)
    assert calls == ['review', 'regenerate']
    assert qs[0]['prompt'] == '수정' and status == 'revised_once'
    assert len(list((p.v.root / COURSE / 'assets').iterdir())) == 1


def test_review_failure_keeps_exam(tmp_path, monkeypatch):
    p = fake_pipeline(tmp_path)
    def review(*args): raise Error('model_unavailable')
    monkeypatch.setattr(v, 'review', review)
    qs = [dict(id='q01', visualization=SPEC)]
    result = v.exam(p, dict(course=COURSE), qs, lambda _: pytest.fail('no regeneration'), lambda _: None, time.monotonic() + 20)
    assert result[0] == qs and result[1] and result[2] and result[3] == 'skipped'


def test_402_fallback_attaches_actual_png(tmp_path):
    p = fake_pipeline(tmp_path)
    log = tmp_path / 'calls'
    fake = tmp_path / 'hermes'
    fake.write_text(f'''#!{sys.executable}
import json,sys
from pathlib import Path
args=sys.argv
query=sys.stdin.read()
assert '--image' in args
assert Path(args[args.index('--image')+1]).read_bytes().startswith(b'\\x89PNG')
assert '"png"' not in query
provider=args[args.index('--provider')+1]
with open({str(log)!r},'a') as f: f.write(provider+'\\n')
if provider=='broke':
 print(json.dumps(dict(type='result',exit_code=1,text='HTTP 402 insufficient_quota')))
else:
 print(json.dumps(dict(type='result',exit_code=0,text='{{"needs_revision":false,"feedback":""}}')))
''')
    fake.chmod(0o755)
    p.s.runner_mode = 'live'
    p.s.command = (sys.executable, str(runner.HERE / 'hermes_runner.py'), '--hermes', str(fake))
    p.s.choices = {name: ModelChoice(name, name, provider, name) for name, provider in [('claude-sonnet', 'broke'), ('gpt-sol', 'works')]}
    image = dict(key='q01', alt='힘', png=png(tmp_path))
    result, by = v.review(p, dict(course=COURSE, record_type='sample'), [dict(prompt='F = 10 N')], [image], time.monotonic() + 20)
    assert not result['needs_revision'] and by['id'] == 'gpt-sol'
    assert log.read_text().splitlines() == ['broke', 'works']


def test_bad_revision_preserves_original(tmp_path, monkeypatch):
    p = fake_pipeline(tmp_path)
    monkeypatch.setattr(v, 'review', lambda *args: ({'needs_revision': True, 'feedback': 'fix'}, {'id': 'gpt-sol'}))
    calls = []
    def regenerate(_):
        calls.append(1)
        raise Error('runner_output_invalid')
    qs = [dict(id='q01', visualization=SPEC)]
    result = v.exam(p, dict(course=COURSE), qs, regenerate, lambda _: None, time.monotonic() + 20)
    assert len(calls) == 1 and result[0] == qs and result[1] and result[2]


def test_review_both_unavailable_only_two_attempts(tmp_path, monkeypatch):
    p = fake_pipeline(tmp_path)
    p.s.runner_mode = 'live'
    p.s.choices = {name: ModelChoice(name, name, 'test', name) for name in ('claude-sonnet', 'gpt-sol')}
    calls = []
    def unavailable(s, stop, req, data, deadline):
        calls.append(req['model'])
        raise Error('model_unavailable')
    monkeypatch.setattr(runner, 'execute', unavailable)
    with pytest.raises(Error, match='model_unavailable'):
        v.review(p, dict(course=COURSE, record_type='sample'), [], [], time.monotonic() + 20)
    assert calls == ['claude-sonnet', 'gpt-sol']


def test_no_figures_no_review_or_extra_model_call(tmp_path, monkeypatch):
    p = fake_pipeline(tmp_path)
    monkeypatch.setattr(v, 'review', lambda *args: pytest.fail('unexpected review'))
    result = v.exam(p, dict(course=COURSE), [dict(id='q01')], lambda _: pytest.fail('unexpected regeneration'), lambda _: None, time.monotonic() + 20)
    assert result[1:] == ([], [], 'not_requested')


def test_python_resource_expansion_rejected(tmp_path):
    spec = dict(language='python', code='x = np.linspace(0, 1, 10000)\ny = np.array([x, x])', alt='bad')
    with pytest.raises(Error, match='visualization_failed'):
        png(tmp_path, spec)


@pytest.mark.parametrize('figures, kept', [([], None), ([dict(language='svg', code='<svg/>', alt='그림')], '그림')])
def test_a_question_figure_under_the_chat_answers_key_is_accepted(figures, kept):
    from study_engine.schemas import Question
    row = dict(id='q01', prompt='문제', criteria=[dict(id='c01', answer='답', points=1)], target_issue_ids=[],
               source_refs=[dict(lecture_id='lec-10000000-0000-4000-8000-000000000001', locator='line:1', quote='근거')])
    made = Question.model_validate(row | dict(visualizations=figures)).visualization
    assert (made and made.alt) == kept
    with pytest.raises(ValueError):
        Question.model_validate(row | dict(visualizations=[dict(language='svg', code='<svg/>', alt='그림')] * 2))
