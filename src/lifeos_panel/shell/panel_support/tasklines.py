"""A task line in the Obsidian Tasks plugin's format — one parser for everyone who reads and writes tasks (the owner's decision, 10.11).

    - [ ] 10:30 - 11:00 Call Client-F [[deals/Client-F]] #clients ⏫ 🆔 a1b2c3 ⛔ x9y8z7 🛫 2026-11-09 ⏳ 2026-11-10 📅 2026-11-12

The status is in the brackets: « » open, «x» done (✅ date), «-» cancelled (❌ date). The time is at the start of the
text, `HH:MM` or `HH:MM - HH:MM` (as Day Planner writes it; Tasks has no time field). The day the time belongs to is
⏳; 📅 — due, 🛫 — start. 🆔 — the line's short id, ⛔ — the ids of the tasks it waits for. Tags stay in the text, as in
Tasks.

The same parser in JS is `parseTaskLine` in `obsidian_plugin/main.js` of the optional lifeos-panel; both are checked on
the same cases, `tasklines_cases.json` (`notes_check.py` and `pult_check.js`).
"""
import random
import re
import string

LINE = re.compile(r'^(\s*)[-*] \[(.)\] ?(.*)$')
PRIO = {'⏫': 'high', '🔺': 'high', '🔼': 'medium', '🔽': 'low', '⏬': 'low'}
SIGN = {'high': '⏫', 'medium': '🔼', 'low': '🔽'}
RANK = {'high': 0, 'medium': 1, None: 2, 'low': 3}
DATES = {'🛫': 'start', '⏳': 'day', '📅': 'due', '✅': 'done_date', '❌': 'cancelled', '➕': 'created'}
DATE_RE = re.compile(r'\s*(🛫|⏳|📅|✅|❌|➕)️?\s*(\d{4}-\d{2}-\d{2})')
ID_RE = re.compile(r'\s*🆔️?\s*([a-z0-9_-]+)')
DEPS_RE = re.compile(r'\s*⛔️?\s*([a-z0-9_-]+(?:\s*,\s*[a-z0-9_-]+)*)')
PRIO_RE = re.compile(r'\s*[⏫🔺🔼🔽⏬]️?')
TIME_RE = re.compile(r'^(\d{1,2}):(\d{2})(?:\s*[-–—]\s*(\d{1,2}):(\d{2}))?(?=\s|$)\s*')
TAG_RE = re.compile(r'(?:^|\s)#([\w/-]+)')
TIME_ARG = re.compile(r'^(\d{1,2}):(\d{2})(?:\s*[-–—]\s*(\d{1,2}):(\d{2}))?$')


def _hhmm(h, m):
    h, m = int(h), int(m)
    return f'{h:02d}:{m:02d}' if h < 24 and m < 60 else None


def parse(raw):
    """Parse a line: a dict, or None if it is not a task line. Whatever is unknown stays in the text."""
    m = LINE.match(raw)
    if not m:
        return None
    indent, status, body = m.group(1), m.group(2), m.group(3)
    t = dict(indent=indent, status=status, done=status in ('x', 'X'), cancelled=status == '-', open=status == ' ',
             time=None, end=None, start=None, day=None, due=None, done_date=None, cancelled_date=None, created=None,
             priority=None, id=None, deps=[], tags=[], text='')
    rest = body
    for sign, d in DATE_RE.findall(rest):
        key = DATES[sign]
        t['cancelled_date' if key == 'cancelled' else key] = d
    rest = DATE_RE.sub('', rest)
    i = ID_RE.search(rest)
    if i:
        t['id'] = i.group(1)
        rest = rest[:i.start()] + rest[i.end():]
    d = DEPS_RE.search(rest)
    if d:
        t['deps'] = [x.strip() for x in d.group(1).split(',') if x.strip()]
        rest = rest[:d.start()] + rest[d.end():]
    p = PRIO_RE.search(rest)
    if p:
        t['priority'] = PRIO[p.group(0).strip().rstrip('️')]
        rest = PRIO_RE.sub('', rest)
    rest = re.sub(r'\s+', ' ', rest).strip()
    tm = TIME_RE.match(rest)
    if tm:
        a, b = _hhmm(tm.group(1), tm.group(2)), tm.group(3) and _hhmm(tm.group(3), tm.group(4))
        if a and (b or not tm.group(3)):
            t['time'], t['end'] = a, b or None
            rest = rest[tm.end():]
    t['text'] = rest
    t['tags'] = TAG_RE.findall(rest)
    return t


