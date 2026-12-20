import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'study_engine'))
from media_child import render  # noqa: E402

FONT = os.environ.get('TEST_PDF_FONT', '/Library/Fonts/Arial Unicode.ttf')


def test_math_alphanumerics_fall_back_to_plain_letters():
    out = render('# 수치해석\n𝑓(𝒙) = 𝟐𝑦 + 𝟏'.encode(), FONT)
    assert isinstance(out, bytes) and out.startswith(b'%PDF-')


def test_glyph_without_any_fallback_is_still_rejected():
    assert render('# t\n🙂'.encode(), FONT) == {'error': 'pdf_glyph_unsupported'}


def test_markdown_escapes_print_as_the_text_they_stand_for():
    import pymupdf
    from study_engine.pipeline import esc
    prompt = '[34점] y(t) = e^(-t), h < 0.002 & y_{i-1} | O(h^3) #1 *a* `b` ~c~ \\d'
    out = render(f'## q01\n{esc(prompt)}\n| a\\|b | c |\n|---|---|\n| x | y |'.encode(), FONT)
    with pymupdf.open(stream=out, filetype='pdf') as doc:
        text = ' '.join(''.join(p.get_text() for p in doc).split())
    assert prompt in text
    assert 'a|b' in text
