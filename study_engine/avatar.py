"""Private profile images. Never use an upload's filename as a storage path."""
import io
import os
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageOps

from .core import Error, require

LIMIT = 2 * 1024 * 1024
FORM_LIMIT = LIMIT + 65536
FORMATS = {'PNG': 'png', 'JPEG': 'jpg', 'WEBP': 'webp'}
TYPES = {ext: 'image/' + fmt.lower() for fmt, ext in FORMATS.items()}


def normalize(data, content_type):
    require(0 < len(data) <= LIMIT, 'invalid_avatar', 400)
    try:
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as probe:
            fmt = probe.format
            require(content_type == TYPES[FORMATS[fmt]], 'invalid_avatar', 400)
            require(probe.width * probe.height <= 25_000_000, 'invalid_avatar', 400)
            probe.verify()
        # Verify alone does not decode the pixels (notably for JPEG).
        if fmt == 'PNG':
            require(data.endswith(b'\x00\x00\x00\x00IEND\xaeB\x60\x82'), 'invalid_avatar', 400)
        with Image.open(io.BytesIO(data), formats=[fmt]) as image:
            image.load()
            image.thumbnail((512, 512), Image.Resampling.LANCZOS)
            clean = ImageOps.exif_transpose(image).convert('RGB' if fmt == 'JPEG' else 'RGBA')
            clean.info.clear()
            output = io.BytesIO()
            clean.save(output, format=fmt, quality=90)
            return FORMATS[fmt], output.getvalue()
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError, OverflowError, EOFError) as exc:
        raise Error('invalid_avatar', 400) from exc


class Avatar:
    def __init__(self, runtime: Path):
        self.runtime = runtime
        self.paths = {ext: runtime / f'avatar.{ext}' for ext in TYPES}
        self.lock = threading.Lock()

    @contextmanager
    def _storage(self):
        with self.lock:
            try:
                require(self.runtime.resolve() == self.runtime, 'service_unavailable', 503)
                yield
            except OSError as exc:
                raise Error('service_unavailable', 503) from exc

    def _current(self):
        candidates = []
        for path in self.paths.values():
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                candidates.append((info.st_mtime_ns, path))
        return max(candidates, default=None)

    def _profile(self):
        current = self._current()
        default = os.getenv('AVATAR_URL') or '/avatar.svg'
        url = f'/api/settings/avatar?v={current[0]}' if current else default
        return dict(avatar_url=url, has_custom_avatar=current is not None)

    def profile(self):
        with self._storage():
            return self._profile()

    def read(self):
        with self._storage():
            current = self._current()
            require(current, 'file_not_found', 404)
            path = current[1]
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as f:
                info = os.fstat(fd)
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT, 'file_not_found', 404)
                return f.read(LIMIT), TYPES[path.suffix[1:]]

    def update(self, upload=None):
        with self._storage():
            target = None
            if upload is not None:
                ext, data = normalize(*upload)
                self.runtime.mkdir(mode=0o700, exist_ok=True)
                target = self.paths[ext]
                with tempfile.NamedTemporaryFile(dir=self.runtime, delete=False) as tmp:
                    temp = Path(tmp.name)
                    try:
                        tmp.write(data)
                        tmp.flush()
                        os.fsync(tmp.fileno())
                        os.replace(temp, target)
                    finally:
                        temp.unlink(missing_ok=True)
            for path in self.paths.values():
                if path != target:
                    path.unlink(missing_ok=True)
            return self._profile()
