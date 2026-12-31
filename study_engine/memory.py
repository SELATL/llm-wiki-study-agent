"""What the engine learns from finished chats: one summary note per chat, a learning profile later answers adapt to,
and the weaknesses a chat showed, kept in the same weakness wiki as those found by grading.

The profile is the student's own note. Only bullets this module wrote, still exactly as written, are ever changed;
an edited bullet belongs to the student, and a deleted one is not written again."""
import html
import json
import logging
import re

from .core import KINDS, Error, identifier, note, now, require
from .pipeline import digest, esc, output, valid
from .schemas import MemoryOut

logger = logging.getLogger(__name__)
COMMON, OWN = '00_System/learning_profile.md', '{}/learning_profile.md'
NOTE = '{}/08_Chats/live/{}.md'
# area: (section heading, most bullets the engine keeps there)
AREAS = dict(style=('## 좋아하는 설명 방식', 10), known=('## 이해한 것', 20))
INTRO = '대화를 정리하며 앱이 채우는 노트입니다. 다음 답변이 이 내용에 맞춰집니다. 직접 고치거나 새로 적어도 됩니다. 고친 줄은 앱이 바꾸지 않고, 지운 줄은 다시 적지 않습니다.'
# Characters of each profile file sent with a request.
PROFILE_MAX = 6000
# One new chat never sets off more summaries than this, so a backlog is worked off gradually.
BATCH, TRIES = 3, 3
SOURCE = re.compile(r' \(\[\[[^\]\n]*\]\]\)$', re.M)


# What a student writes when something is unclear. A plain question never matches.
CONFUSED = re.compile(r'헷갈|모르|몰라|이해.{0,6}(안|못|어렵)|안 ?돼|어려워|어렵|막히|막혔|감이 안|와닿지|무슨 (말|소리)|뭔 (말|소리)')
# A shorter reply, such as '이제 이해했어', claims understanding without showing it.
SHOWN = 15


def optional(vault, path):
    try:
        return vault.read(path)
    except Error as e:
        if e.status != 404:
            raise
        return None


def plain(line):
    """A bullet as a model reads it: no source link, no Markdown escapes."""
    return html.unescape(re.sub(r'\\([\\`*_{}\[\]()#!|~])', r'\1', SOURCE.sub('', line)))


def profile(vault, course):
    """Both profile notes as text. A note that cannot be read must not stop an answer, so it counts as empty."""
    found = {}
    for key, path in (('common', COMMON), ('course', OWN.format(course))):
        try:
            raw = optional(vault, path)
            body = raw.decode('utf-8') if raw else ''
        except (Error, UnicodeDecodeError):
            logger.warning('skipped unreadable %s', path)
            body = ''
        found[key] = plain(body.replace(INTRO, '')).strip()[:PROFILE_MAX]
    return found


def spot(prompts, found):
    """Decides whether one weakness a model found counts, by fixed rules on the student's own prompts.

    Returns (quote to keep, solved later in the chat), or None. Each quote must stand in a prompt word for word.
    said_confused needs a prompt that says so, asked_again two different prompts, wrong_claim the claim itself.
    Solved means a later prompt explains it in the student's own words."""
    def at(quote):
        quote = ' '.join(quote.split())
        return next((i for i in reversed(range(len(prompts))) if len(quote) >= 4 and quote in prompts[i]), None)

    places = [(at(q), ' '.join(q.split())) for q in found['quotes']]
    places = [(i, q) for i, q in places if i is not None]
    if found['signal'] == 'said_confused':
        places = [(i, q) for i, q in places if CONFUSED.search(prompts[i])]
    if not places or (found['signal'] == 'asked_again' and len({i for i, _ in places}) < 2):
        return None
    last, quote = max(places)
    shown = found['resolved_quote'] and len(' '.join(found['resolved_quote'].split())) >= SHOWN and at(found['resolved_quote'])
    return quote[:300], bool(shown and shown > last)


