import base64
import csv
import html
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


def macos_ocr(data):
    """(text, lowest line confidence) from the macOS text recogniser, or None where it is not available."""
    try:
        import objc
        import Vision
        from Foundation import NSData
    except ImportError:
        return None
    with objc.autorelease_pool():
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setRecognitionLanguages_(['ko-KR', 'en-US'])
        request.setUsesLanguageCorrection_(True)
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(NSData.dataWithBytes_length_(data, len(data)), None)
        ok, _ = handler.performRequests_error_([request], None)
        if not ok:
            return None
        lines = [found[0] for o in request.results() or [] if (found := o.topCandidates_(1))]
        return '\n'.join(str(c.string()) for c in lines), min((round(c.confidence() * 100) for c in lines), default=0)


def ocr(data, cmd):
    if (found := macos_ocr(data)) is not None:
        return found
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


ACCENT = '#036B3F'
TINT = '#EAF4EE'
MUTED = '#6B7280'
RULE = '#D5DDD8'
# Sub-question markers such as (a), (2) or ③ that start a new line in the PDF when a prompt runs them together.
SUB = re.compile(r'(?:^|(?<=\s))(?=(?:\((?:[a-h]|[1-9])\)|[①-⑨])\s)')
# A leading tag that repeats the number or points badge, such as [12점] or [4차 시험 · 2번 · 12점].
POINTS_TAG = re.compile(r'^\s*[\[【][^\]】\n]{0,40}?(?:\d+\s*(?:점|번|문항)|[Qq]\d+)[^\]】\n]{0,40}[\]】]\s*')
# Characters models borrow for a superscript Unicode lacks (there is no superscript q).
# Written as unicodedata.decomposition() would, so they take the superscript path.
LOOKALIKE = {'\u146b': '<super> 0071'}
# A second font for symbols the main font lacks (long arrows, angle brackets, n-ary operators), used when present.
SYMBOL_FONT = '/System/Library/Fonts/Apple Symbols.ttf'
QUESTION = re.compile(r'^##\s+(q\d{2})\s*$')
FIGURE = re.compile(r'!\[([^\]\n]*)\]\(([^\s)]+)\)')


class GlyphMissing(Exception):
    pass


def frontmatter(text):
    if not text.startswith('---\n') or '\n---\n' not in text:
        return None
    import yaml
    try:
        meta = yaml.safe_load(text[4:text.index('\n---\n')])
    except yaml.YAMLError:
        return None
    return meta if isinstance(meta, dict) else None


def notes_data(text):
    """A study note's frontmatter (title, created_at, source_refs), or None when the file is not one."""
    meta = frontmatter(text)
    ok = meta and str(meta.get('id', '')).startswith('note-') and isinstance(meta.get('title'), str) and isinstance(meta.get('source_refs', []), list)
    return meta if ok else None


def exam_data(text):
    """The exam in a file's YAML frontmatter, or None when the file is not a well-formed exam."""
    meta = frontmatter(text)
    ok = (isinstance(meta, dict) and str(meta.get('id', '')).startswith('exam-') and isinstance(meta.get('questions'), list) and meta['questions']
          and all(isinstance(q, dict) and isinstance(q.get('id'), str) and isinstance(q.get('prompt'), str) and isinstance(q.get('criteria'), list)
                  and all(isinstance(c, dict) and isinstance(c.get('points'), int) and isinstance(c.get('answer'), str) for c in q['criteria'])
                  for q in meta['questions']))
    return meta if ok else None


def split_prompt(prompt):
    """(points tag, stem, sub-questions): each sub-question starts on its own line."""
    tag = POINTS_TAG.match(prompt)
    prompt = prompt[tag.end():] if tag else prompt
    lines = [part.strip() for line in prompt.splitlines() for part in (SUB.split(line) if len(SUB.findall(prompt)) >= 2 else [line]) if part.strip()]
    subs = [i for i, line in enumerate(lines) if SUB.match(line)]
    if not subs:
        return lines, []
    return lines[:subs[0]], lines[subs[0]:]


