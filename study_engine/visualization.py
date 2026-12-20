"""Optional graphics and bounded exam review, shared by exam/tutor/interview."""
import base64
import json
import re
import sys
import time

from . import backends, runner
from .core import Error, UUID, identifier, require
from .visual_child import PNG_LIMIT

ASSET = rf'assets/vis-{UUID}\.png'
IMAGE = re.compile(r'!\[([^\]\n]*)\]\(([^\s)]+)\)')


def render(s, stop, spec, deadline):
    raw = runner.invoke(s, stop, (sys.executable, '-I', str(runner.HERE / 'visual_child.py')),
                        json.dumps(spec, ensure_ascii=False).encode(), min(deadline, time.monotonic() + 15),
                        limits=(PNG_LIMIT, 64 * 1024), env={'MPLCONFIGDIR': str(s.runtime / 'matplotlib'), 'OPENBLAS_NUM_THREADS': '1'})
    if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise Error('visualization_failed')
    return raw


def make_images(p, specs, deadline):
    images, warnings = [], []
    for key, spec in specs[:4]:
        try:
            require(time.monotonic() < deadline - 2, 'visualization_timeout')
            png = render(p.s, p.worker.stop, spec, deadline - 1)
            images.append(dict(key=key, alt=spec['alt'], path=f'assets/{identifier("vis")}.png', png=png))
        except Error as exc:
            if exc.body['code'] == 'worker_interrupted':
                raise
            warnings.append('시각화를 생성하지 못했습니다. 그림이 필요한 조건은 본문을 확인하세요.')
    if len(specs) > 4:
        warnings.append('한 응답의 시각화는 최대 4개입니다. 나머지 그림은 생략했습니다.')
    return images, warnings


def publish(p, course, images):
    with p.worker.lock:
        for image in images:
            p.v.write(f'{course}/{image["path"]}', image['png'])


def markdown(image, course=None):
    # Course-relative paths are portable in Obsidian. Chat uses the API URL.
    path = f'/api/courses/{course}/files/{image["path"]}' if course else f'../../{image["path"]}'
    alt = re.sub(r'[\[\]\\\n\r]', ' ', image['alt'])
    return f'![{alt}]({path})'


def chat(p, course, text, specs, deadline):
    images, warnings = make_images(p, [(str(i), s) for i, s in enumerate(specs)], deadline)
    publish(p, course, images)
    return text + ''.join('\n\n' + markdown(i, course) for i in images) + ''.join('\n\n' + w for w in warnings)


def reviewed(result, by):
    require(set(result) == {'needs_revision', 'feedback'} and type(result['needs_revision']) is bool and isinstance(result['feedback'], str) and len(result['feedback']) <= 4000, 'runner_output_invalid')
    return result, by


def review(p, req, questions, images, deadline):
    """Internal automatic review. A manually selected examiner is unaffected."""
    name, _ = backends.active(p.s)
    if not backends.BACKENDS[name].supports_images or (name == 'hermes' and any(str(arg).endswith('inference_runner.py') for arg in p.s.command)):
        raise Error('visual_review_unavailable')
    payload = dict(questions=questions, images=[dict(question_id=i['key'], alt=i['alt'], png=base64.b64encode(i['png']).decode()) for i in images])
    request = dict(skill='visual_review', course=req['course'], record_type=req['record_type'])
    if name == 'direct':
        # One configured model, no routing: review with it once.
        return reviewed(*runner.execute(p.s, p.worker.stop, request, payload, deadline))
    primary = 'claude-sonnet'
    require(primary in p.s.choices, 'visual_review_unavailable')
    for choice in (primary, 'gpt-sol'):
        require(choice in p.s.choices, 'visual_review_unavailable')
        try:
            return reviewed(*runner.execute(p.s, p.worker.stop, request | dict(model=choice), payload, deadline))
        except Error as exc:
            if choice == primary and exc.body['code'] == 'model_unavailable':
                continue
            raise


def exam(p, req, questions, regenerate, validate, deadline):
    def draw(qs):
        return make_images(p, [(q['id'], q['visualization']) for q in qs if q.get('visualization')], deadline)
    images, warnings = draw(questions)
    status = 'not_requested'
    if images:
        status = 'skipped'
        try:
            # Leave time to publish the original exam when review times out.
            reviewed, by = review(p, req, questions, images, min(deadline - 8, time.monotonic() + 60))
            status = 'reviewed_fallback' if by and by['id'] == 'gpt-sol' else 'reviewed'
            if reviewed['needs_revision']:
                revised = regenerate(reviewed['feedback'])
                validate(revised)
                revised_images, revised_warnings = draw(revised)
                if revised_warnings or len(revised_images) != sum(bool(q.get('visualization')) for q in revised):
                    warnings.append('수정 그림 생성에 실패하여 원본을 유지했습니다. 수동 검수가 필요합니다.')
                    status = 'revision_failed'
                else:
                    questions, images = revised, revised_images
                    status = 'revised_once'
                    warnings.append('교차 검수 의견으로 1회 수정했습니다. 수정본은 추가 자동 검수 없이 제공됩니다.')
        except Error as exc:
            if exc.body['code'] == 'worker_interrupted':
                raise
            status = 'skipped'
            warnings.append('이미지 교차 검수를 완료하지 못했습니다. 시험지는 생성되었으며 수동 확인이 필요합니다.')
    publish(p, req['course'], images)
    return questions, images, warnings, status


def pdf_payload(vault, course, data, header=None):
    """Resolve only engine PNGs in this course, using Vault's no-symlink reads."""
    text = data.decode('utf-8')
    images = {}
    for _, url in IMAGE.findall(text):
        path = url.removeprefix('../../')
        if path == url:
            path = url.removeprefix(f'/api/courses/{course}/files/')
        if not re.fullmatch(ASSET, path):
            continue
        require(len(images) < 20 or url in images, 'pdf_image_limit')
        # None tells the media child to print a placeholder instead of failing the whole PDF.
        try:
            raw = vault.read(f'{course}/{path}')
        except Error:
            raw = b''
        valid = len(raw) <= PNG_LIMIT and raw.startswith(b'\x89PNG\r\n\x1a\n')
        images[url] = base64.b64encode(raw).decode() if valid else None
    payload = json.dumps(dict(markdown=text, images=images, header=header), ensure_ascii=False).encode()
    require(len(payload) <= 20 * 1024**2, 'pdf_image_limit')
    return payload