def record(snap, chat, prompts, weaknesses, stamp):
    """Adds a chat's weaknesses to a wiki snapshot and says whether it changed. A concept already in the wiki, from
    grading or another chat, gains a sighting instead of a second entry; a chat counts once per concept."""
    before = json.dumps([snap[k][2] for k in KINDS])
    for found in weaknesses:
        if not (seen := spot(prompts, found)):
            continue
        quote, solved = seen
        row = next((x for k in KINDS for x in snap[k][2]['issues'] if (x['record_type'], x['issue_id']) == ('live', found['issue_id'])), None)
        if solved:
            # Only a grading can clear what a grading found.
            if row and not row['feedback_ids'] and row['origin'] == 'chat':
                row['status'] = 'resolved'
            continue
        if not row:
            row = dict(issue_id=found['issue_id'], title=' '.join(found['title'].split()), record_type='live', origin='chat', status='open', notes='', feedback_ids=[], chats=[], priority='medium')
            snap['misconceptions' if found['signal'] == 'wrong_claim' else 'unknowns'][2]['issues'].append(row)
        if all(c['chat_id'] != chat for c in row['chats']):
            # Reopened by a new chat only, so an entry the student marked resolved stays so when an old chat is read again.
            row['status'] = 'open'
            row['chats'].append(dict(chat_id=chat, signal=found['signal'], quote=quote, observed_at=stamp))
    return json.dumps([snap[k][2] for k in KINDS]) != before


def wiki(p, course):
    """The weakness wiki, or None when it was edited out of shape: then it is left alone."""
    try:
        return p.snapshot(course)
    except Error as e:
        if e.body['code'] != 'wiki_schema_conflict':
            raise
        logger.warning('weakness wiki of %s is not in the expected form; left alone', course)
        return None


def queue(worker, db, new_chat):
    """Queues a summary of each live chat that gained an answer since its last one. Called as `new_chat` starts."""
    rows = db.execute('''SELECT c.chat_id, c.course, j.id AS last, max(j.created) AS at, m.seen, m.tries, m.done
                         FROM chat_jobs c JOIN jobs j ON j.id=c.job_id LEFT JOIN chat_memory m ON m.chat_id=c.chat_id
                         WHERE c.vault=? AND c.record_type='live' AND c.chat_id<>? AND j.status='succeeded' AND NOT EXISTS
                           (SELECT 1 FROM chat_jobs o JOIN jobs k ON k.id=o.job_id WHERE o.chat_id=c.chat_id AND k.status IN ('queued','running'))
                         GROUP BY c.chat_id ORDER BY at DESC''', (worker.vault, new_chat)).fetchall()
    waiting = {json.loads(r['request']).get('source_chat') for r in db.execute("SELECT request FROM jobs WHERE status IN ('queued','running')")}
    due = [r for r in rows if r['chat_id'] not in waiting and (r['seen'] != r['last'] or not r['done'] and r['tries'] < TRIES)]
    for row in due[:BATCH]:
        tries = row['tries'] + 1 if row['seen'] == row['last'] else 1
        db.execute('''INSERT INTO chat_memory (chat_id, seen, tries, done) VALUES (?,?,?,0)
                      ON CONFLICT(chat_id) DO UPDATE SET seen=excluded.seen, tries=excluded.tries, done=0''', (row['chat_id'], row['last'], tries))
        worker.insert(db, identifier('job'), dict(skill='memory', course=row['course'], record_type='live', source_chat=row['chat_id']))


def written(db, vault, path):
    return {r['line']: r['chat_id'] for r in db.execute('SELECT line, chat_id FROM memory_lines WHERE vault=? AND path=? ORDER BY rowid', (vault, path))}


def edit(raw, title, headings, drop, add):
    """The note with the lines in `drop` taken out and `add` (heading, line) put at the end of their sections."""
    lines = raw.decode('utf-8').split('\n') if raw is not None else [f'# {title}', '', INTRO, *(x for h in headings for x in ('', h)), '']
    lines = [x for x in lines if x not in drop]
    for heading, line in add:
        if heading not in lines:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ['', heading, '']
        at = lines.index(heading) + 1
        end = next((i for i in range(at, len(lines)) if re.match(r'#{1,2} ', lines[i])), len(lines))
        while end > at and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, line)
    return '\n'.join(lines).encode()


def section(lines, line):
    """The heading a line of the note stands under."""
    return next((x for x in reversed(lines[:lines.index(line)]) if x.startswith('## ')), None)


