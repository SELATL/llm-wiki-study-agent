import os
import tempfile

import uvicorn

from konkuk_engine.core import Settings

if __name__ == '__main__':
    settings = Settings.from_env()
    settings.runtime.mkdir(mode=0o700, exist_ok=True)
    if settings.runtime.resolve() != settings.runtime:
        raise SystemExit('Invalid runtime path')
    tempfile.tempdir = str(settings.runtime)
    uvicorn.run('konkuk_engine.app:app', host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', '8000')), workers=1, access_log=False, limit_concurrency=32, timeout_graceful_shutdown=5)
