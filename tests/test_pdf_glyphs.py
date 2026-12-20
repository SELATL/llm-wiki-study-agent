import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'konkuk_engine'))
from media_child import render  # noqa: E402

FONT = os.environ.get('TEST_PDF_FONT', '/Library/Fonts/Arial Unicode.ttf')


def test_math_alphanumerics_fall_back_to_plain_letters():
    out = render('# 수치해석\n𝑓(𝒙) = 𝟐𝑦 + 𝟏'.encode(), FONT)
    assert isinstance(out, bytes) and out.startswith(b'%PDF-')


def test_glyph_without_any_fallback_is_still_rejected():
    assert render('# t\n🙂'.encode(), FONT) == {'error': 'pdf_glyph_unsupported'}