def render(data, path, images=None, header=None):
    from datetime import datetime, timezone
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (Flowable, HRFlowable, Image, KeepTogether, LongTable, PageBreak, Paragraph,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)
    text = data.decode('utf-8')
    exam = exam_data(text)
    notes = None if exam else notes_data(text)
    if text.startswith('---\n') and '\n---\n' in text:
        text = text.split('\n---\n', 1)[1]
    text = re.sub(r'\[\[([^\]\n]+)\]\]', lambda m: m[1].split('|')[-1], text)
    text = re.sub(r'<!--[^\n]*-->', '', text)
    try:
        font = TTFont('Korean', path)
        pdfmetrics.registerFont(font)
    except Exception:
        return {'error': 'pdf_font_unavailable'}

    def drawable(c):
        return c.isspace() or bool(font.face.charToGlyph.get(ord(c)))

    try:
        symbols = TTFont('Symbols', SYMBOL_FONT)
        pdfmetrics.registerFont(symbols)
    except Exception:
        symbols = None

    def ink(s):
        """Paragraph markup for plain text. A glyph the font lacks becomes a real superscript or subscript
        (U+1D57 'ᵗ' -> <super>t</super>), a look-alike's intent (U+146B 'ᑫ' -> <super>q</super>), its NFKC form
        (U+1D453 '𝑓' -> 'f'), or the symbol font's glyph (U+27F6 '⟶'); with none of these, the PDF is refused."""
        out = []
        for c in s:
            if c == '\n':
                out.append('<br/>')
            elif drawable(c):
                out.append(escape(c))
            else:
                tag, _, code = (LOOKALIKE.get(c) or unicodedata.decomposition(c)).partition(' ')
                alt = unicodedata.normalize('NFKC', c)
                if tag in ('<super>', '<sub>') and len(code.split()) == 1 and drawable(base := chr(int(code, 16))):
                    out.append(f'{tag}{escape(base)}</{tag[1:]}')
                elif alt and all(drawable(a) for a in alt):
                    out.append(escape(alt))
                elif symbols and symbols.face.charToGlyph.get(ord(c)):
                    out.append(f'<font name="Symbols">{escape(c)}</font>')
                else:
                    raise GlyphMissing
        return ''.join(out)

    def unmark(s):
        # Undo Markdown's backslash escapes and entities (pipeline.esc writes both), as the web viewer does.
        return html.unescape(re.sub(r'\\([!-/:-@\[-`{-~])', r'\1', s))

    def style(size=10.5, leading=None, color='#1F2933', **kw):
        return ParagraphStyle('s', fontName='Korean', fontSize=size, leading=leading or size * 1.65, textColor=colors.HexColor(color), wordWrap='CJK', **kw)

    # The text column: A4 less 22 mm margins less the frame's 6 pt padding on each side.
    WIDTH = 166 * mm - 12
    BODY = style(spaceAfter=7)
    SMALL = style(8.5, color=MUTED, spaceAfter=2)

    def para(s, st=BODY):
        return Paragraph(ink(s), st)

    def figure(alt, url):
        out = []
        # The parent sends None for an asset it could not read; a broken PNG gets the same placeholder.
        try:
            raw = base64.b64decode(images[url], validate=True)
            from PIL import Image as PILImage
            with PILImage.open(io.BytesIO(raw), formats=['PNG']) as check:
                w, h = check.size
                if w * h > MAX_PIXELS or len(raw) > PNG_LIMIT:
                    raise ValueError('image limit')
                check.verify()
            with PILImage.open(io.BytesIO(raw), formats=['PNG']) as check:
                check.load()
            scale = min(150 * mm / w, 150 * mm / h, 1)
            out.append(Image(io.BytesIO(raw), width=w * scale, height=h * scale))
        except Exception:
            out.append(para(f'[그림을 불러오지 못했습니다: {url.rsplit("/", 1)[-1]}]', SMALL))
        if alt:
            out.append(para(alt, style(9, color=MUTED, alignment=TA_CENTER, spaceAfter=8)))
        return out

    class AnswerSpace(Flowable):
        """A ruled box to work the problem in by hand, e.g. with a stylus on a tablet."""
        def __init__(self, height):
            super().__init__()
            self.height = height

        def wrap(self, width, _):
            self.width = width
            return width, self.height

        def draw(self):
            c = self.canv
            c.setStrokeColor(colors.HexColor(RULE))
            c.setLineWidth(.6)
            c.roundRect(0, 0, self.width, self.height, 2 * mm)
            c.setFont('Korean', 7.5)
            c.setFillColor(colors.HexColor(MUTED))
            c.drawString(3 * mm, self.height - 5 * mm, '풀이')
            c.setDash(1, 2.5)
            c.setStrokeColor(colors.HexColor('#E3E8E5'))
            y = self.height - 14 * mm
            while y > 5 * mm:
                c.line(4 * mm, y, self.width - 4 * mm, y)
                y -= 9 * mm

    def footer(label):
        def draw(canvas, doc):
            canvas.saveState()
            canvas.setFont('Korean', 8)
            canvas.setFillColor(colors.HexColor(MUTED))
            canvas.drawCentredString(A4[0] / 2, 12 * mm, f'– {doc.page} –')
            if label:
                canvas.drawString(22 * mm, 12 * mm, label)
            canvas.restoreState()
        return draw


    def local_date(stamp):
        try:
            when = datetime.strptime(str(stamp), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).astimezone()
        except ValueError:
            return ''
        return f'{when.year}년 {when.month}월 {when.day}일'

    def round_label():
        n = (header or {}).get('round')
        return (header or {}).get('title') or (f'{n}회차 시험지' if n else ('샘플 시험지' if exam.get('record_type') == 'sample' else '시험지'))

    def markdown_story(source=None, themed=False):
        """Generic Markdown layout. themed (study notes) adds green section headings with a rule between sections,
        an accented table header, and > blockquotes as tinted callout boxes."""
        H = {1: style(18, 26, spaceBefore=4, spaceAfter=10), 2: style(14, 21, spaceBefore=10, spaceAfter=6), 3: style(12, 18, spaceBefore=8, spaceAfter=4)}
        if themed:
            H[2] = style(14, 21, color=ACCENT, spaceBefore=2, spaceAfter=5)
            H[3] = style(12, 18, color='#0F1F17', spaceBefore=6, spaceAfter=4)
        story, table, quote = [], [], []

        def flush():
            if table:
                cols = len(table[0])
                if cols <= 12 and all(len(row) == cols for row in table):
                    head = style(9.5, color=ACCENT) if themed else style(9.5)
                    rows = [[para(unmark(c), head if i == 0 else style(9.5)) for c in row] for i, row in enumerate(table)]
                    look = [('GRID', (0, 0), (-1, -1), .4, colors.HexColor(RULE)), ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(TINT)), ('VALIGN', (0, 0), (-1, -1), 'TOP')]
                    if themed:
                        look += [('LINEBELOW', (0, 0), (-1, 0), 1, colors.HexColor(ACCENT)), ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]
                    story.append(LongTable(rows, colWidths=[WIDTH / cols] * cols, repeatRows=1, splitInRow=1, style=TableStyle(look)))
                    story.append(Spacer(1, 4 * mm))
                else:
                    story.extend(para(unmark(' | '.join(row))) for row in table)
                table.clear()
            if quote:
                story.append(Table([[para(unmark('\n'.join(quote)), style(10.5, color="#0F1F17"))]], colWidths=[WIDTH],
                                   style=TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(TINT)), ('LINEBEFORE', (0, 0), (0, -1), 3, colors.HexColor(ACCENT)),
                                                     ('LEFTPADDING', (0, 0), (-1, -1), 4 * mm), ('RIGHTPADDING', (0, 0), (-1, -1), 4 * mm),
                                                     ('TOPPADDING', (0, 0), (-1, -1), 3 * mm), ('BOTTOMPADDING', (0, 0), (-1, -1), 3 * mm)])))
                story.append(Spacer(1, 4 * mm))
                quote.clear()

        for line in (text if source is None else source).splitlines():
            image = FIGURE.fullmatch(line.strip())
            if image and image[2] in (images or {}):
                flush()
                story.extend(figure(unmark(image[1]), image[2]))
                continue
            if line.strip().startswith('|') and line.strip().endswith('|'):
                row = [s.strip() for s in re.split(r'(?<!\\)\|', line.strip()[1:-1])]
                if not all(re.fullmatch(r':?-+:?', c) for c in row):
                    table.append(row)
                continue
            if themed and (q := re.match(r'^\s*>\s?(.*)', line)):
                if table:
                    flush()
                quote.append(q[1])
                continue
            flush()
            if not line.strip():
                continue
            heading = re.match(r'^(#{1,6})\s+(.*)', line)
            item = re.match(r'^\s*[-*]\s+(.*)', line)
            numbered = re.match(r'^\s*(\d{1,2})[.)]\s+(.*)', line)
            if heading:
                if themed and len(heading[1]) == 2 and story:
                    story.append(HRFlowable(width='100%', thickness=.6, color=colors.HexColor(RULE), spaceBefore=3 * mm, spaceAfter=4 * mm))
                story.append(para(unmark(heading[2]), H.get(len(heading[1]), H[3])))
            elif numbered and themed:
                story.append(Paragraph(f'{numbered[1]}.&nbsp;&nbsp;' + ink(unmark(numbered[2])), style(leftIndent=6 * mm, firstLineIndent=-4.5 * mm, spaceAfter=4)))
            elif item:
                story.append(Paragraph('•&nbsp;&nbsp;' + ink(unmark(item[1])), style(leftIndent=5 * mm, firstLineIndent=-3.5 * mm, spaceAfter=4)))
            else:
                story.append(para(unmark(line)))
        flush()
        return story

    def exam_story():
        questions = exam['questions']
        figures, notes, current = {}, [], None
        for line in text.splitlines():
            if q := QUESTION.match(line):
                current = q[1]
            elif (image := FIGURE.fullmatch(line.strip())) and image[2] in (images or {}):
                figures.setdefault(current, []).append((unmark(image[1]), image[2]))
            elif current is None and line.strip() and not line.startswith('#'):
                notes.append(unmark(line.strip()))
        total = sum(c['points'] for q in questions for c in q['criteria'])
        date = local_date(exam.get('created_at'))
        course = (header or {}).get('course') or str(exam.get('course', ''))
        story = [
            HRFlowable(width='100%', thickness=3, color=colors.HexColor(ACCENT), spaceAfter=7 * mm),
            para(course, style(20, 27, color='#0F1F17', spaceAfter=1 * mm)),
            para(' · '.join(x for x in (round_label(), date, f'{len(questions)}문항', f'{total}점 만점') if x), style(10, color=MUTED, spaceAfter=6 * mm)),
        ]
        label = style(9.5, color=ACCENT, alignment=TA_CENTER)
        story.append(Table([[para('이름', label), '', para('학번', label), '', para('점수', label), para(f'/ {total}', style(9.5, color=MUTED, alignment=TA_RIGHT))]],
                           colWidths=[16 * mm, 44 * mm, 16 * mm, 44 * mm, 16 * mm, 30 * mm], rowHeights=[12 * mm],
                           style=TableStyle([('BOX', (0, 0), (-1, -1), .8, colors.HexColor(ACCENT)), ('INNERGRID', (0, 0), (-1, -1), .4, colors.HexColor(RULE)),
                                             *[('BACKGROUND', (i, 0), (i, 0), colors.HexColor(TINT)) for i in (0, 2, 4)], ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')])))
        story += [Spacer(1, 4 * mm), para('※ 각 문항 아래 풀이 칸에 풀이 과정을 함께 쓰시오. 배점은 문항 오른쪽에 있습니다.', SMALL),
                  HRFlowable(width='100%', thickness=.6, color=colors.HexColor(RULE), spaceBefore=4 * mm, spaceAfter=7 * mm)]
        number = style(10.5, color='#FFFFFF', alignment=TA_CENTER)
        badge = style(9.5, color=ACCENT, alignment=TA_CENTER)
        stem_style = style(10.5, 18.5, spaceAfter=3 * mm)
        sub_style = style(10.5, 18.5, leftIndent=8 * mm, firstLineIndent=-6 * mm, spaceAfter=2.5 * mm)
        for n, q in enumerate(questions, 1):
            stem, subs = split_prompt(q['prompt'])
            points = sum(c['points'] for c in q['criteria'])
            head = Table([[para(f'Q{n}', number), '', para(f'{points}점', badge)]], colWidths=[12 * mm, None, 18 * mm], rowHeights=[8 * mm],
                         style=TableStyle([('BACKGROUND', (0, 0), (0, 0), colors.HexColor(ACCENT)), ('BACKGROUND', (2, 0), (2, 0), colors.HexColor(TINT)),
                                           ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
            block = [head, Spacer(1, 3.5 * mm), *[para(s, stem_style) for s in stem], *[para(s, sub_style) for s in subs]]
            story.append(KeepTogether(block))
            for alt, url in figures.get(q['id'], []):
                story.extend(figure(alt, url))
            story += [Spacer(1, 2 * mm), AnswerSpace(min(130, 48 + 24 * max(0, len(subs) - 1)) * mm)]
            if n < len(questions):
                story.append(HRFlowable(width='100%', thickness=.5, color=colors.HexColor(RULE), spaceBefore=8 * mm, spaceAfter=8 * mm))
        for alt, url in figures.get(None, []):
            story.extend(figure(alt, url))
        story += [PageBreak(), HRFlowable(width='100%', thickness=3, color=colors.HexColor(ACCENT), spaceAfter=6 * mm),
                  para('채점 기준 · 모범답안', style(16, 23, color='#0F1F17', spaceAfter=1 * mm)),
                  para(f'{course} · {round_label()} · 채점자용', style(9.5, color=MUTED, spaceAfter=6 * mm))]
        story.extend(para(note, SMALL) for note in notes)
        cell = style(9.5, 15.5)
        for n, q in enumerate(questions, 1):
            rows = [[para(c.get('id', ''), style(8.5, color=MUTED)), para(c['answer'], cell), para(f"{c['points']}점", style(9.5, color=ACCENT, alignment=TA_RIGHT))] for c in q['criteria']]
            block = [para(f"Q{n}  ·  {sum(c['points'] for c in q['criteria'])}점", style(11.5, 17, color=ACCENT, spaceBefore=5 * mm, spaceAfter=2 * mm)),
                     Table(rows, colWidths=[12 * mm, None, 14 * mm], style=TableStyle([('LINEBELOW', (0, 0), (-1, -1), .4, colors.HexColor(RULE)), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                                                                         ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))]
            refs = [r for r in q.get('source_refs') or [] if isinstance(r, dict)]
            if refs:
                block.append(Spacer(1, 2 * mm))
                block.extend(para(f"근거 · {r.get('locator', '')} — “{r.get('quote', '')}”", SMALL) for r in refs)
            story.append(KeepTogether(block))
        return story

    def notes_story():
        # The title, date and sources come from the frontmatter; the body's own title line and 근거 list are not repeated.
        body = re.sub(r'\A\s*#\s[^\n]*\n', '', text)
        body = body.split('\n## 근거', 1)[0]
        refs = [r for r in notes.get('source_refs') or [] if isinstance(r, dict)]
        course = (header or {}).get('course') or str(notes.get('course', ''))
        story = [
            HRFlowable(width='100%', thickness=3, color=colors.HexColor(ACCENT), spaceAfter=7 * mm),
            para(course, style(11, color=ACCENT, spaceAfter=1.5 * mm)),
            para(notes['title'], style(20, 28, color='#0F1F17', spaceAfter=1.5 * mm)),
            para(' · '.join(x for x in ('학습 자료', local_date(notes.get('created_at')), f'근거 {len(refs)}곳' if refs else '') if x), style(10, color=MUTED)),
            HRFlowable(width='100%', thickness=.6, color=colors.HexColor(RULE), spaceBefore=5 * mm, spaceAfter=6 * mm),
        ]
        story += markdown_story(body, themed=True)
        if refs:
            story += [HRFlowable(width='100%', thickness=.6, color=colors.HexColor(RULE), spaceBefore=4 * mm, spaceAfter=3 * mm), para('근거', style(9.5, color=MUTED, spaceAfter=2))]
            story += [para(f"{r.get('locator', '')} — “{r.get('quote', '')}”", SMALL) for r in refs]
        return story

    try:
        story = exam_story() if exam else notes_story() if notes else markdown_story()
    except GlyphMissing:
        return {'error': 'pdf_glyph_unsupported'}
    out = io.BytesIO()
    label = ' · '.join(x for x in ((header or {}).get('course'), round_label() if exam else '학습 자료') if x) if exam or notes else ''
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=22 * mm, bottomMargin=24 * mm)
    doc.build(story or [para(' ')], onFirstPage=footer(label), onLaterPages=footer(label))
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
            result = render(payload['markdown'].encode(), font, payload['images'], payload.get('header'))
        else:
            result = render(data, font) if op == 'render' else inspect(data, ext, op == 'extract', cmd)
    except PageLimit:
        result = {'error': 'pdf_page_limit'}
    except Exception:
        result = {'error': 'pdf_render_failed' if op == 'render' else 'content_mismatch'}
    sys.stdout.buffer.write(result if isinstance(result, bytes) else json.dumps(result, ensure_ascii=False).encode())


if __name__ == '__main__':
    main()
