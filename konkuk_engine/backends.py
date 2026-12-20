"""The LLM backend registry. Every backend is a child process speaking the runner protocol, so runner.invoke limits apply to all."""
import os
import pwd
import shutil
import sys
from pathlib import Path
from typing import Callable, NamedTuple

from . import user_config
from .core import require

HERE = Path(__file__).resolve().parent
# The server's PATH (often launchd's or os.defpath) may miss where npm, Homebrew and installers put CLIs.
EXTRA_PATH = (str(Path(pwd.getpwuid(os.getuid()).pw_dir) / '.local/bin'), '/opt/homebrew/bin', '/usr/local/bin')
URLS = {'openai': 'https://api.openai.com/v1/chat/completions', 'anthropic': 'https://api.anthropic.com/v1/messages'}


class Backend(NamedTuple):
    command: Callable  # (settings, config) -> (argv, env) for runner.invoke
    supports_images: bool
    routes: bool  # MODEL_CHOICES / TASK_MODELS and per-job model picks apply


def find(name):
    path = shutil.which(name, path=os.pathsep.join([os.environ.get('PATH', ''), *EXTRA_PATH]))
    return os.path.abspath(path) if path else None


def hermes_ok(s):
    return bool(s.command) and all(isinstance(x, str) and x for x in s.command) and os.path.isabs(s.command[0]) and os.access(s.command[0], os.X_OK)


def fixture(s, config):
    return (sys.executable, str(HERE / 'fixture_runner.py')), {}


def hermes(s, config):
    # Exactly the .env path: HERMES_CMD, plus the MODEL_* variables an inference_runner command reads.
    return s.command, {k: os.environ[k] for k in ('MODEL_URL', 'MODEL_NAME', 'MODEL_API_KEY') if k in os.environ}


def direct(s, config):
    d = config.llm.direct
    url = URLS.get(d.provider) or (d.base_url and d.base_url.rstrip('/').removesuffix('/chat/completions') + '/chat/completions')
    require(url and d.model and (d.api_key or d.provider == 'openai_compatible'), 'not_configured')
    # The key travels only in the child's environment, never in argv.
    return (sys.executable, str(HERE / 'inference_runner.py')), dict(MODEL_PROVIDER=d.provider, MODEL_URL=url, MODEL_NAME=d.model) | ({'MODEL_API_KEY': d.api_key} if d.api_key else {})


def cli(name):
    def command(s, config):
        binary = find(name)
        require(binary, 'not_configured')
        model = getattr(config.llm, f'{name}_cli').model
        return (sys.executable, str(HERE / 'cli_runner.py'), '--cli', name, '--bin', binary, *(('--model', model) if model else ())), {}
    return command


BACKENDS = {
    'fixture': Backend(fixture, supports_images=False, routes=False),
    'hermes': Backend(hermes, supports_images=True, routes=True),
    'direct': Backend(direct, supports_images=True, routes=False),
    'claude_cli': Backend(cli('claude'), supports_images=False, routes=False),
    'codex_cli': Backend(cli('codex'), supports_images=False, routes=False),
}


def effective(s, config):
    """A stored backend wins; otherwise RUNNER_MODE decides, as before user_config existed."""
    return (config and config.llm.backend) or ('hermes' if s.runner_mode == 'live' else 'fixture')


def active(s):
    config, _ = user_config.load(s.runtime)
    return effective(s, config), config or user_config.UserConfig()


def choices(s):
    """Model picks a job may name. Only the Hermes path routes; fixture keeps listing them as it always has."""
    return s.choices if effective(s, user_config.load(s.runtime)[0]) in ('fixture', 'hermes') else {}


def detected(s):
    return dict(claude=find('claude') is not None, codex=find('codex') is not None, hermes=hermes_ok(s))

