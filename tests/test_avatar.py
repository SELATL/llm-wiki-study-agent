import io
import stat

import pytest
from PIL import Image

from study_engine.avatar import LIMIT
from test_user_config import app

URL = '/api/settings/avatar'


def picture(fmt='PNG', color='navy'):
    buf = io.BytesIO()
    Image.new('RGB', (64, 42), color).save(buf, format=fmt)
    return buf.getvalue()


def upload(client, data, mime='image/png', name='profile.png', **kwargs):
    return client.post(URL, files={'file': (name, data, mime)}, **kwargs)


@pytest.mark.parametrize('fmt,ext,mime', [
    ('PNG', 'png', 'image/png'), ('JPEG', 'jpg', 'image/jpeg'), ('WEBP', 'webp', 'image/webp'),
])
def test_avatar_round_trip(tmp_path, monkeypatch, fmt, ext, mime):
    monkeypatch.delenv('AVATAR_URL', raising=False)
    runtime = tmp_path / 'runtime'
    with app(tmp_path) as client:
        assert client.get(URL).status_code == 404
        settings = client.get('/api/settings').json()
        assert settings['avatar_url'] == '/avatar.svg' and settings['has_custom_avatar'] is False
        result = upload(client, picture(fmt), mime, f'../../outside.{ext}')
        assert result.status_code == 200
        path = runtime / f'avatar.{ext}'
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert not (tmp_path / f'outside.{ext}').exists()
        profile = dict(avatar_url=f'{URL}?v={path.stat().st_mtime_ns}', has_custom_avatar=True)
        assert result.json() == profile
        assert client.get('/api/settings').json() == settings | profile
        response = client.get(profile['avatar_url'])
        assert response.status_code == 200 and response.headers['content-type'] == mime
        assert response.headers['x-content-type-options'] == 'nosniff'
        with Image.open(io.BytesIO(response.content)) as image:
            image.load()
            assert image.format == fmt and image.size == (64, 42)
        assert client.delete(URL).json() == dict(avatar_url='/avatar.svg', has_custom_avatar=False)
        assert not path.exists() and client.get(URL).status_code == 404
        assert client.get('/api/settings').json() == settings
        assert not (runtime / 'user_config.json').exists()


def test_replace_and_restore_configured_avatar(tmp_path, monkeypatch):
    monkeypatch.setenv('AVATAR_URL', '/custom.png')
    with app(tmp_path) as client:
        first = upload(client, picture()).json()
        second = upload(client, picture(color='red')).json()
        assert first['avatar_url'] != second['avatar_url']
        assert upload(client, picture('JPEG'), 'image/jpeg', 'new.jpeg').status_code == 200
        assert not (tmp_path / 'runtime/avatar.png').exists()
        assert client.get(URL).headers['content-type'] == 'image/jpeg'
        for _ in range(2):
            assert client.delete(URL).json() == dict(avatar_url='/custom.png', has_custom_avatar=False)


@pytest.mark.parametrize('data,mime,status', [
    (b'not an image', 'image/png', 400),
    (b'<svg/>', 'image/svg+xml', 400),
    (b'<svg/>', 'image/png', 400),
    (picture('GIF'), 'image/png', 400),
    (picture('JPEG')[:-10], 'image/jpeg', 400),
    (picture()[:-12], 'image/png', 400),
    (picture(), 'image/jpeg', 400),
    (picture() + bytes(LIMIT), 'image/png', 413),
    (bytes(LIMIT + 65536), 'image/png', 413),
], ids=['text', 'svg', 'disguised-svg', 'gif', 'broken-jpeg', 'broken-png', 'mime', 'size', 'body'])
def test_rejected_upload_preserves_previous_avatar(tmp_path, data, mime, status):
    with app(tmp_path) as client:
        assert upload(client, picture()).status_code == 200
        before = client.get(URL).content
        assert upload(client, data, mime).status_code == status
        assert client.get(URL).content == before


def test_avatar_boundaries(tmp_path):
    with app(tmp_path) as client:
        assert client.post(URL, json={}).status_code == 400
        assert client.post(URL, files={'other': ('x.png', picture(), 'image/png')}).status_code == 400
        evil = {'Origin': 'https://elsewhere.invalid'}
        assert upload(client, picture(), headers=evil).status_code == 403
        assert client.delete(URL, headers=evil).status_code == 403
        assert client.post(URL, headers={'Host': 'untrusted.invalid'}).status_code == 400
        assert client.get(URL).status_code == 404


def test_avatar_does_not_follow_links(tmp_path):
    with app(tmp_path) as client:
        secret = tmp_path / 'private'
        secret.write_bytes(b'private')
        path = tmp_path / 'runtime/avatar.png'
        path.symlink_to(secret)
        assert client.get(URL).status_code == 404
        assert upload(client, picture()).status_code == 200
        assert not path.is_symlink() and secret.read_bytes() == b'private'
        path.unlink()
        path.hardlink_to(secret)
        assert client.get(URL).status_code == 404
        assert client.delete(URL).status_code == 200
        assert secret.read_bytes() == b'private'


def test_avatar_metadata_and_restart(tmp_path):
    from fastapi.testclient import TestClient
    from study_engine.app import create_app
    from study_engine.core import Settings

    buf = io.BytesIO()
    exif = Image.Exif()
    exif[270] = 'private description'
    Image.new('RGB', (1024, 512)).save(buf, format='JPEG', exif=exif)
    settings = Settings(vault=tmp_path / 'not-configured', runtime=tmp_path / 'runtime')
    with TestClient(create_app(settings)) as client:
        assert client.get('/api/settings').json()['needs_setup']
        profile = upload(client, buf.getvalue(), 'image/jpeg', 'photo.jpg').json()
    with TestClient(create_app(settings)) as client:
        assert client.get('/api/settings').json()['avatar_url'] == profile['avatar_url']
        photo = client.get(URL)
        with Image.open(io.BytesIO(photo.content)) as im:
            assert im.size == (512, 256) and not im.getexif()
    assert not settings.vault.exists()


def test_avatar_chunked_body_limit(tmp_path):
    with app(tmp_path) as client:
        def oversized():
            yield b'--sample\r\nContent-Disposition: form-data; name="file"; filename="x.png"\r\nContent-Type: image/png\r\n\r\n'
            yield bytes(LIMIT + 65536)
            yield b'\r\n--sample--\r\n'
        response = client.post(URL, content=oversized(), headers={'Content-Type': 'multipart/form-data; boundary=sample'})
        assert response.status_code == 413
        assert client.get(URL).status_code == 404
