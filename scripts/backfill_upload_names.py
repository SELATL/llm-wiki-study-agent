"""Fill missing original names for uploaded lecture/submission PDFs from the PDF itself.

Uploads made before names were stored show as "강의 자료 N". This reads each such PDF (read-only)
and derives a readable name: the PDF title metadata if it is meaningful, otherwise "Lecture N · <topic
of its 'Today' slide>", otherwise the first non-boilerplate line of page 1. Byte-identical later copies
get " (사본)". Only rows missing from the runtime upload_names table are added; the vault is never written.

    .venv/bin/python scripts/backfill_upload_names.py            # preview
    .venv/bin/python scripts/backfill_upload_names.py --apply    # write the names
    .venv/bin/python scripts/backfill_upload_names.py --course 02_Course --apply
"""
import argparse
import hashlib
import os
import re
import sqlite3
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from konkuk_engine.core import Settings, Vault  # noqa: E402

FOLDERS = ('01_Lectures', '03_Submissions')
NAME = re.compile(r'(lec|sub)-[0-9a-f-]{36}\.pdf')


def lines(page):
    return [s.strip() for s in page.get_text().splitlines() if s.strip()]


def topic(bullets):
    out = []
    for b in bullets:
        if not b.startswith('•'):
            break
        b = b.lstrip('• ').strip()
        b = re.sub(r'^Chapter\s*(\d+)\s*:\s*', r'Ch.\1 ', b)
        out.append(b)
    return ', '.join(out)


def derive(data):
    with pymupdf.open(stream=data, filetype='pdf') as doc:
        title = ((doc.metadata or {}).get('title') or '').strip()
        if title and not re.fullmatch(r'(?i)(untitled|microsoft .*|presentation\d*|.*\.(pptx?|docx?))', title):
            return title
        first = lines(doc[0]) if len(doc) else []
        lecture = next((s for s in first if re.fullmatch(r'(?i)lecture\s*\d+', s)), None)
        for i in range(min(len(doc), 6)):
            page = lines(doc[i])
            if page and page[0].lower().startswith('today') and (t := topic(page[1:])):
                return f'{lecture} · {t}' if lecture else t
        if lecture:
            return lecture
        return first[0] if first else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--apply', action='store_true', help='write the names (default: preview only)')
    ap.add_argument('--course', action='append', help='only this course id (repeatable; default: every registered course)')
    args = ap.parse_args()
    # This script runs directly, outside launcher.sh. Read only the storage settings.
    config = ROOT / '.env'
    if config.is_file():
        for line in config.read_text(encoding='utf-8').splitlines():
            key, _, value = line.partition('=')
            if key in ('VAULT_PATH', 'RUNTIME_DIR'):
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                os.environ.setdefault(key, value)
    s = Settings.from_env()
    vault = Vault(s.vault)
    db = sqlite3.connect(s.runtime / 'jobs.sqlite3')
    known = {(c, i) for c, i in db.execute('SELECT course, id FROM upload_names')}
    rows, seen = [], {}
    for course in args.course or vault.registry():
        for folder in FOLDERS:
            for record in ('sample', 'live'):
                try:
                    names = vault.names(f'{course}/{folder}/{record}')
                except Exception:
                    continue
                found = []
                for n in names:
                    if NAME.fullmatch(n) and (course, n[:-4]) not in known:
                        path = s.vault / course / folder / record / n
                        found.append((path.stat().st_mtime, n, path))
                for _, n, path in sorted(found):
                    data = vault.read(f'{course}/{folder}/{record}/{n}')
                    name = derive(data)
                    if not name:
                        print(f'skip   {course}/{n}: no readable title')
                        continue
                    digest = hashlib.sha256(data).hexdigest()
                    if (course, digest) in seen:
                        name += ' (사본)'
                    seen.setdefault((course, digest), n)
                    name = re.sub(r'[\x00-\x1f/\\]', ' ', name)[:250].strip() + '.pdf'
                    rows.append((course, n[:-4], name))
                    print(f'{"add" if args.apply else "would"}  {course}/{n[:12]}… → {name}')
    if args.apply and rows:
        with db:
            db.executemany('INSERT OR IGNORE INTO upload_names VALUES (?,?,?)', rows)
    print(f'{len(rows)} name(s) {"written" if args.apply else "found (preview; rerun with --apply)"}')


if __name__ == '__main__':
    main()
