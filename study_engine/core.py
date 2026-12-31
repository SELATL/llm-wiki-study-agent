import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

import yaml

ROOT = Path(__file__).resolve().parent.parent
VAULT = ROOT / 'vault'
KINDS = ('unknowns', 'misconceptions', 'recurring_mistakes')
RECORDS = ('sample', 'live')
COURSE = r'[A-Za-z0-9][A-Za-z0-9_-]{0,47}'
UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
MEDIA = dict(pdf='application/pdf', jpg='image/jpeg', png='image/png', txt='text/plain', md='text/markdown')
ROLES = dict(lec='01_Lectures', exam='02_Exams', sub='03_Submissions', fb='04_Feedback', note='07_Notes')
MAX = 20 * 1024**2
REGISTRY = '00_System/courses.yml'
GUIDE_FILE = 'exam_guide.md'
GUIDE_MAX = 20000
HEADINGS = dict(unknowns='미이해·무응답', misconceptions='오개념', recurring_mistakes='반복 실수 및 후보')


class Course(NamedTuple):
    id: str
    title: str
    archived: bool = False


# Skills that call a model. A route keyed by any other name is a config error.
MODEL_SKILLS = ('examiner', 'grader', 'tutor', 'interviewer', 'notes', 'memory')
REASONING = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra')
# hermes_runner exits with this when the provider reports exhausted credit, quota or a rate limit (HTTP 402/429).
MODEL_UNAVAILABLE_EXIT = 3
CHOICE_ID = r'[a-z0-9][a-z0-9_-]{0,31}'
# Provider and model names become argv values, so none may start with '-'.
MODEL_NAME = r'[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}'


class ModelChoice(NamedTuple):
    id: str
    label: str
    provider: str
    model: str


class Route(NamedTuple):
    choice: str
    reasoning: str | None = None
    fallback: str | None = None


def parse_models(choices_raw, routes_raw):
    """Parse MODEL_CHOICES and TASK_MODELS. Raises ValueError naming the bad entry."""
    def check(ok, message):
        if not ok:
            raise ValueError(message)

    try:
        rows, table = strict_json(choices_raw), strict_json(routes_raw)
    except ValueError:
        raise ValueError('MODEL_CHOICES and TASK_MODELS must be JSON') from None
    check(isinstance(rows, list), 'MODEL_CHOICES must be a JSON array')
    choices = {}
    for row in rows:
        check(isinstance(row, dict) and set(row) == set(ModelChoice._fields), 'each MODEL_CHOICES entry needs exactly id, label, provider, model')
        check(match(CHOICE_ID, row['id']) and row['id'] not in choices, f'MODEL_CHOICES id {row["id"]!r} is invalid or repeated')
        check(isinstance(row['label'], str) and 0 < len(row['label'].strip()) <= 40 and row['label'].isprintable(), f'MODEL_CHOICES {row["id"]}: label must be 1-40 printable characters')
        check(match(MODEL_NAME, row['provider']) and match(MODEL_NAME, row['model']), f'MODEL_CHOICES {row["id"]}: provider and model must match {MODEL_NAME}')
        choices[row['id']] = ModelChoice(**row)
    check(isinstance(table, dict), 'TASK_MODELS must be a JSON object')
    routes = {}
    for skill, spec in table.items():
        check(skill in MODEL_SKILLS, f'TASK_MODELS: unknown skill {skill!r}, expected one of {", ".join(MODEL_SKILLS)}')
        check(isinstance(spec, dict) and 'choice' in spec and set(spec) <= set(Route._fields), f'TASK_MODELS.{skill} needs choice and may add reasoning, fallback')
        route = Route(**spec)
        check(isinstance(route.choice, str) and route.choice in choices, f'TASK_MODELS.{skill}.choice {route.choice!r} is not a MODEL_CHOICES id')
        check(route.reasoning is None or route.reasoning in REASONING, f'TASK_MODELS.{skill}.reasoning must be one of {", ".join(REASONING)}')
        check(route.fallback is None or (isinstance(route.fallback, str) and route.fallback in choices and route.fallback != route.choice), f'TASK_MODELS.{skill}.fallback must be another MODEL_CHOICES id')
        routes[skill] = route
    return choices, routes


