"""Dashboard settings stored in <runtime>/user_config.json, and vault onboarding.

A missing field or file falls back to .env, so an existing .env setup keeps working unchanged."""
import logging
import os
import stat
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from .core import D_FLAGS, MODEL_NAME, ROOT, Error, Vault, dump_courses, note, require, strict_json
from .inference_runner import url_allowed

FILE = 'user_config.json'
WORKSPACE = ROOT / 'workspace_vault'
LOG_FILE = '00_System/weakness_log.md'
# The empty ledger the wiki curator expects: the same body it renders for zero observations.
EMPTY_LOG = note(dict(schema_version=1, entries=[]), '\n# 전역 약점 로그\n\n<!-- engine:begin -->\n## 샘플 · 가상 기록\n\n관측 없음.\n\n## 실기록\n\n관측 없음.\n<!-- engine:end -->\n')
STARTER = {'00_System/courses.yml': dump_courses({}), LOG_FILE: EMPTY_LOG}

Name = Annotated[str, StringConstraints(max_length=80, pattern=r'^[^\x00-\x1f\x7f-\x9f]+$')]
Model = Annotated[str, StringConstraints(pattern=rf'^{MODEL_NAME}$')]
Key = Annotated[str, StringConstraints(max_length=512, pattern=r'^[\x21-\x7e]+$')]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Branding(Strict):
    app_name: Name | None = None
    workspace_name: Name | None = None


class Direct(Strict):
    provider: Literal['openai', 'anthropic', 'openai_compatible'] = 'openai'
    base_url: Annotated[str, StringConstraints(max_length=512)] | None = None
    model: Model | None = None
    api_key: Key | None = None

    @field_validator('base_url')
    @classmethod
    def _url(cls, value):
        if value is not None and not url_allowed(value):
            raise ValueError('base_url needs https (or loopback http) without credentials, query or fragment')
        return value


class Cli(Strict):
    model: Model | None = None


class LLM(Strict):
    backend: Literal['direct', 'claude_cli', 'codex_cli', 'hermes'] | None = None
    direct: Direct = Field(default_factory=Direct)
    claude_cli: Cli = Field(default_factory=Cli)
    codex_cli: Cli = Field(default_factory=Cli)


class UserConfig(Strict):
    version: Literal[1] = 1
    branding: Branding = Field(default_factory=Branding)
    llm: LLM = Field(default_factory=LLM)
    vault_path: Annotated[str, StringConstraints(max_length=1024)] | None = None


def load(runtime):
    """(config or None, error). A missing file is (None, False); an unreadable or invalid one is (None, True)."""
    try:
        fd = os.open(runtime / FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, False
    except OSError:
        logging.getLogger(__name__).warning('%s is unreadable; using .env settings', FILE)
        return None, True
    try:
        with os.fdopen(fd, 'rb') as f:
            require(stat.S_ISREG(os.fstat(f.fileno()).st_mode))
            raw = f.read(65537)
        require(len(raw) <= 65536)
        return UserConfig.model_validate(strict_json(raw.decode('utf-8'))), False
    except (Error, OSError, ValueError, RecursionError):
        # Never log the contents: the file may hold an API key.
        logging.getLogger(__name__).warning('%s is invalid; using .env settings', FILE)
        return None, True


def save(runtime, config):
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = runtime / f'.{FILE}.{uuid4().hex}'
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(config.model_dump_json(indent=2).encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, runtime / FILE)
    finally:
        temp.unlink(missing_ok=True)


def _clean(value):
    # Form fields arrive as "" when cleared; trimmed empty text means "not set".
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, str):
        return value.strip() or None
    return value


def _overlay(base, patch):
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _overlay(base[key], value)
        else:
            base[key] = value
    return base


def merge(stored, patch):
    """Apply a partial {branding?, llm?, vault_path?} over the stored config. api_key: omitted keeps it for the same provider, "" clears."""
    require(isinstance(patch, dict) and set(patch) <= {'branding', 'llm', 'vault_path'})
    old = stored or UserConfig()
    try:
        config = UserConfig.model_validate(_overlay(old.model_dump(), _clean(patch)))
        if config.llm.direct.provider != old.llm.direct.provider and 'api_key' not in patch['llm']['direct']:
            # A key goes only to the service it was entered for.
            config.llm.direct.api_key = None
        return config
    except (ValidationError, TypeError):
        raise Error('validation_error') from None


def mask(key):
    if not key:
        return None
    return f'{key[:3]}...{key[-4:]}' if len(key) >= 12 else '...' + (key[-2:] if len(key) >= 8 else '')


def validate_vault(raw, runtime):
    """Inspect a candidate vault without creating anything."""
    out = dict(path=raw, exists=False, is_dir=False, writable=False, obsidian=False, initialized=False, error=None)
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 1024 or not raw.isprintable():
        return out | dict(path=raw if isinstance(raw, str) else None, error='invalid_path')
    path = Path(os.path.expanduser(raw.strip()))
    out['path'] = str(path)
    if not path.is_absolute() or '..' in path.parts or len(path.parts) < 2:
        return out | dict(error='not_absolute')
    runtime = Path(os.path.abspath(runtime))
    if path == runtime or runtime in path.parents or path in runtime.parents:
        return out | dict(error='inside_runtime')
    # Vault walks its root with O_NOFOLLOW, so a symlink anywhere on the path would fail every later read.
    if os.path.realpath(path) != str(path):
        return out | dict(error='symlink')
    out['exists'] = path.exists()
    out['is_dir'] = path.is_dir()
    if out['is_dir']:
        out['writable'] = os.access(path, os.W_OK | os.X_OK)
        out['obsidian'] = (path / '.obsidian').is_dir() and not (path / '.obsidian').is_symlink()
        try:
            Vault(path).registry()
            out['initialized'] = True
        except Error:
            pass
    return out


def usable(check):
    return check['error'] is None and check['is_dir'] and check['writable'] and check['initialized']


def init_vault(raw, runtime):
    """Create only the missing vault-level files the app reads; never overwrite. Course folders come from add_course."""
    check = validate_vault(raw, runtime)
    path = Path(check['path'] or '')
    require(check['error'] is None and (check['is_dir'] or (not check['exists'] and path.parent.is_dir())), 'vault_invalid')
    created, existing = [], []
    try:
        try:
            os.mkdir(path, 0o755)
            created.append('.')
        except FileExistsError:
            pass
        fd = os.open(path, D_FLAGS)
        try:
            try:
                os.mkdir('00_System', 0o755, dir_fd=fd)
                created.append('00_System')
            except FileExistsError:
                existing.append('00_System')
            sys_fd = os.open('00_System', D_FLAGS, dir_fd=fd)
            try:
                for rel, data in STARTER.items():
                    try:
                        handle = os.open(rel.split('/')[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=sys_fd)
                    except FileExistsError:
                        existing.append(rel)
                        continue
                    with os.fdopen(handle, 'wb') as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    created.append(rel)
                os.fsync(sys_fd)
            finally:
                os.close(sys_fd)
        finally:
            os.close(fd)
    except OSError:
        raise Error('vault_invalid') from None
    return dict(path=str(path), created=created, existing=existing, validate=validate_vault(str(path), runtime))