def render(t):
    """A line from a parse: the time at the start, the fields at the end in Tasks' order."""
    head = t['time'] + (f' - {t["end"]}' if t.get('end') else '') + ' ' if t.get('time') else ''
    tail = ''
    if t.get('priority'):
        tail += ' ' + SIGN[t['priority']]
    if t.get('id'):
        tail += f' 🆔 {t["id"]}'
    if t.get('deps'):
        tail += ' ⛔ ' + ','.join(t['deps'])
    for sign, key in (('➕', 'created'), ('🛫', 'start'), ('⏳', 'day'), ('📅', 'due'), ('❌', 'cancelled_date'), ('✅', 'done_date')):
        if t.get(key):
            tail += f' {sign} {t[key]}'
    return f'{t.get("indent", "")}- [{t["status"]}] {head}{t["text"]}{tail}'.rstrip()


def edit(raw, today, **ch):
    """Edit a line: done=True/False, cancel=True, day, due, start, time ('10:30', '10:30-11:00'), priority,
    id — '' or None removes the field. Nothing else is touched; with no changes the line comes back as it was."""
    t = parse(raw)
    if t is None:
        raise ValueError('not a task line')
    was = dict(t)
    if 'done' in ch:
        if ch['done']:
            t['status'], t['done_date'], t['cancelled_date'] = 'x', t['done_date'] or today, None
        else:
            t['status'], t['done_date'], t['cancelled_date'] = ' ', None, None
    if ch.get('cancel'):
        t['status'], t['cancelled_date'], t['done_date'] = '-', t['cancelled_date'] or today, None
    for key in ('day', 'due', 'start', 'priority', 'id'):
        if key in ch:
            t[key] = ch[key] or None
    if t['priority'] not in SIGN and t['priority'] is not None:
        raise ValueError(f'priority — {", ".join(SIGN)}')
    if 'time' in ch:
        t['time'], t['end'] = parse_time(ch['time'])
    if t['time'] and not t['day']:
        raise ValueError('a time without a day ⏳ means nothing — set the day too')
    if t['start'] and t['due'] and t['start'] > t['due']:
        raise ValueError(f'the start {t["start"]} is later than the due date {t["due"]}')
    keys = ('status', 'day', 'due', 'start', 'priority', 'id', 'time', 'end', 'done_date', 'cancelled_date')
    return raw if all(t[k] == was[k] for k in keys) else render(t)


def parse_time(v):
    """'10:30' or '10:30-11:00' -> (start, end); '' or '-' -> (None, None)."""
    v = (v or '').strip()
    if v in ('', '-'):
        return None, None
    m = TIME_ARG.match(v)
    a = m and _hhmm(m.group(1), m.group(2))
    b = m and m.group(3) and _hhmm(m.group(3), m.group(4))
    if not a or (m.group(3) and not b):
        raise ValueError(f'time «{v}» — HH:MM or HH:MM-HH:MM is needed')
    if b and b <= a:
        raise ValueError(f'the end {b} is not later than the start {a}')
    return a, b or None


def day_key(t):
    """The day list's order: open before done; with a time — by time and before those without; without a time — by
    priority. Otherwise as they stood."""
    return (0 if t['open'] else 1, 0 if t['time'] else 1, t['time'] or '', RANK.get(t['priority'], 2))


def new_id(taken):
    """A line's short id: 6 characters, lower-case Latin letters and digits, not in taken."""
    abc = string.ascii_lowercase + string.digits
    while True:
        x = ''.join(random.choice(abc) for _ in range(6))
        if x not in taken:
            return x


def problems(t):
    """What is wrong with one line (knowing nothing of the other lines)."""
    out = []
    if t['time'] and not t['day']:
        out.append('a time without a day ⏳ — which day is it for?')
    if t['start'] and t['due'] and t['start'] > t['due']:
        out.append(f'the start {t["start"]} is later than the due date {t["due"]}')
    return out
