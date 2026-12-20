import re

import pymupdf
import pytest

from konkuk_engine import runner, visualization as v
from test_api import client, complete, LECTURE
from test_visualization import SPEC

LARGE_SVG = '<svg width="1600" height="1600"><rect x="200" y="200" width="1200" height="1200" fill="#dddddd" stroke="black"/><text x="800" y="800" text-anchor="middle" font-size="60">정사각 단면</text></svg>'
OTHER = 'assets/vis-20000000-0000-4000-8000-000000000002.png'


def exam_with(monkeypatch, c, spec):
    original = runner.execute
    def run(s, stop, req, data, deadline):
        out, by = original(s, stop, req, data, deadline)
        if req['skill'] == 'examiner':
            out['questions'][0]['visualization'] = spec
        return out, by
    monkeypatch.setattr(runner, 'execute', run)
    url = complete(c, 'examiner', attachment_paths=[f'01_Lectures/sample/{LECTURE}.md'])['artifacts'][0]['download_url']
    [(_, src)] = v.IMAGE.findall(c.get(url).text)
    return url, src.removeprefix('../../')


def pdf_text_and_images(response):
    assert response.status_code == 200, response.text
    with pymupdf.open(stream=response.content, filetype='pdf') as doc:
        return re.sub(r'\s', '', ''.join(p.get_text() for p in doc)), [i for p in doc for i in p.get_image_info()]


def test_largest_svg_exam_exports_pdf_with_image(client, monkeypatch):
    c, _ = client
    url, _ = exam_with(monkeypatch, c, dict(language='svg', code=LARGE_SVG, alt='정사각 단면도'))
    text, images = pdf_text_and_images(c.get(url + '?format=pdf'))
    assert len(images) == 1
    x0, y0, x1, y1 = images[0]['bbox']
    assert (x1 - x0) / (y1 - y0) == pytest.approx(1, rel=.001)
    assert '기본키' in text and '정사각단면도' in text


@pytest.mark.parametrize('damage', ['missing', 'not_png', 'truncated'])
def test_unreadable_asset_becomes_placeholder(client, monkeypatch, damage):
    c, root = client
    url, asset = exam_with(monkeypatch, c, SPEC)
    course = url.split('/')[3]
    png = (root / course / asset).read_bytes()
    # A second, intact figure shows that only the unreadable one is replaced.
    (root / course / OTHER).write_bytes(png)
    exam = root / course / url.split('/files/', 1)[1]
    exam.write_text(exam.read_text() + f'\n![두 번째 그림](../../{OTHER})\n')
    target = root / course / asset
    if damage == 'missing':
        target.unlink()
    else:
        target.write_bytes(b'not a png' if damage == 'not_png' else png[:len(png) // 2])
    text, images = pdf_text_and_images(c.get(url + '?format=pdf'))
    assert len(images) == 1
    assert f'[그림을불러오지못했습니다:{asset.removeprefix("assets/")}]' in text
    assert '기본키' in text and '두번째그림' in text
