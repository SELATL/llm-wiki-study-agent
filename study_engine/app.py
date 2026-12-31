import ipaddress
import logging
import math
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import Response, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, UploadFile
from starlette.exceptions import HTTPException

from . import avatar, backends, runner, user_config
from .core import COURSE, GUIDE_MAX, MEDIA, MAX, MODEL_SKILLS, RECORDS, ROLES, UUID, Error, Settings, Vault, check_guide, course_path, identifier, match, require, strict_json, to_utf8
from . import memory, planner
from .pipeline import Pipeline
from .worker import CHAT_SKILLS, Worker

SKILLS = {'examiner': ('lecture_ids',), 'notes': ('lecture_ids',), 'grader': ('exam_id', 'submission_id'), 'wiki_curator': ('feedback_id',), 'tutor': ()}


class BodyLimit:
    def __init__(self, app, limit):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope['path']
        cap = self.limit + 65536 if path == '/api/uploads' else 65536
        if path == '/api/courses' or path.endswith('/exam-guide'):
            # Room for a full-length guide even when every character is sent as a \uXXXX surrogate pair.
            cap += 12 * GUIDE_MAX
        code, status = ('upload_too_large', 413) if path == '/api/uploads' else ('invalid_request', 400)
        if path == '/api/settings/avatar' and scope['method'] == 'POST':
            cap, code, status = avatar.FORM_LIMIT, 'avatar_too_large', 413
        headers = dict(scope['headers'])
        size = 0
        length = headers.get(b'content-length', b'0')
        if not length.isdigit() or len(length) > 20 or int(length) > cap:
            return await JSONResponse({'error': Error(code).body}, status)(scope, receive, send)

        async def bounded():
            nonlocal size
            chunk = await receive()
            size += len(chunk.get('body', b''))
            require(size <= cap, code, status)
            return chunk

        await self.app(scope, bounded, send)


def trusted_host(host):
    # DNS rebinding needs a hostname the attacker controls. IP literals, loopback names and Tailscale MagicDNS names cannot be rebound.
    name = host.rpartition(':')[0] if re.fullmatch(r'.*:\d+', host) else host
    name = name.removeprefix('[').removesuffix(']').lower()
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name in ('localhost', 'testserver') or name.endswith('.ts.net')


class RequestOrigin:
    """Rejects rebound hosts, and writes from another site unless CORS_ORIGINS lists it.

    The Vite proxy keeps the browser's Host header, so a page's own writes carry an Origin that matches Host."""

    def __init__(self, app, origins):
        self.app, self.origins = app, origins

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http':
            headers = Headers(scope=scope)
            host, origin = headers.get('host', ''), headers.get('origin')
            if not trusted_host(host):
                return await JSONResponse({'error': Error('invalid_request').body}, 400)(scope, receive, send)
            if scope['method'] not in ('GET', 'HEAD', 'OPTIONS') and origin is not None and origin not in self.origins and origin.partition('://')[2].lower() != host.lower():
                return await JSONResponse({'error': Error('forbidden_origin').body}, 403)(scope, receive, send)
        await self.app(scope, receive, send)