class Error(Exception):
    """details reaches the API caller; rejected (the model output that broke a rule) stays server-side for diagnosis."""
    def __init__(self, code, status=422, details=None, rejected=None):
        self.status = status
        self.body = dict(code=code, message=code.replace('_', ' '), details=details or {})
        self.rejected = rejected
        super().__init__(code)


def now(timestamp=None):
    return (datetime.now(UTC) if timestamp is None else datetime.fromtimestamp(timestamp, UTC)).strftime('%Y-%m-%dT%H:%M:%SZ')


def identifier(prefix):
    return f'{prefix}-{uuid4()}'


def match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def require(condition, code='validation_error', status=422):
    if not condition:
        raise Error(code, status)


def pairs(items):
    d = {}
    for k, v in items:
        if not isinstance(k, str) or k in d:
            raise ValueError('invalid key')
        d[k] = v
    return d


def reject(_):
    raise ValueError('invalid constant')


def to_utf8(data):
    # Korean TXT/MD often arrive as CP949; store them as UTF-8 so every reader sees one encoding.
    try:
        data.decode('utf-8')
        return data
    except UnicodeDecodeError:
        pass
    try:
        return data.decode('cp949').encode('utf-8')
    except UnicodeDecodeError:
        return data


def strict_json(source):
    return json.loads(source, object_pairs_hook=pairs, parse_constant=reject, parse_float=lambda _: reject(_))


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return pairs((self.construct_object(k, deep=deep), self.construct_object(v, deep=deep)) for k, v in node.value)

    def compose_node(self, parent, index):
        event = self.peek_event()
        if getattr(event, 'anchor', None) or getattr(event, 'tag', None) or len(self.states) > 32:
            raise ValueError('invalid YAML')
        return super().compose_node(parent, index)


Loader.yaml_implicit_resolvers = {k: [(tag, rx) for tag, rx in v if tag != 'tag:yaml.org,2002:timestamp'] for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()}


def load_yaml(data):
    if len(data) > 1024**2:
        raise ValueError('YAML too large')
    return yaml.load(data, Loader=Loader)


def split_note(data):
    start, sep, tail = data.decode('utf-8').partition('\n---\n')
    if not sep or not start.startswith('---\n'):
        raise ValueError('missing frontmatter')
    return load_yaml(start[4:]), tail


def note(meta, body):
    return ('---\n' + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + '---\n' + body).encode()


def parse_courses(data):
    try:
        data = load_yaml(data)
        require(set(data) == {'schema_version', 'courses'} and type(data['schema_version']) is int and data['schema_version'] == 1 and isinstance(data['courses'], list))
        courses = {}
        for c in data['courses']:
            require(set(c) in ({'id', 'title'}, {'id', 'title', 'archived'}) and match(COURSE, c['id']) and c['id'] not in courses and isinstance(c['title'], str) and 0 < len(c['title']) <= 120 and c['title'].strip() and type(c.get('archived', False)) is bool)
            courses[c['id']] = Course(c['id'], c['title'], c.get('archived', False))
        return dict(sorted(courses.items()))
    except (Error, ValueError, yaml.YAMLError, TypeError, KeyError, AttributeError, RecursionError):
        raise Error('service_unavailable', 503) from None


def dump_courses(courses):
    rows = [dict(id=c.id, title=c.title) | (dict(archived=True) if c.archived else {}) for c in courses.values()]
    return yaml.safe_dump(dict(schema_version=1, courses=rows), allow_unicode=True, sort_keys=False).encode()


def check_guide(text):
    require(isinstance(text, str) and len(text) <= GUIDE_MAX and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]', text))
    return text


def new_course_id(title, names):
    prefix = f"{max((int(m[1]) for n in names if (m := re.match(r'([0-9]{2,3})_', n))), default=0) + 1:02d}"
    slug = '_'.join(re.findall(r'[A-Za-z0-9]+', title))[:47 - len(prefix)].strip('_') or 'Course'
    return f'{prefix}_{slug}'