def sources(p, course, turns):
    """Links to the lectures a chat used and the files it made, each once."""
    with p.worker.db() as db:
        names = dict(db.execute('SELECT id, original_name FROM upload_names WHERE course=?', (course,)).fetchall())
    label = dict(exam='시험지', feedback='채점 결과', note='정리 노트')
    links = {}
    for t in turns:
        for i in t['source_ids']:
            prefix = i.split('-', 1)[0]
            try:
                path, _ = p.v.find(course, 'live', i, prefix)
            except Error:
                continue
            alias = re.sub(r'[\[\]|\\\n]', ' ', names.get(i) or dict(lec='강의 자료', sub='제출 답안', exam='시험지', fb='채점 결과').get(prefix, '자료'))
            links[path] = f"- [[{course}/{path.removesuffix('.md')}|{alias}]]"
        for a in (t['job']['result'] or {}).get('artifacts', []):
            links[a['path']] = f"- [[{course}/{a['path'].removesuffix('.md')}|{label.get(a['kind'], a['kind'])}]]"
    return list(links.values())


def chat_note(course, chat, out, links, stamp):
    body = [f"# {esc(out['title'])}", '', f'[[{course}/learning_profile|이 과목의 학습 프로필]] · [[00_System/learning_profile|공통 학습 프로필]]']
    for key, heading in (('asked', '물어본 것'), ('understood', '이해한 것'), ('stuck', '막힌 것'), ('next_steps', '다음에 볼 것')):
        if out[key]:
            body += ['', f'## {heading}', '', *(f'- {esc(x)}' for x in out[key])]
    if links:
        body += ['', '## 자료', '', *links]
    title = ' '.join(out['title'].split())
    return note(dict(schema_version=1, id=chat, course=course, title=title, aliases=[title], updated_at=stamp), '\n'.join(body) + '\n')


