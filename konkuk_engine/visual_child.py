"""Bounded graphics language interpreter; never exec/eval model-supplied Python.

Only explicit numeric/plot operations and static SVG primitives are exposed.
The child has no vault paths, credentials, import, file or network operations.
"""
import ast
import io
import json
import math
import operator
import os
import resource
import struct
import sys
import warnings
import xml.etree.ElementTree as ET

MAX_CODE = 24000
# Every PNG this renderer returns must also embed in the exam PDF (media_child.py).
PNG_LIMIT = 4 * 1024**2
MAX_PIXELS = 10_000_000


def restrict(font_files=()):
    """Deny Python I/O/process capabilities after trusted libraries have loaded.

This is defense in depth for the interpreter, not an arbitrary-Python sandbox.
Native parsers only receive the reconstructed, allowlisted SVG tree.
"""
    allowed = frozenset(os.path.realpath(p) for p in font_files)
    def audit(event, args):
        if event == 'open':
            path, mode, flags = args
            if isinstance(path, str) and os.path.realpath(path) in allowed and not (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
                return
            raise PermissionError('graphics file access denied')
        if event.startswith(('socket.', 'subprocess.', 'ctypes.', 'os.', 'shutil.')):
            raise PermissionError('graphics capability denied')
    sys.addaudithook(audit)


def limits():
    resource.setrlimit(resource.RLIMIT_CPU, (12, 13))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    if sys.platform == 'linux':
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))


# SVG is a small static drawing language: no URLs, CSS, entities, scripts, images,
# animation, foreignObject, use, filters, or references to local/remote resources.
SVG_ATTRS = {
    'svg': {'width', 'height', 'viewBox'},
    'g': {'fill', 'stroke', 'stroke-width'},
    'line': {'x1', 'y1', 'x2', 'y2'},
    'rect': {'x', 'y', 'width', 'height', 'rx', 'ry'},
    'circle': {'cx', 'cy', 'r'},
    'ellipse': {'cx', 'cy', 'rx', 'ry'},
    'polyline': {'points'}, 'polygon': {'points'}, 'path': {'d'},
    'text': {'x', 'y', 'font-size', 'text-anchor'},
}
STYLE = {'fill', 'stroke', 'stroke-width', 'opacity', 'stroke-dasharray', 'stroke-linecap', 'stroke-linejoin'}


def svg_tree(code):
    if len(code) > MAX_CODE or '<!' in code or '<?' in code:
        raise ValueError('svg rejected')
    root = ET.fromstring(code)
    count = 0
    def clean(node, depth=0):
        nonlocal count
        count += 1
        tag = node.tag.removeprefix('{http://www.w3.org/2000/svg}')
        if tag not in SVG_ATTRS or depth > 12 or count > 300:
            raise ValueError('svg element rejected')
        out = ET.Element(tag)
        for k, v in node.attrib.items():
            if k not in SVG_ATTRS[tag] | STYLE or len(v) > 6000:
                raise ValueError('svg attribute rejected')
            if any(x in v.lower() for x in ('url', ':', '&', '\\', '(', ')', '@')):
                raise ValueError('svg resource rejected')
            out.set(k, v)
        if node.text and node.text.strip():
            if tag != 'text' or len(node.text) > 500:
                raise ValueError('svg text rejected')
            out.text = node.text
        for child in node:
            out.append(clean(child, depth + 1))
        return out
    root = clean(root)
    if root.tag != 'svg':
        raise ValueError('svg root rejected')
    width, height = float(root.get('width', '800')), float(root.get('height', '500'))
    if not all(math.isfinite(n) and 100 <= n <= 1600 for n in (width, height)):
        raise ValueError('svg dimensions rejected')
    root.set('width', str(width)); root.set('height', str(height))
    root.set('xmlns', 'http://www.w3.org/2000/svg')
    return root, width, height


