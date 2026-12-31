import json
import logging
import os
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import backends
from .core import MODEL_UNAVAILABLE_EXIT, Error, require, strict_json


def invoke(s, stop, argv, data, deadline, *, limits=(256 * 1024, 64 * 1024), env=None):
    with tempfile.TemporaryDirectory(dir=s.runtime, prefix='process-') as wd:
        base = {'PATH': os.defpath, 'LANG': 'C.UTF-8', 'PYTHONUTF8': '1', 'TMPDIR': wd}
        base.update(env or {})
        try:
            p = subprocess.Popen(argv, cwd=wd, env=base, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True, start_new_session=True)
        except OSError:
            raise Error('runner_failed') from None
        out = [bytearray(), bytearray()]
        try:
            with selectors.DefaultSelector() as selector:
                for handle, key, action in ((p.stdin, -1, selectors.EVENT_WRITE), (p.stdout, 0, selectors.EVENT_READ), (p.stderr, 1, selectors.EVENT_READ)):
                    os.set_blocking(handle.fileno(), False)
                    selector.register(handle, action, key)
                cursor = 0
                while selector.get_map() or p.poll() is None:
                    require(not stop.is_set(), 'worker_interrupted')
                    left = deadline - time.monotonic()
                    require(left > 0, 'execution_timeout')
                    for key, _ in selector.select(min(.05, left)):
                        f, i = key.fileobj, key.data
                        try:
                            if i == -1:
                                cursor += os.write(f.fileno(), data[cursor:cursor + 65536])
                                done = cursor == len(data)
                            else:
                                chunk = os.read(f.fileno(), min(65536, limits[i] - len(out[i]) + 1))
                                out[i].extend(chunk)
                                require(len(out[i]) <= limits[i], 'runner_output_limit')
                                done = not chunk
                        except BlockingIOError:
                            continue
                        except BrokenPipeError:
                            done = True
                        if done:
                            selector.unregister(f)
                            f.close()
            if p.returncode != 0:
                logging.getLogger(__name__).error('child %s exited %s: %r', Path(argv[1] if len(argv) > 1 else argv[0]).name, p.returncode, out[1][-2000:].decode('utf-8', 'replace').strip())
                raise Error('model_unavailable' if p.returncode == MODEL_UNAVAILABLE_EXIT else 'runner_failed')
            return bytes(out[0])
        finally:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    break
                except PermissionError:
                    # macOS can report EPERM when the remaining group member is a zombie.
                    # Check/reap the child; if still live, try its exact PID.
                    if p.poll() is None:
                        p.send_signal(sig)
                if sig == signal.SIGTERM:
                    time.sleep(.05)
            p.wait()
            for f in (p.stdin, p.stdout, p.stderr):
                f.close()


HERE = Path(__file__).resolve().parent


def attempts(s, skill, override=None):
    """The (choice, reasoning) pairs to try in order. An override is tried alone; [] means the runner's own default."""
    # Summaries follow the tutor's route unless TASK_MODELS names their own.
    route = s.routes.get(skill) or (s.routes.get('tutor') if skill == 'memory' else None)
    reasoning = route.reasoning if route else ('medium' if skill == 'visual_review' else None)
    if override:
        return [(s.choices[override], reasoning)]
    if route is None:
        return []
    return [(s.choices[c], reasoning) for c in (route.choice, route.fallback) if c]


def flags(choice, reasoning):
    return ['--provider', choice.provider, '--model', choice.model] + (['--reasoning', reasoning] if reasoning else [])


def execute(s, stop, request, input_data, deadline, llm=None):
    """Run one skill and return (output, answered_by). answered_by names the routed model that answered, or None.

    llm is (backend name, UserConfig); by default the stored settings are read for every call."""
    skill = request['skill']
    data = json.dumps(dict(protocol_version=1, skill=skill, course='' if skill in ('interviewer', 'connection_test') else request['course'], record_type=request['record_type'], prompt=request.get('prompt', ''), input=input_data), ensure_ascii=False).encode()
    require(len(data) <= (24 * 1024**2 if skill == 'visual_review' else 1024**2), 'input_too_large')
    name, config = llm or backends.active(s)
    backend = backends.BACKENDS[name]
    argv, env = backend.command(s, config)
    plan = attempts(s, skill, request.get('model')) if backend.routes else []
    if not plan:
        return reply(invoke(s, stop, argv, data, deadline, env=env), skill), None
    for i, (choice, reasoning) in enumerate(plan):
        try:
            raw = invoke(s, stop, (*argv, *flags(choice, reasoning)), data, deadline, env=env)
        except Error as exc:
            # Only an automatic route has a second entry, so an explicit pick fails here.
            if exc.body['code'] == 'model_unavailable' and i + 1 < len(plan):
                continue
            raise
        answered = dict(id=choice.id, label=choice.label, reasoning=reasoning, fallback_from=plan[0][0].id if i else None)
        return reply(raw, skill), answered


def reply(raw, skill):
    try:
        result = strict_json(raw.decode('utf-8'))
        require(set(result) == {'protocol_version', 'skill', 'output'} and type(result['protocol_version']) is int and result['protocol_version'] == 1 and result['skill'] == skill and isinstance(result['output'], dict), 'runner_output_invalid')
        return result['output']
    except (ValueError, TypeError, KeyError, RecursionError):
        raise Error('runner_output_invalid', dict(problems=[dict(at='', why='not_protocol_json')]), rejected=raw.decode('utf-8', 'replace')) from None


def media(s, stop, op, ext, data, deadline):
    cmd = s.tesseract or shutil.which('tesseract') or ''
    raw = invoke(s, stop, (sys.executable, str(HERE / 'media_child.py'), op, ext, cmd, s.font or ''), data, deadline, limits=(8 * 1024**2, 64 * 1024))
    if op == 'render' and raw.startswith(b'%PDF-'):
        return raw
    response = strict_json(raw)
    if 'error' in response:
        raise Error(response['error'], {'content_mismatch': 415, 'pdf_font_unavailable': 503}.get(response['error'], 422))
    return response
