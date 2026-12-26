"""Put into a question the content of the notes it links to.

Links in the question (the selection, the thread's paragraph or the whole note) give the note's full text without the
model's answers; `[[note#Heading]]` gives only that section, `[[note#^block]]` only that paragraph or task. A day note
is a hub of links to the day's notes, so its links open one level further. Links outside the question give names
only: the model opens them itself if needed. Private notes (the private tag of lifeos.yaml, `private.tagged`) are
never put in. Links resolve as in Obsidian: by path or by name, the nearest to the note when there are several.
Standard library only.
"""

import json
import os
import re

from .aitext import strip_ai
from .private import tagged

LINK = re.compile(r'!?\[\[([^\]|]+?)(?:\|[^\]]*)?\]\]')
BUDGET = 30000        # characters of attached text per question
PER_NOTE = 8000       # characters per note
SKIP_DIRS = {'.git', '.obsidian', '.trash', 'node_modules', 'state', '__pycache__'}


def vault_index(vault):
    """{lower-case name without .md: [relative paths]} and the set of paths."""
    by_name, paths = {}, set()
    for dp, dns, fns in os.walk(vault):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for f in fns:
            if f.endswith('.md'):
                rel = os.path.relpath(os.path.join(dp, f), vault).replace(os.sep, '/')
                paths.add(rel)
                by_name.setdefault(f[:-3].lower(), []).append(rel)
    return by_name, paths


def resolve(target, from_path, by_name, paths):
    t = target.strip().replace('\\', '/')
    if t.endswith('.md'):
        t = t[:-3]
    if '/' in t:
        cand = [p for p in paths if p[:-3].lower() == t.lower() or p[:-3].lower().endswith('/' + t.lower())]
    else:
        cand = by_name.get(t.lower(), [])
    if not cand:
        return None
    here = os.path.dirname(from_path)

    def closeness(p):   # the path shared with the current note, then the shorter
        common = os.path.commonpath([here, os.path.dirname(p)]) if here else ''
        return (-len(common), len(p))
    return sorted(cand, key=closeness)[0]


def section(text, heading):
    lines, out, level = text.split('\n'), [], None
    for line in lines:
        m = re.match(r'^(#{1,6})\s+(.*?)\s*#*\s*$', line)
        if level is None:
            if m and m.group(2).strip().lower() == heading.strip().lower():
                level = len(m.group(1)); out.append(line)
        elif m and len(m.group(1)) <= level:
            break
        else:
            out.append(line)
    return '\n'.join(out) if out else None


def block(text, block_id):
    lines = text.split('\n')
    for i, line in enumerate(lines):
        if re.search(r'\^' + re.escape(block_id) + r'\s*$', line):
            if re.match(r'^\s*([-*+]|\d+\.)\s', line):          # a list item or a task — it and what is nested under it
                indent = len(line) - len(line.lstrip())
                out = [line]
                for nxt in lines[i + 1:]:
                    if nxt.strip() and len(nxt) - len(nxt.lstrip()) > indent:
                        out.append(nxt)
                    else:
                        break
                return '\n'.join(out)
            a = i                                                # the whole paragraph
            while a > 0 and lines[a - 1].strip():
                a -= 1
            return '\n'.join(lines[a:i + 1])
    return None


def private_paths(vault):
    from core import STATE, VAULT                      # `observe build` writes the list into the vault's state
    state = STATE if os.path.realpath(vault) == os.path.realpath(VAULT) else os.path.join(vault, '.lifeos', 'state')
    try:
        with open(os.path.join(state, 'chat-settings.json'), encoding='utf-8') as f:
            deny = json.load(f)['permissions']['deny']
    except (OSError, ValueError, KeyError):
        return set()
    out = set()
    for d in deny:
        m = re.match(r'^Read\(/*(.*)\)$', d)
        if m:
            out.add(os.path.relpath('/' + m.group(1), vault).replace(os.sep, '/'))
    return out


def is_private(rel, text, private):
    return rel in private or tagged(text)


def context(vault, note_path, question, whole, journal_dirs):
    """-> (the attached notes: text for the prompt, the names mentioned outside the question)."""
    by_name, paths = vault_index(vault)
    private = private_paths(vault)
    q_links = LINK.findall(question)
    other = [l for l in LINK.findall(whole) if l not in q_links]
    seen, parts, used, cut = {note_path}, [], 0, []

    def add(target, from_path, expand_journal):
        nonlocal used
        name, _, anchor = target.partition('#')
        rel = resolve(name, from_path, by_name, paths) if name.strip() else from_path
        if not rel:
            return
        key = rel + '#' + anchor
        if key in seen or (rel in seen and not anchor):
            return
        seen.add(key)
        try:
            with open(os.path.join(vault, rel), encoding='utf-8', errors='ignore') as f:
                raw = f.read()
        except OSError:
            return
        if is_private(rel, raw, private):
            parts.append(f'### {rel}\n(private — not attached)')
            return
        text = strip_ai(raw)
        if anchor.startswith('^'):
            text = block(text, anchor[1:]) or text
        elif anchor:
            text = section(text, anchor) or text
        if len(text) > PER_NOTE:
            text = text[:PER_NOTE] + '\n…(cut: the note is longer — open it whole yourself)'
        if used + len(text) > BUDGET:
            cut.append(rel)
            return
        used += len(text)
        parts.append(f'### {rel}' + (f' — {anchor}' if anchor else '') + '\n' + text.strip())
        in_journal = any(rel.startswith(d.rstrip('/') + '/') for d in journal_dirs)
        if expand_journal and in_journal and not anchor:
            for sub in LINK.findall(text):      # a day note is a hub: its notes one level deeper
                add(sub, rel, False)

    for t in q_links:
        add(t, note_path, True)
    names = sorted({t.partition('#')[0] for t in other if t.partition('#')[0]})
    if cut:
        parts.append('(over the limit, open them yourself if needed: ' + ', '.join(sorted(set(cut))) + ')')
    return '\n\n'.join(parts), names