def svg_render(code):
    import pymupdf
    root, width, height = svg_tree(code)
    # PyMuPDF's built-in Korean font is memory-backed and works without host fonts.
    font = pymupdf.Font('korea')
    texts = []
    view = [float(x) for x in root.get('viewBox', f'0 0 {width} {height}').replace(',', ' ').split()]
    if len(view) != 4 or view[2] <= 0 or view[3] <= 0 or not all(math.isfinite(x) for x in view):
        raise ValueError('invalid viewBox')
    sx, sy = width / view[2], height / view[3]
    # Use matching aspect ratios to keep explicit text overlays aligned with SVG shapes.
    if abs(sx / sy - 1) > .001:
        raise ValueError('viewBox aspect ratio mismatch')
    def labels(parent, inherited='black'):
        fill = parent.get('fill', inherited)
        for node in list(parent):
            if node.tag == 'text':
                texts.append((node, node.get('fill', fill)))
                parent.remove(node)
            else:
                labels(node, fill)
    labels(root)
    raw = ET.tostring(root)
    import codecs
    codecs.lookup('raw_unicode_escape')
    restrict()
    with pymupdf.open(stream=raw, filetype='svg') as svg:
        pdf = svg.convert_to_pdf()
    with pymupdf.open(stream=pdf, filetype='pdf') as doc:
        page = doc[0]
        for node, fill in texts:
            x = (float(node.get('x', '0')) - view[0]) * sx
            y = (float(node.get('y', '0')) - view[1]) * sy
            size = float(node.get('font-size', '18')) * sx
            if not 4 <= size <= 100:
                raise ValueError('font size rejected')
            content = node.text or ''
            if not all(font.has_glyph(ord(c)) for c in content if not c.isspace()):
                raise ValueError('unsupported glyph')
            anchor = node.get('text-anchor', 'start')
            if anchor not in ('start', 'middle', 'end'):
                raise ValueError('invalid anchor')
            x -= font.text_length(content, fontsize=size) * {'start': 0, 'middle': .5, 'end': 1}[anchor]
            color = pymupdf.utils.getColor(fill) if not fill.startswith('#') else tuple(int(fill[i:i+2], 16) / 255 for i in (1, 3, 5))
            writer = pymupdf.TextWriter(page.rect)
            writer.append((x, y), content, font=font, fontsize=size)
            writer.write_text(page, color=color)
        # 2x, reduced so the largest page (1600x1600) stays within MAX_PIXELS after rounding up.
        zoom = min(2, math.sqrt(MAX_PIXELS / ((page.rect.width + 1) * (page.rect.height + 1))))
        return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes('png')


NP_NAMES = {'linspace', 'array', 'sin', 'cos', 'tan', 'exp', 'log', 'log10', 'sqrt', 'abs', 'maximum', 'minimum', 'clip'}
PLOT_NAMES = {'plot', 'scatter', 'bar', 'arrow', 'annotate', 'text', 'set_title', 'set_xlabel', 'set_ylabel', 'set_xlim', 'set_ylim', 'set_aspect', 'grid', 'legend', 'axhline', 'axvline', 'fill_between'}
KWARGS = {'color', 'label', 'linewidth', 'linestyle', 'marker', 's', 'width', 'head_width', 'head_length', 'length_includes_head', 'fontsize', 'ha', 'va', 'xy', 'xytext', 'arrowprops', 'alpha', 'loc', 'xerr', 'yerr', 'bottom', 'align'}
BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def python_tree(code):
    if len(code) > MAX_CODE:
        raise ValueError('code too large')
    tree = ast.parse(code)
    if len(list(ast.walk(tree))) > 1500:
        raise ValueError('code too complex')
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.Assign, ast.Expr, ast.Name, ast.Load, ast.Store, ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.BinOp, ast.UnaryOp, ast.UAdd, ast.USub, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Call, ast.Attribute, ast.keyword)):
            raise ValueError('Python syntax not allowed')
        if isinstance(node, ast.Name) and (node.id.startswith('_') or len(node.id) > 40):
            raise ValueError('name rejected')
        if isinstance(node, ast.Attribute) and not (isinstance(node.value, ast.Name) and ((node.value.id == 'np' and node.attr in NP_NAMES | {'pi', 'e'}) or (node.value.id == 'ax' and node.attr in PLOT_NAMES))):
            raise ValueError('attribute rejected')
        if isinstance(node, ast.Call) and not isinstance(node.func, ast.Attribute):
            raise ValueError('call rejected')
        if isinstance(node, ast.keyword) and node.arg not in KWARGS:
            raise ValueError('keyword rejected')
        if isinstance(node, ast.Assign) and (len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name) or node.targets[0].id in ('np', 'ax')):
            raise ValueError('assignment rejected')
    return tree


