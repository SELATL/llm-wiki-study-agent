import base64
import csv
import io
import json
import os
import re
import resource
import subprocess
import sys
import unicodedata

from visual_child import MAX_PIXELS, PNG_LIMIT


def limit():
    resource.setrlimit(resource.RLIMIT_CPU, (120, 121))
    if sys.platform == 'linux':
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2, 768 * 1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024**2, 32 * 1024**2))


def ocr(data, cmd):
    if not cmd or not os.path.isabs(cmd):
        return '', 0
    try:
        with open('ocr.tsv', 'w+b') as out, open(os.devnull, 'wb') as err:
            subprocess.run([cmd, 'stdin', 'stdout', '-l', 'kor+eng', 'tsv'], input=data, stdout=out, stderr=err, timeout=25, check=True)
            out.seek(0)
            rows = list(csv.DictReader(io.StringIO(out.read(2 * 1024**2).decode()), delimiter='\t'))
        rows = [r for r in rows if r.get('text') and float(r['conf']) >= 0]
        return ' '.join(r['text'] for r in rows), min((int(float(r['conf'])) for r in rows), default=0)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return '', 0


def inspect(data, ext, extract, cmd):
    rows = []
    def add(loc, text, conf=None):
        rows.append(dict(locator=loc, text=text, ocr_confidence=conf))
    if ext in ('txt', 'md'):
        text = data.decode('utf-8')
        if '\x00' in text:
            raise ValueError
        if extract:
            for i, line in enumerate(text.split('\n'), 1):
                if line.strip():
                    add(f'line:{i}', line.rstrip('\r'))
    elif ext == 'pdf':
        import pymupdf
        if not data.startswith(b'%PDF-'):
            raise ValueError
        with pymupdf.open(stream=data, filetype='pdf') as doc:
            if doc.needs_pass or doc.is_encrypted or not 1 <= len(doc):
                raise ValueError
            if len(doc) > 100:
                raise PageLimit
            for i, page in enumerate(doc, 1):
                if (page.rect.width * 2 + 2) * (page.rect.height * 2 + 2) > 25_000_000 or page.rect.is_empty:
                    raise ValueError
                if extract:
                    text = page.get_text()
                    if text.strip():
                        add(f'page:{i}', text)
                    else:
                        text, confidence = ocr(page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False).tobytes('png'), cmd)
                        add(f'page:{i}', text, confidence)
    else:
        from PIL import Image
        kind = {'png': 'PNG', 'jpg': 'JPEG'}[ext]
        with Image.open(io.BytesIO(data), formats=[kind]) as image:
            if image.width * image.height > 25_000_000 or getattr(image, 'n_frames', 1) != 1:
                raise ValueError
            image.verify()
        with Image.open(io.BytesIO(data), formats=[kind]) as image:
            image.load()
        if extract:
            text, confidence = ocr(data, cmd)
            add('page:1', text, confidence)
    return {'segments': rows, 'uncertain': not rows or any(not row['text'].strip() or (row['ocr_confidence'] is not None and row['ocr_confidence'] < 80) or '\ufffd' in row['text'] for row in rows)}


def render(data, path, images=None):
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, LongTable, TableStyle, Image
    text = data.decode('utf-8')
    if text.startswith('---\n') and '\n---\n' in text:
        text = text.split('\n---\n', 1)[1]
    text = re.sub(r'\[\[([^\]\n]+)\]\]', lambda m: m[1].split('|')[-1], text)
    text = re.sub(r'<!--[^\n]*-->', '', text)
    try:
        font = TTFont('Korean', path)
        pdfmetrics.registerFont(font)
    except Exception:
        return {'error': 'pdf_font_unavailable'}
    def drawable(s):
        return all(c.isspace() or font.face.charToGlyph.get(ord(c)) for c in s)
    # Math alphanumerics such as U+1D453 '𝑓' come from lecture PDFs; fall back to their NFKC form ('f') when the font lacks them.
    text = ''.join(c if drawable(c) or not drawable(alt := unicodedata.normalize('NFKC', c)) else alt for c in text)
    if not drawable(text):
        return {'error': 'pdf_glyph_unsupported'}
    def para(s, size=10):
        return Paragraph(escape(s), ParagraphStyle('body', fontName='Korean', fontSize=size, leading=size * 1.45, wordWrap='CJK', spaceAfter=4))
    story, table = [], []
    def flush():
        if table:
            cols = len(table[0])
            if cols <= 12 and all(len(row) == cols for row in table):
                story.append(LongTable([[para(c) for c in row] for row in table], colWidths=[460 / cols] * cols, repeatRows=1, splitInRow=1, style=TableStyle([('GRID', (0, 0), (-1, -1), .4, colors.grey), ('VALIGN', (0, 0), (-1, -1), 'TOP')])))
            else:
                story.extend(para(' | '.join(row)) for row in table)
            table.clear()
    for line in text.splitlines():
        image_match = re.fullmatch(r'!\[([^\]\n]*)\]\(([^\s)]+)\)', line.strip())
        if image_match and image_match[2] in (images or {}):
            flush()
            # The parent sends None for an asset it could not read; a broken PNG gets the same placeholder.
            try:
                raw = base64.b64decode(images[image_match[2]], validate=True)
                from PIL import Image as PILImage
                with PILImage.open(io.BytesIO(raw), formats=['PNG']) as check:
                    w, h = check.size
                    if w * h > MAX_PIXELS or len(raw) > PNG_LIMIT:
                        raise ValueError('image limit')
                    check.verify()
                with PILImage.open(io.BytesIO(raw), formats=['PNG']) as check:
                    check.load()
                scale = min(460 / w, 620 / h, 1)
                story.append(Image(io.BytesIO(raw), width=w * scale, height=h * scale))
            except Exception:
                story.append(para(f'[그림을 불러오지 못했습니다: {image_match[2].rsplit("/", 1)[-1]}]'))
            if image_match[1]:
                story.append(para(image_match[1]))
            continue
        if line.strip().startswith('|') and line.strip().endswith('|'):
            row = [s.strip() for s in re.split(r'(?<!\\)\|', line.strip()[1:-1])]
            if not all(re.fullmatch(r':?-+:?', c) for c in row):
                table.append(row)
            continue
        flush()
        if line.strip():
            heading = re.match(r'^(#{1,6})\s+(.*)', line)
            story.append(para(heading[2], 18 if len(heading[1]) == 1 else 14) if heading else para(line))
    flush()
    out = io.BytesIO()
    SimpleDocTemplate(out).build(story or [para(' ')])
    return out.getvalue()


class PageLimit(Exception):
    pass


def main():
    limit()
    op, ext, cmd, font = sys.argv[1:]
    data = sys.stdin.buffer.read(20 * 1024**2 + 1)
    try:
        if op == 'render' and ext == 'json':
            payload = json.loads(data)
            result = render(payload['markdown'].encode(), font, payload['images'])
        else:
            result = render(data, font) if op == 'render' else inspect(data, ext, op == 'extract', cmd)
    except PageLimit:
        result = {'error': 'pdf_page_limit'}
    except Exception:
        result = {'error': 'pdf_render_failed' if op == 'render' else 'content_mismatch'}
    sys.stdout.buffer.write(result if isinstance(result, bytes) else json.dumps(result, ensure_ascii=False).encode())


if __name__ == '__main__':
    main()