def execute(p, jid, req, deadline, ask, answered):
    course, chat = req['course'], req['source_chat']
    paths = dict(style=COMMON, known=OWN.format(course))
    turns = p.recall(chat, course, 'live')
    if not turns:
        return output()
    with p.worker.lock, p.worker.db() as db:
        kept, removed = [], []
        for path in dict.fromkeys(paths.values()):
            lines = (optional(p.v, path) or b'').decode('utf-8').split('\n')
            for line in written(db, p.worker.vault, path):
                (kept if line in lines else removed).append((path, line))
        given = profile(p.v, course)
        old_note = optional(p.v, NOTE.format(course, chat))
        snap = wiki(p, course)
        issues = [dict(issue_id=x['issue_id'], kind=k, title=x['title'], status=x['status']) for k in KINDS for x in snap[k][2]['issues'] if x['record_type'] == 'live'] if snap else []
    data = dict(conversation=turns, profile=given, entries=[dict(id=n, text=plain(line)) for n, (_, line) in enumerate(kept, 1)],
                known_issues=issues, removed=[plain(line) for _, line in removed][-30:], previous_summary=old_note.decode('utf-8', 'replace') if old_note else '')
    out = valid(MemoryOut, ask(data))
    # Only what the student wrote, or a grading of their answer, can teach the profile something about them.
    said = [t['prompt'] for t in turns] + [x for t in turns if 'feedback' in t for i in t['feedback']['items'] for x in (i['comment'], *i['student_answer'])]
    said = [' '.join(x.split()) for x in said]
    stamp = now()
    with p.worker.lock:
        p.check_execution(deadline)
        with p.worker.db() as db:
            detail = p.worker.chat_turns(db, chat)
            row = db.execute('SELECT note FROM chat_memory WHERE chat_id=?', (chat,)).fetchone()
            mine = {path: written(db, p.worker.vault, path) for path in dict.fromkeys(paths.values())}
        if not detail:
            return output()
        drop = [kept[n - 1] for n in dict.fromkeys(out['remove']) if 1 <= n <= len(kept)]
        known = {plain(line).casefold() for lines in mine.values() for line in lines} | {x.strip().casefold() for body in given.values() for x in body.split('\n')}
        known -= {plain(line).casefold() for _, line in drop}
        fresh = []
        for item in out['add']:
            line = f"- {esc(item['text'])} ([[{NOTE.format(course, chat).removesuffix('.md')}|대화]])"
            if any(' '.join(item['quote'].split()) in x for x in said) and plain(line).casefold() not in known:
                known.add(plain(line).casefold())
                fresh.append((paths[item['area']], AREAS[item['area']][0], line))
        updates, stored = [], []
        for path, lines in mine.items():
            raw = optional(p.v, path)
            gone = [line for where, line in drop if where == path]
            add = [(h, line) for where, h, line in fresh if where == path]
            now_there = raw.decode('utf-8').split('\n') if raw is not None else []
            for heading, most in AREAS.values():
                held = [x for x in lines if x in now_there and x not in gone and section(now_there, x) == heading]
                gone += held[:max(0, len(held) + sum(h == heading for h, _ in add) - most)]
            if gone or add:
                headings = [AREAS[a][0] for a in AREAS if paths[a] == path]
                data = edit(raw, '나의 학습 프로필' if path == COMMON else '이 과목의 학습 프로필', headings, gone, add)
                if data != raw:
                    updates.append((path, raw, data))
                stored.append((path, [x for x in gone if x in now_there], [line for _, line in add]))
        snap = wiki(p, course)
        if snap and record(snap, chat, [' '.join(t['prompt'].split()) for t in turns], out['weaknesses'], stamp):
            updates += p.render_wiki(course, snap)
        path = NOTE.format(course, chat)
        before, made = optional(p.v, path), None
        # A summary the student edited is theirs: leave it.
        if before is None or digest(before) == row['note']:
            made = chat_note(course, chat, out, sources(p, course, detail), stamp)
            updates.append((path, before, made))
        result = p.commit(jid, output(changed=bool(updates), **answered), updates)
        # After the files: a crash in between leaves the new bullets to the student instead of marking them as deleted.
        with p.worker.db() as db:
            for where, gone, add in stored:
                db.executemany('DELETE FROM memory_lines WHERE vault=? AND path=? AND line=?', [(p.worker.vault, where, x) for x in gone])
                db.executemany('INSERT OR IGNORE INTO memory_lines VALUES (?,?,?,?)', [(p.worker.vault, where, x, chat) for x in add])
            db.execute('UPDATE chat_memory SET done=1, note=coalesce(?, note) WHERE chat_id=?', (digest(made), chat))
        return result


def forget(p, course, chat):
    """Deletes a chat with its summary note and what the profile and the weakness wiki learned from it, except what the student edited."""
    with p.worker.lock:
        p.recover()
        with p.worker.db() as db:
            p.worker.chat_exists(db, chat, course)
            row = db.execute('SELECT note FROM chat_memory WHERE chat_id=?', (chat,)).fetchone()
            learned = db.execute('SELECT path, line FROM memory_lines WHERE chat_id=?', (chat,)).fetchall()
        for path in dict.fromkeys(r['path'] for r in learned):
            raw = optional(p.v, path)
            if raw is not None:
                data = edit(raw, '', (), [r['line'] for r in learned if r['path'] == path], ())
                if data != raw:
                    p.v.write(path, data, previous=raw)
        snap = wiki(p, course)
        if snap and any(c['chat_id'] == chat for k in KINDS for x in snap[k][2]['issues'] for c in x['chats']):
            for k in KINDS:
                rows = snap[k][2]['issues']
                for issue in rows:
                    issue['chats'] = [c for c in issue['chats'] if c['chat_id'] != chat]
                # An entry only this chat supported goes with it, unless the student wrote notes on it.
                snap[k][2]['issues'] = [x for x in rows if x['origin'] != 'chat' or x['chats'] or x['feedback_ids'] or x['notes']]
            for path, raw, data in p.render_wiki(course, snap):
                p.v.write(path, data, previous=raw)
        path = NOTE.format(course, chat)
        raw = optional(p.v, path)
        if raw is not None and row and digest(raw) == row['note']:
            p.v.remove(path, raw)
        with p.worker.db() as db:
            for table in ('memory_lines', 'chat_memory', 'chat_jobs'):
                db.execute(f'DELETE FROM {table} WHERE chat_id=?', (chat,))