def skeleton(course):
    links = f'[[{course.id}/COURSE|과목 안내]] · [[00_System/weakness_log|전역 약점 로그]]'
    empty = '## 샘플 · 가상 기록\n\n등록된 항목 없음.\n\n## 실기록\n\n등록된 항목 없음.'
    files = {f'05_Wiki/{k}.md': note(dict(schema_version=1, course=course.id, kind=k, issues=[]), f'\n# {h}\n\n{links}\n\n<!-- engine:begin -->\n{empty}\n<!-- engine:end -->\n') for k, h in HEADINGS.items()}
    index = '\n'.join(f'- [[{course.id}/05_Wiki/{k}|{h}]]' for k, h in HEADINGS.items())
    files['COURSE.md'] = f'# {course.title}\n\n이 페이지는 과목 위키의 인덱스다.\n\n## 위키 분류\n\n{index}\n'.encode()
    return [(folder, None) for folder in (*ROLES.values(), '05_Wiki')] + list(files.items())


def course_path(path):
    if not isinstance(path, str) or any(c in path for c in ('\\', '%', '\x00')):
        raise Error('invalid_path', 400)
    if path in {f'05_Wiki/{k}.md' for k in KINDS}:
        return 'wiki', None, None, 'md'
    if match(rf'assets/vis-{UUID}\.png', path):
        return 'visualization', None, None, 'png'
    for prefix, folder in ROLES.items():
        exts = 'pdf|jpg|png|txt|md' if prefix in ('lec', 'sub') else 'md'
        m = re.fullmatch(rf'{folder}/(sample|live)/({prefix}-{UUID})\.({exts})', path)
        if m:
            return prefix, *m.groups()
    raise Error('invalid_path', 400)


@dataclass
class Settings:
    vault: Path = VAULT
    runtime: Path = ROOT / '.runtime'
    runner_mode: str = 'fixture'
    command: tuple = ()
    queue_size: int = 16
    queue_timeout: float = 360
    timeout: float = 300
    upload_limit: int = MAX
    font: str | None = None
    tesseract: str | None = None
    origins: list = field(default_factory=list)
    # Selectable models by choice id, and the automatic route per skill (see parse_models).
    choices: dict = field(default_factory=dict)
    routes: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls):
        vault = Path(os.environ.get('VAULT_PATH', str(VAULT)))
        runtime = Path(os.environ.get('RUNTIME_DIR', str(ROOT / '.runtime')))
        require(runtime in (ROOT / '.runtime', Path('/data/runtime')), 'service_unavailable', 503)
        require(vault.is_absolute() and len(vault.parts) > 1 and '..' not in vault.parts
                and vault != runtime and runtime not in vault.parents and vault not in runtime.parents,
                'service_unavailable', 503)
        require(os.environ.get('JOB_WORKERS', '1') == '1', 'service_unavailable', 503)
        choices, routes = parse_models(os.environ.get('MODEL_CHOICES', '[]'), os.environ.get('TASK_MODELS', '{}'))
        return cls(vault, runtime, os.environ.get('RUNNER_MODE', 'fixture'), tuple(strict_json(os.environ.get('HERMES_CMD', '[]'))), int(os.environ.get('JOB_QUEUE_SIZE', '16')), float(os.environ.get('JOB_QUEUE_TIMEOUT_S', '360')), float(os.environ.get('JOB_TIMEOUT_S', '300')), int(os.environ.get('UPLOAD_LIMIT_BYTES', str(MAX))), os.environ.get('PDF_FONT_PATH'), os.environ.get('TESSERACT_CMD'), strict_json(os.environ.get('CORS_ORIGINS', '[]')), choices, routes)