def request_job(data, choices):
    require(isinstance(data, dict))
    skill = data.get('skill', data.get('mode'))
    require(isinstance(skill, str) and skill in SKILLS and all(data.get(k, skill) == skill for k in ('mode', 'skill')))
    keys = {'course', 'record_type', 'skill', 'mode'} | set(SKILLS[skill])
    if skill != 'wiki_curator':
        keys |= {'prompt', 'attachment_paths'}
    if skill in MODEL_SKILLS:
        keys.add('model')
    if skill in CHAT_SKILLS:
        keys.add('chat_id')
    require(set(data) <= keys and match(COURSE, data.get('course')) and data.get('record_type') in RECORDS)
    req = dict(skill=skill, course=data['course'], record_type=data['record_type'])
    if 'model' in data:
        require(isinstance(data['model'], str) and data['model'] in choices, 'unknown_model', 400)
        req['model'] = data['model']
    if 'prompt' in data or skill == 'tutor':
        p = data.get('prompt')
        require(isinstance(p, str) and p.strip() and len(p) <= 2000)
        req['prompt'] = p
    paths = data.get('attachment_paths', [])
    require(isinstance(paths, list) and len(paths) <= 10 and all(isinstance(p, str) for p in paths))
    require(len(set(paths)) == len(paths))
    resolved = {}
    for p in paths:
        prefix, record, asset, ext = course_path(p)
        allowed = {'examiner': ('lec',), 'notes': ('lec',), 'grader': ('exam', 'sub'), 'tutor': ('lec', 'exam', 'sub', 'fb')}[skill]
        require(prefix in allowed and (record is None or record == req['record_type']), 'invalid_path', 400)
        resolved.setdefault(prefix, []).append(asset)
    if skill in ('examiner', 'notes'):
        ids = data.get('lecture_ids', resolved.get('lec'))
        require(isinstance(ids, list) and 1 <= len(ids) <= 10 and all(match(rf'lec-{UUID}', i) for i in ids) and len(set(ids)) == len(ids))
        require(not paths or resolved['lec'] == ids)
        req['lecture_ids'] = ids
    if skill in ('grader', 'wiki_curator'):
        fields = {'exam_id': 'exam', 'submission_id': 'sub', 'feedback_id': 'fb'}
        for field in SKILLS[skill]:
            prefix = fields[field]
            values = resolved.get(prefix, [])
            require(len(values) <= 1)
            value = data.get(field, values[0] if values else None)
            require(match(rf'{prefix}-{UUID}', value) and (not values or values == [value]))
            req[field] = value
    req['attachment_paths'] = paths
    if 'chat_id' in data:
        require(data['chat_id'] == 'new' or match(rf'chat-{UUID}', data['chat_id']))
        req['chat_id'] = data['chat_id']
    return req