def python_render(code):
    tree = python_tree(code)
    import numpy as np
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import font_manager
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    # All paths originate in trusted local configuration, never in model output.
    fonts = list(font_manager.findSystemFonts())
    for path in fonts:
        if any(x in path.lower() for x in ('applegothic', 'arial unicode', 'nanumgothic', 'notosanscjk')):
            font_manager.fontManager.addfont(path)
    families = {f.name for f in font_manager.fontManager.ttflist}
    korean = next((f for f in ('AppleGothic', 'Arial Unicode MS', 'NanumGothic', 'Noto Sans CJK KR') if f in families), None)
    if not korean:
        raise ValueError('Korean font unavailable')
    matplotlib.rcParams.update({'font.family': [korean, 'DejaVu Sans'], 'axes.unicode_minus': False, 'text.usetex': False, 'mathtext.fontset': 'dejavusans'})
    fig = Figure(figsize=(8, 5), dpi=200, layout='constrained')
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    fig.canvas.draw()
    fig.savefig(io.BytesIO(), format='png')
    fonts += [f.fname for f in font_manager.fontManager.ttflist]
    restrict(fonts)
    variables = {}
    def bounded(value):
        if isinstance(value, np.ndarray):
            if value.size > 10000 or value.dtype.kind not in 'biuf' or not np.all(np.isfinite(value)):
                raise ValueError('array limit')
        elif isinstance(value, (float, int)) and (not math.isfinite(value) or abs(value) > 1e8):
            raise ValueError('number limit')
        elif isinstance(value, str) and len(value) > 500:
            raise ValueError('string limit')
        return value
    def val(n):
        if isinstance(n, ast.Constant):
            return bounded(n.value)
        if isinstance(n, ast.Name):
            return variables[n.id]
        if isinstance(n, (ast.List, ast.Tuple)):
            return [val(x) for x in n.elts]
        if isinstance(n, ast.Dict):
            d = {val(k): val(v) for k, v in zip(n.keys, n.values)}
            if not set(d) <= {'arrowstyle', 'color', 'lw', 'linewidth', 'shrinkA', 'shrinkB', 'connectionstyle'}:
                raise ValueError('dictionary rejected')
            return d
        if isinstance(n, ast.UnaryOp):
            return bounded((-1 if isinstance(n.op, ast.USub) else 1) * val(n.operand))
        if isinstance(n, ast.BinOp):
            a, b = val(n.left), val(n.right)
            if not isinstance(a, (int, float, np.ndarray)) or not isinstance(b, (int, float, np.ndarray)):
                raise ValueError('numeric operands required')
            if math.prod(np.broadcast_shapes(np.shape(a), np.shape(b))) > 10000:
                raise ValueError('broadcast limit')
            if isinstance(n.op, ast.Pow) and (not isinstance(b, (int, float)) or abs(b) > 20):
                raise ValueError('exponent limit')
            return bounded(BIN[type(n.op)](a, b))
        if isinstance(n, ast.Attribute) and n.value.id == 'np' and n.attr in ('pi', 'e'):
            return getattr(np, n.attr)
        if isinstance(n, ast.Call):
            owner, name = n.func.value.id, n.func.attr
            args, kw = [val(x) for x in n.args], {k.arg: val(k.value) for k in n.keywords}
            if owner == 'np':
                if name not in NP_NAMES or (name == 'linspace' and (len(args) != 3 or type(args[2]) is not int or not 2 <= args[2] <= 10000)):
                    raise ValueError('numpy call rejected')
                def elements(value):
                    return sum(elements(x) for x in value) if isinstance(value, list) else value.size if isinstance(value, np.ndarray) else 1
                if sum(elements(x) for x in args) > 10000:
                    raise ValueError('allocation limit')
                if name in {'maximum', 'minimum', 'clip'} and math.prod(np.broadcast_shapes(*(np.shape(x) for x in args))) > 10000:
                    raise ValueError('broadcast limit')
                return bounded(getattr(np, name)(*args, **kw))
            if name not in PLOT_NAMES:
                raise ValueError('plot call rejected')
            getattr(ax, name)(*args, **kw)
            return None
        raise ValueError('expression rejected')
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            variables[stmt.targets[0].id] = val(stmt.value)
        else:
            val(stmt.value)
    out = io.BytesIO()
    with warnings.catch_warnings():
        warnings.filterwarnings('error', message='Glyph .* missing from font')
        fig.savefig(out, format='png', dpi=200)
    return out.getvalue()


def main():
    limits()
    try:
        data = json.loads(sys.stdin.buffer.read(100000))
        code = data['code']
        if not isinstance(code, str):
            raise ValueError('code required')
        result = {'svg': svg_render, 'python': python_render}[data['language']](code)
        width, height = struct.unpack('>II', result[16:24])
        if len(result) > PNG_LIMIT or width * height > MAX_PIXELS:
            raise ValueError('image too large')
        sys.stdout.buffer.write(result)
    except Exception as exc:
        code = 'visualization_dependency_unavailable' if isinstance(exc, ModuleNotFoundError) else 'visualization_rejected'
        sys.stdout.write(json.dumps({'error': code}))


if __name__ == '__main__':
    main()