D_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class Vault:
    def __init__(self, root):
        self.root = root

    @staticmethod
    def _directory(fd, part):
        if part not in os.listdir(fd):
            raise FileNotFoundError
        return os.open(part, D_FLAGS, dir_fd=fd)

    @contextmanager
    def parent(self, path, create=False):
        parts = path.split('/')
        require(all(match(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', p) for p in parts), 'invalid_path', 400)
        fd = os.open('/', D_FLAGS)
        try:
            for part in self.root.parts[1:]:
                nxt = self._directory(fd, part)
                os.close(fd)
                fd = nxt
            for part in parts[:-1]:
                if create and (part == 'assets' or part in RECORDS or (part in ('06_Interviews', '08_Chats', ROLES['note']) and parts[1:3] in ([part, 'sample'], [part, 'live']))) and part not in os.listdir(fd):
                    try:
                        os.mkdir(part, dir_fd=fd)
                    except FileExistsError:
                        pass
                nxt = self._directory(fd, part)
                os.close(fd)
                fd = nxt
            yield fd, parts[-1]
        except FileNotFoundError:
            raise Error('file_not_found', 404) from None
        except OSError:
            raise Error('invalid_path', 400) from None
        finally:
            os.close(fd)

    @staticmethod
    @contextmanager
    def _open(fd, name):
        if name not in os.listdir(fd):
            raise FileNotFoundError
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(handle, 'rb') as f:
            s = os.fstat(f.fileno())
            require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size <= MAX, 'invalid_path', 400)
            yield f, s

    @staticmethod
    def _read(fd, name):
        with Vault._open(fd, name) as (f, _):
            data = f.read(MAX + 1)
            require(len(data) <= MAX, 'invalid_path', 400)
            return data

    def read(self, path):
        with self.parent(path) as (fd, target):
            return self._read(fd, target)

    def stat(self, path):
        # Same safety checks as read, without reading the body.
        with self.parent(path) as (fd, target), self._open(fd, target) as (_, s):
            return s

    def names(self, path):
        with self.parent(path) as (fd, target):
            d = self._directory(fd, target)
            try:
                return os.listdir(d)
            finally:
                os.close(d)

    def read_publication(self, path, temporary, expected, *, finish=False):
        # Only recovery of a new file can accept the reserved second name.
        conflict = 'wiki_recovery_conflict'
        require(match(rf'\.engine-job-{UUID}-[0-9]+', temporary), conflict, 503)
        with self.parent(path) as (fd, target):
            names = os.listdir(fd)
            if target not in names:
                raise FileNotFoundError
            try:
                handle = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(handle, 'rb') as f:
                    def stamp(s):
                        return (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)

                    def named(name):
                        return stamp(os.stat(name, dir_fd=fd, follow_symlinks=False))

                    info = os.fstat(f.fileno())
                    before = stamp(info)
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink in (1, 2) and info.st_size <= MAX, conflict, 503)
                    paired = info.st_nlink == 2
                    if paired:
                        require(temporary in names and named(temporary) == before, conflict, 503)
                    data = f.read(MAX + 1)
                    require(len(data) <= MAX and hashlib.sha256(data).hexdigest() == expected
                            and named(target) == stamp(os.fstat(f.fileno())) == before
                            and (not paired or named(temporary) == before), conflict, 503)
                    if finish and paired:
                        os.unlink(temporary, dir_fd=fd)
            except FileNotFoundError:
                raise Error(conflict, 503) from None
            if finish:
                # Also covers interruption after unlink but before directory sync.
                os.fsync(fd)
            return data

    def write(self, path, data, *, previous=None, temporary=None):
        with self.parent(path, create=previous is None) as (fd, target):
            temp = temporary or f'.engine-{uuid4()}'
            if temporary:
                try:
                    os.unlink(temp, dir_fd=fd)
                except FileNotFoundError:
                    pass
            handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=fd)
            try:
                with os.fdopen(handle, 'wb') as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                if previous is None:
                    os.link(temp, target, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                    os.unlink(temp, dir_fd=fd)
                else:
                    require(self._read(fd, target) == previous, 'wiki_recovery_conflict', 503)
                    os.replace(temp, target, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
            finally:
                try:
                    os.unlink(temp, dir_fd=fd)
                except FileNotFoundError:
                    pass

    def remove(self, path, expected):
        # Only the exact content the caller read, so an edit made meanwhile survives.
        with self.parent(path) as (fd, target):
            require(self._read(fd, target) == expected, 'wiki_recovery_conflict', 503)
            os.unlink(target, dir_fd=fd)
            os.fsync(fd)

    def courses(self):
        try:
            raw = self.read(REGISTRY)
        except Error:
            raise Error('service_unavailable', 503) from None
        return raw, parse_courses(raw)

    def registry(self):
        return self.courses()[1]

    def set_archived(self, course_id, archived):
        # Caller holds the worker lock; only courses.yml changes, never course files.
        raw, courses = self.courses()
        require(course_id in courses, 'course_not_found', 404)
        course = courses[course_id]._replace(archived=archived)
        if course != courses[course_id]:
            self.write(REGISTRY, dump_courses(courses | {course_id: course}), previous=raw)
        return course

    def exam_guide(self, course):
        try:
            data = self.read(f'{course}/{GUIDE_FILE}')
        except Error as exc:
            if exc.status != 404:
                raise
            return ''
        try:
            return check_guide(data.decode('utf-8'))
        except (UnicodeDecodeError, Error):
            raise Error('exam_guide_invalid', 422) from None

    def save_guide(self, course, text):
        # Caller holds the worker lock. Compare-and-swap so a hand edit in Obsidian mid-request is not overwritten silently.
        path, data = f'{course}/{GUIDE_FILE}', text.encode()
        try:
            current = self.read(path)
        except Error as exc:
            if exc.status != 404:
                raise
            current = None
        if current != data:
            self.write(path, data, previous=current)

    def add_course(self, title, course_id=None, guide=''):
        # Caller holds the worker lock. A crash between rename and registration leaves an unregistered folder that later requests report as course_exists.
        raw, courses = self.courses()
        with self.parent(REGISTRY.split('/')[0]) as (fd, _):
            names = [*courses, *os.listdir(fd)]
            course = Course(course_id or new_course_id(title, names), title)
            require(course.id.lower() not in {n.lower() for n in names}, 'course_exists', 409)
            temp, entries = f'.engine-course-{uuid4()}', skeleton(course) + ([(GUIDE_FILE, guide.encode())] if guide.strip() else [])
            try:
                self._build(fd, temp, entries)
            except OSError:
                self._remove(fd, temp, entries)
                raise Error('service_unavailable', 503) from None
            try:
                os.rename(temp, course.id, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
            except OSError:
                self._remove(fd, temp, entries)
                raise Error('course_exists', 409) from None
            try:
                self.write(REGISTRY, dump_courses(courses | {course.id: course}), previous=raw)
            except BaseException:
                self._remove(fd, course.id, entries)
                raise
        return course

    @staticmethod
    @contextmanager
    def _at(fd, parts):
        fds = [fd]
        try:
            for part in parts:
                fds.append(os.open(part, D_FLAGS, dir_fd=fds[-1]))
            yield fds[-1]
        finally:
            for d in fds[1:]:
                os.close(d)

    def _build(self, fd, name, entries):
        os.mkdir(name, 0o755, dir_fd=fd)
        for rel, data in entries:
            *parents, leaf = rel.split('/')
            with self._at(fd, [name, *parents]) as d:
                if data is None:
                    os.mkdir(leaf, 0o755, dir_fd=d)
                else:
                    with os.fdopen(os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=d), 'wb') as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                os.fsync(d)

    def _remove(self, fd, name, entries):
        # Only entries this request created; rmdir keeps any folder someone else filled meanwhile.
        for rel, data in reversed(entries):
            *parents, leaf = rel.split('/')
            with suppress(OSError), self._at(fd, [name, *parents]) as d:
                (os.rmdir if data is None else os.unlink)(leaf, dir_fd=d)
        with suppress(OSError):
            os.rmdir(name, dir_fd=fd)

    def find(self, course, record, asset_id, prefix):
        require(match(rf'{prefix}-{UUID}', asset_id))
        base = f'{ROLES[prefix]}/{record}/{asset_id}'
        candidates = []
        for ext in (MEDIA if prefix in ('lec', 'sub') else ('md',)):
            rel = f'{base}.{ext}'
            try:
                candidates.append((rel, self.read(f'{course}/{rel}')))
            except Error as exc:
                if exc.status != 404:
                    raise
        require(len(candidates) == 1, 'file_not_found' if not candidates else 'invalid_path', 404 if not candidates else 400)
        return candidates[0]
