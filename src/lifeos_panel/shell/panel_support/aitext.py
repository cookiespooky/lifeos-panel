"""A model's answers in notes: the callout `> [!ai] <model>` (`[!claude]` in old notes).

A note the model wrote whole carries `author: model` in its header: until the owner adopts it (removes the
property), the analysis skips all of it — `by_model`.

One rule for the whole system: the index (`index.py`, `observe.py`) and the chat server (notes attached by links)
use it. The model's text must not get into the analysis — checked by vault/check_ai_isolation.py. Stdlib only.
"""

import re

AI_CALLOUT = re.compile(r'^\s*>\s*\[!(ai|claude)\][+-]?', re.I)
QUOTE_LINE = re.compile(r'^\s*>')


AUTHOR_MODEL = re.compile(r'\A---\n(?:.*\n)*?author:[ \t]*["\']?model["\']?[ \t]*\n(?:.*\n)*?---[ \t]*(?:\n|\Z)')


def by_model(text):
    """The model wrote the whole note and the owner has not adopted it yet: `author: model` in the header."""
    return bool(AUTHOR_MODEL.match(text[:4000])) and text.find('\n---', 4) > text.find('author:')


def strip_ai(text):
    """Cut the model's answers: the [!ai]/[!claude] callout heading and every quoted line under it.
    The owner's own quotes (> without a model heading) stay."""
    out, inside = [], False
    for line in text.split('\n'):
        if AI_CALLOUT.match(line):
            inside = True
            continue
        if inside and QUOTE_LINE.match(line):
            continue
        inside = False
        out.append(line)
    return '\n'.join(out)