def create_app(settings=None):
    settings_error = False
    if settings is None:
        try:
            settings = Settings.from_env()
        except (Error, ValueError, TypeError) as exc:
            logging.getLogger(__name__).error('invalid settings, serving 503: %s', exc)
            settings, settings_error = Settings(), True
    vault = Vault(settings.vault)
    photo = avatar.Avatar(settings.runtime)
    env_vault = settings.vault
    pipeline = Pipeline(settings, vault)
    worker = Worker(settings, pipeline.execute, pipeline.recover)
    pipeline.worker = worker
    worker.schedule = lambda: planner.schedule(pipeline)
    ready = False

    def refresh():
        """Mark the app ready when settings and the current vault check out, starting the worker once."""
        nonlocal ready
        try:
            require(not settings_error and settings.runner_mode in ('fixture', 'live') and 0 < settings.upload_limit <= MAX and settings.queue_size > 0 and all(math.isfinite(x) and x > 0 for x in (settings.timeout, settings.queue_timeout)), 'service_unavailable', 503)
            if settings.runner_mode == 'live':
                require(settings.command and all(isinstance(x, str) and x and '\x00' not in x for x in settings.command) and os.path.isabs(settings.command[0]) and os.access(settings.command[0], os.X_OK), 'service_unavailable', 503)
            vault.registry()
            if not (worker.thread and worker.thread.is_alive()):
                worker.start()
            ready = True
        except (Error, ValueError, OSError, sqlite3.Error):
            ready = False

    def use_vault(path):
        vault.root = settings.vault = path

    @asynccontextmanager
    async def lifespan(_):
        nonlocal ready
        stored, _ = user_config.load(settings.runtime)
        if stored and stored.vault_path:
            if user_config.usable(check := user_config.validate_vault(stored.vault_path, settings.runtime)):
                use_vault(Path(check['path']))
            else:
                logging.getLogger(__name__).warning('stored vault_path is not an initialized, writable vault; using VAULT_PATH')
        refresh()
        try:
            yield
        finally:
            ready = False
            await run_in_threadpool(worker.close)

    app = FastAPI(title=os.environ.get('APP_NAME') or 'Study Agent OS', lifespan=lifespan)
    app.state.worker = worker
    app.add_middleware(BodyLimit, limit=settings.upload_limit)
    origins = settings.origins if isinstance(settings.origins, list) and all(isinstance(o, str) and re.fullmatch(r'https?://[^/*\s]+', o) for o in settings.origins) else []
    if origins:
        from starlette.middleware.cors import CORSMiddleware
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=['GET', 'POST', 'PATCH', 'PUT', 'DELETE'], allow_headers=['Content-Type'], expose_headers=['Location'])
    app.add_middleware(RequestOrigin, origins=origins)

    @app.exception_handler(Error)
    async def problem(_, err):
        return JSONResponse({'error': err.body}, status_code=err.status)

    @app.exception_handler(HTTPException)
    async def http_problem(_, err):
        return await problem(_, Error('file_not_found' if err.status_code == 404 else 'invalid_request', err.status_code))

    @app.exception_handler(sqlite3.Error)
    async def database_problem(request, _):
        return await problem(request, Error('service_unavailable', 503))

    def check():
        require(ready and worker.thread.is_alive(), 'service_unavailable', 503)

    def course_exists(course):
        require(match(COURSE, course), 'invalid_path', 400)
        require(course in vault.registry(), 'course_not_found', 404)

    @app.get('/health')
    def health():
        check()
        vault.registry()
        with worker.db() as db:
            db.execute('SELECT 1 FROM jobs LIMIT 1')
        # live means a real model answers, whichever backend (RUNNER_MODE alone, or a backend saved in user_config).
        return {'status': 'ok', 'runner_mode': 'fixture' if backends.active(settings)[0] == 'fixture' else 'live'}

    @app.get('/api/courses')
    def courses():
        check()
        return {'courses': [c._asdict() for c in vault.registry().values()]}

    async def json_body(request):
        require(request.headers.get('content-type', '').split(';')[0].strip().lower() == 'application/json', 'invalid_request', 400)
        try:
            return strict_json((await request.body()).decode('utf-8'))
        except (ValueError, RecursionError):
            raise Error('invalid_request', 400) from None

    def add_course(title, course_id, guide):
        with worker.lock:
            return vault.add_course(title, course_id, guide)._asdict()

    @app.post('/api/courses', status_code=201)
    async def create_course(request: Request):
        check()
        data = await json_body(request)
        require(isinstance(data, dict) and 'display_name' in data and set(data) <= {'display_name', 'course_id', 'exam_guide'})
        title = data['display_name']
        require(isinstance(title, str) and title.strip() and len(title.strip()) <= 120 and title.isprintable())
        guide = check_guide(data.get('exam_guide', ''))
        require('course_id' not in data or match(COURSE, data['course_id']), 'invalid_path', 400)
        return await run_in_threadpool(add_course, title.strip(), data.get('course_id'), guide)

    def set_archived(course_id, archived):
        with worker.lock:
            return vault.set_archived(course_id, archived)._asdict()

    @app.patch('/api/courses/{course_id}')
    async def update_course(course_id: str, request: Request):
        check()
        require(match(COURSE, course_id), 'invalid_path', 400)
        data = await json_body(request)
        require(isinstance(data, dict) and set(data) == {'archived'} and type(data['archived']) is bool)
        return await run_in_threadpool(set_archived, course_id, data['archived'])

    def read_guide(course_id):
        course_exists(course_id)
        return {'content': vault.exam_guide(course_id)}

    def save_guide(course_id, content):
        course_exists(course_id)
        with worker.lock:
            vault.save_guide(course_id, content)
        return {'content': content}

    @app.get('/api/courses/{course_id}/exam-guide')
    def get_exam_guide(course_id: str):
        check()
        return read_guide(course_id)

    @app.put('/api/courses/{course_id}/exam-guide')
    async def put_exam_guide(course_id: str, request: Request):
        check()
        require(match(COURSE, course_id), 'invalid_path', 400)
        data = await json_body(request)
        require(isinstance(data, dict) and set(data) == {'content'})
        return await run_in_threadpool(save_guide, course_id, check_guide(data['content']))

    def save(data, fields):
        course, record, kind, name, ext = fields
        runner.media(settings, worker.stop, 'validate', ext, data, time.monotonic() + min(30, settings.timeout))
        prefix = 'lec' if kind == 'lecture' else 'sub'
        id_ = identifier(prefix)
        path = f'{ROLES[prefix]}/{record}/{id_}.{ext}'
        with worker.lock:
            pipeline.recover()
            # Original names live in runtime state, never in the vault. A row whose file write then fails matches no listed file.
            with worker.db() as db:
                db.execute('INSERT INTO upload_names VALUES (?,?,?)', (course, id_, name))
            vault.write(f'{course}/{path}', data)
        return dict(id=id_, course=course, record_type=record, kind=kind, original_name=name, path=path, media_type=MEDIA[ext], size_bytes=len(data))

    @app.post('/api/uploads', status_code=201)
    async def upload(request: Request):
        check()
        require(request.headers.get('content-type', '').lower().startswith('multipart/form-data;'), 'unsupported_media', 415)
        # Starlette spools multipart files; set TMPDIR before launching the app.
        async with request.form(max_files=1, max_fields=3, max_part_size=4096) as form:
            expected = {'course', 'record_type', 'kind', 'file'}
            require(set(form) == expected and len(form.multi_items()) == 4)
            course, record, kind, file = (form[k] for k in ('course', 'record_type', 'kind', 'file'))
            require(record in RECORDS and kind in ('lecture', 'submission') and isinstance(file, UploadFile))
            await run_in_threadpool(course_exists, course)
            name = re.split(r'[/\\]', file.filename or '')[-1]
            require(0 < len(name) <= 255 and all(c.isprintable() for c in name), 'invalid_request', 400)
            ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
            ext = 'jpg' if ext == 'jpeg' else ext
            require(ext in MEDIA, 'unsupported_media', 415)
            mime = (file.content_type or '').split(';')[0].lower().strip()
            # Browsers and OSes disagree on text/image MIME names; the extension decides the type, MIME only has to be a plausible alias.
            aliases = {'jpg': {'image/jpg'}, 'txt': {'text/plain', 'text/markdown'}, 'md': {'text/plain', 'text/markdown'}}
            require(mime in {MEDIA[ext], 'application/octet-stream'} | aliases.get(ext, set()), 'content_mismatch', 415)
            data = await file.read(settings.upload_limit + 1)
            if ext in ('txt', 'md'):
                data = await run_in_threadpool(to_utf8, data)
            require(len(data) <= settings.upload_limit, 'upload_too_large', 413)
            return await run_in_threadpool(save, data, (course, record, kind, name, ext))

    def enqueue(req):
        course = req['course']
        course_exists(course)
        with worker.lock:
            pipeline.recover()
            for path in req['attachment_paths']:
                prefix, record, asset, _ = course_path(path)
                found, _ = vault.find(course, record, asset, prefix)
                require(found == path, 'invalid_path', 400)
            for i in req.get('lecture_ids', []):
                vault.find(course, req['record_type'], i, 'lec')
            for field, prefix in (('exam_id', 'exam'), ('submission_id', 'sub'), ('feedback_id', 'fb')):
                if field in req:
                    vault.find(course, req['record_type'], req[field], prefix)
        return worker.submit(req)

    @app.post('/api/jobs', status_code=202)
    async def jobs(request: Request):
        check()
        job = await run_in_threadpool(enqueue, request_job(await json_body(request), backends.choices(settings)))
        return JSONResponse(job, status_code=202, headers={'Location': f"/api/jobs/{job['job_id']}"})

    @app.get('/api/models')
    def models():
        check()
        choices = backends.choices(settings)
        defaults = {skill: dict(choice=r.choice, label=choices[r.choice].label, reasoning=r.reasoning, fallback=r.fallback) for skill, r in settings.routes.items()} if choices else {}
        return dict(choices=[c._asdict() for c in choices.values()], defaults=defaults)

    def settings_body():
        stored, error = user_config.load(settings.runtime)
        config = stored or user_config.UserConfig()
        backend = backends.effective(settings, stored)
        try:
            vault.registry()
            vault_ready = True
        except Error:
            vault_ready = False
        d = config.llm.direct
        branding = config.branding
        env_workspace = os.environ.get('DASHBOARD_NAME') or os.environ.get('UNIVERSITY_NAME') or None
        return dict(
            **photo.profile(),
            needs_setup=not vault_ready or backend == 'fixture',
            config_error=error,
            sources=dict(llm='user_config' if config.llm.backend else 'env',
                         vault='user_config' if config.vault_path and Path(config.vault_path) == vault.root else 'env',
                         branding='user_config' if branding.app_name or branding.workspace_name else 'env'),
            branding=dict(app_name=branding.app_name or os.environ.get('APP_NAME') or 'Study Agent OS', workspace_name=branding.workspace_name or env_workspace),
            llm=dict(backend=backend,
                     direct=dict(provider=d.provider, base_url=d.base_url, model=d.model, has_api_key=bool(d.api_key), api_key_masked=user_config.mask(d.api_key)),
                     claude_cli=config.llm.claude_cli.model_dump(), codex_cli=config.llm.codex_cli.model_dump()),
            detected=backends.detected(settings),
            vault=dict(path=str(vault.root), ready=vault_ready, workspace_default=str(user_config.WORKSPACE)))

    @app.get('/api/settings')
    def get_settings():
        return settings_body()

    @app.post('/api/settings/avatar')
    async def upload_avatar(request: Request):
        require(request.headers.get('content-type', '').split(';')[0].strip().lower() == 'multipart/form-data',
                'invalid_avatar', 400)
        try:
            async with request.form(max_files=1, max_fields=0) as form:
                file = form.get('file')
                require(isinstance(file, UploadFile), 'invalid_avatar', 400)
                data = await file.read(avatar.LIMIT + 1)
                require(len(data) <= avatar.LIMIT, 'avatar_too_large', 413)
                mime = file.content_type
        except (HTTPException, ValueError) as exc:
            raise Error('invalid_avatar', 400) from exc
        return await run_in_threadpool(photo.update, (data, mime))

    @app.get('/api/settings/avatar')
    def get_avatar():
        data, mime = photo.read()
        return Response(data, media_type=mime, headers={
            'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
        })

    @app.delete('/api/settings/avatar')
    def delete_avatar():
        return photo.update()

    def busy():
        """A vault switch must not strand a job or a pending wiki write in the old vault."""
        if not (settings.runtime / 'jobs.sqlite3').exists():
            return False
        with worker.db() as db:
            try:
                intents = db.execute('SELECT count(*) FROM intents').fetchone()[0]
                jobs = db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0] if ready else 0
            except sqlite3.OperationalError:
                return False
        return bool(intents or jobs)

    def update_settings(data):
        # One writer at a time, so concurrent saves cannot drop each other's fields.
        with worker.lock:
            config = user_config.merge(user_config.load(settings.runtime)[0], data)
            target = None
            if 'vault_path' in data:
                if config.vault_path:
                    check = user_config.validate_vault(config.vault_path, settings.runtime)
                    require(check['error'] is None and check['is_dir'] and check['writable'], 'vault_invalid')
                    require(check['initialized'], 'vault_not_initialized')
                    config = config.model_copy(update=dict(vault_path=check['path']))
                target = Path(config.vault_path) if config.vault_path else env_vault
            switch = target is not None and target != vault.root
            if switch:
                if ready:
                    pipeline.recover()
                require(not busy(), 'settings_busy', 409)
            user_config.save(settings.runtime, config)
            if switch:
                use_vault(target)
            if switch or (target is not None and not ready):
                refresh()
        return settings_body()

    @app.put('/api/settings')
    async def put_settings(request: Request):
        return await run_in_threadpool(update_settings, await json_body(request))

    TEST_HINTS = {
        'model_unavailable': '모델을 쓸 수 없습니다. 크레딧·로그인 상태와 모델 이름을 확인하세요.',
        'runner_failed': '연결하지 못했습니다. API 키, 게이트웨이 주소, Claude·Codex 설치와 로그인 상태를 확인하세요.',
        'runner_output_invalid': '응답은 왔지만 형식이 맞지 않습니다. 다른 모델을 골라 보세요.',
        'execution_timeout': '30초 안에 응답이 없습니다. 네트워크나 모델 상태를 확인하세요.',
        'not_configured': '선택한 방법에 필요한 설정이 비어 있습니다. API 키, 모델 이름, Claude·Codex 설치를 확인하세요.',
    }

    def test_llm(data):
        require(isinstance(data, dict) and set(data) <= {'llm'})
        stored, _ = user_config.load(settings.runtime)
        config = user_config.merge(stored, {'llm': data['llm']} if 'llm' in data else {})
        backend = backends.effective(settings, config)
        started = time.monotonic()
        try:
            require(backend != 'fixture' and (backend != 'hermes' or backends.hermes_ok(settings)), 'not_configured')
            settings.runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
            out, _ = runner.execute(settings, worker.stop, dict(skill='connection_test', course='', record_type='sample'), {}, started + 30, llm=(backend, config))
            require(out.get('ok') is True, 'runner_output_invalid')
        except Error as exc:
            code = exc.body['code'] if exc.body['code'] in TEST_HINTS else 'runner_failed'
            return dict(ok=False, backend=backend, error=code, message=TEST_HINTS[code])
        return dict(ok=True, backend=backend, latency_ms=round((time.monotonic() - started) * 1000))

    @app.post('/api/settings/test-llm')
    async def post_test_llm(request: Request):
        return await run_in_threadpool(test_llm, await json_body(request))

    @app.post('/api/settings/vault/validate')
    async def validate_vault(request: Request):
        data = await json_body(request)
        require(isinstance(data, dict) and set(data) == {'path'})
        return await run_in_threadpool(user_config.validate_vault, data['path'], settings.runtime)

    def init_vault(path):
        with worker.lock:
            return user_config.init_vault(path, settings.runtime)

    @app.post('/api/settings/vault/init')
    async def post_init_vault(request: Request):
        data = await json_body(request)
        require(isinstance(data, dict) and (set(data) == {'path'} or (set(data) == {'use_workspace_default'} and data['use_workspace_default'] is True)))
        return await run_in_threadpool(init_vault, data['path'] if 'path' in data else str(user_config.WORKSPACE))

    @app.get('/api/jobs/{job_id}')
    def job(job_id: str):
        check()
        require(match(rf'job-{UUID}', job_id), 'invalid_path', 400)
        return worker.get(job_id)

    @app.get('/api/courses/{course}/chats')
    def chats(course: str):
        check()
        course_exists(course)
        return {'chats': worker.chats(course)}

    @app.get('/api/courses/{course}/chats/{chat_id}')
    def chat(course: str, chat_id: str):
        check()
        course_exists(course)
        require(match(rf'chat-{UUID}', chat_id), 'invalid_path', 400)
        return worker.chat(course, chat_id)

    @app.delete('/api/courses/{course}/chats/{chat_id}', status_code=204)
    def delete_chat(course: str, chat_id: str):
        check()
        course_exists(course)
        require(match(rf'chat-{UUID}', chat_id), 'invalid_path', 400)
        memory.forget(pipeline, course, chat_id)

    @app.get('/api/courses/{course}/files/{path:path}')
    def files(course: str, path: str, request: Request):
        check()
        course_exists(course)
        _, _, _, ext = course_path(path)
        q = request.query_params.multi_items()
        require((ext in ('md', 'pdf') and q in ([], [('format', 'pdf')])) or (ext == 'png' and path.startswith('assets/') and not q), 'invalid_path', 400)
        with worker.lock:
            pipeline.recover()
            data = vault.read(f'{course}/{path}')
            header = None
            if ext == 'md' and q and path.startswith('02_Exams/'):
                # The PDF header names the course and the round the dashboard shows (nth live exam, or a recall's title).
                stem = path.rsplit('/', 1)[-1].removesuffix('.md')
                exam = next((e for e, _ in pipeline.listed(course, 'exam') if e['id'] == stem and e['record_type'] == 'live'), None)
                header = dict(course=vault.registry()[course].title) | (pipeline.name(course, exam) if exam else {})
            elif ext == 'md' and q and path.startswith(f"{ROLES['note']}/"):
                header = dict(course=vault.registry()[course].title)
        if ext == 'md' and q:
            from .visualization import pdf_payload
            data = pdf_payload(vault, course, data, header)
            data = runner.media(settings, worker.stop, 'render', 'json', data, time.monotonic() + min(30, settings.timeout))
            ext = 'pdf'
        return Response(data, media_type=MEDIA[ext], headers={'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/courses/{course}/exams')
    def exam_list(course: str):
        check()
        course_exists(course)
        with worker.lock:
            pipeline.recover()
            return pipeline.exams(course)

    @app.get('/api/courses/{course}/sources')
    def source_list(course: str):
        check()
        course_exists(course)
        with worker.lock:
            pipeline.recover()
            return pipeline.sources(course)

    @app.get('/api/courses/{course}/wiki')
    def wiki(course: str):
        check()
        course_exists(course)
        with worker.lock:
            pipeline.recover()
            return pipeline.stats(course, pipeline.snapshot(course))

    @app.patch('/api/courses/{course}/wiki/{issue_id}')
    async def prioritize(course: str, issue_id: str, request: Request):
        check()
        course_exists(course)
        require(match(r'[a-z0-9][a-z0-9_-]{0,63}', issue_id), 'invalid_path', 400)
        data = await json_body(request)
        require(isinstance(data, dict) and set(data) == {'record_type', 'priority'} and data['record_type'] in RECORDS and data['priority'] in ('high', 'medium', 'low'))
        return await run_in_threadpool(pipeline.prioritize, course, data['record_type'], issue_id, data['priority'])

    @app.get('/api/courses/{course}/planner')
    def get_planner(course: str):
        check()
        course_exists(course)
        return planner.view(pipeline, course)

    @app.put('/api/courses/{course}/planner')
    async def put_planner(course: str, request: Request):
        check()
        course_exists(course)
        data = await json_body(request)
        require(isinstance(data, dict) and set(data) == {'weeks'} and type(data['weeks']) is int and 1 <= data['weeks'] <= 99)
        return await run_in_threadpool(planner.set_weeks, pipeline, course, data['weeks'])

    @app.patch('/api/courses/{course}/planner/{week}')
    async def patch_planner(course: str, week: str, request: Request):
        check()
        course_exists(course)
        require(match(r'[1-9][0-9]?', week), 'planner_week_not_found', 404)
        data = await json_body(request)
        require(isinstance(data, dict) and data and set(data) <= {'progress', 'difficulty', 'studied_on', 'status'})
        return await run_in_threadpool(planner.set_week, pipeline, course, int(week), data)

    @app.get('/api/recalls')
    def recalls():
        check()
        return planner.inbox(pipeline)

    @app.post('/api/recalls/read')
    async def read_recalls(request: Request):
        check()
        data = await json_body(request)
        require(isinstance(data, dict) and set(data) == {'exam_ids'} and isinstance(data['exam_ids'], list) and all(match(rf'exam-{UUID}', i) for i in data['exam_ids']))
        return await run_in_threadpool(planner.mark_read, pipeline, data['exam_ids'])

    from . import interview

    def interview_read(course, read, *args):
        check()
        course_exists(course)
        with worker.lock:
            pipeline.recover()
            return read(vault, course, *args)

    @app.get('/api/courses/{course}/interviews')
    def interviews(course: str):
        return interview_read(course, interview.listing)

    @app.get('/api/courses/{course}/interviews/{sid}')
    def interview_detail(course: str, sid: str):
        return interview_read(course, interview.load, sid)[2]

    @app.get('/api/courses/{course}/interview-weaknesses')
    def interview_wiki(course: str):
        return interview_read(course, interview.wiki)[2]

    async def post_interview(course, request, sid=None):
        check()
        course_exists(course)
        data = await run_in_threadpool(interview.submit, pipeline, course, await json_body(request), sid)
        return JSONResponse(data, status_code=202, headers={'Location': f"/api/jobs/{data['job']['job_id']}"})

    @app.post('/api/courses/{course}/interviews', status_code=202)
    async def start_interview(course: str, request: Request):
        return await post_interview(course, request)

    @app.post('/api/courses/{course}/interviews/{sid}/turns', status_code=202)
    async def turn_interview(course: str, sid: str, request: Request):
        return await post_interview(course, request, sid)

    return app


app = create_app()
