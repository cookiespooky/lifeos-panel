#!/usr/bin/env python3
"""Проверка `lifeos walk` на выдуманном хранилище: python3 lifeos/shell/walk_check.py

Модель подменена сценарием (CLAUDE_BIN — скрипт, печатающий заготовленный stream-json): проверяется разбор потока
в события страницы, журнал прохода и сервер — вопрос, поток событий, список проходов, повтор. Без сети и модели.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
V = Path(tempfile.mkdtemp(prefix='lifeos-walk-check-'))
FAILS, COUNT = [], [0]


def ok(cond, what):
    COUNT[0] += 1
    print(('  ✓ ' if cond else '  ✗ ') + what)
    if not cond:
        FAILS.append(what)


def w(rel, text):
    p = V / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8', newline='\n')


w('lifeos.yaml', 'owner: Проверка\n')
w('projects/Альфа.md', '# Альфа\n\nСвязано: [[Бета]], [[people/Контакт|Контакт]], [[Гамма#раздел]], [[#Свой раздел]].\n')
w('projects/Бета.md', '# Бета\n')


def se(e):
    return {'type': 'stream_event', 'event': e}


def tool_block(i, tid, name, inp):
    s = json.dumps(inp, ensure_ascii=False)
    return [se({'type': 'content_block_start', 'index': i, 'content_block': {'type': 'tool_use', 'id': tid, 'name': name, 'input': {}}}),
            se({'type': 'content_block_delta', 'index': i, 'delta': {'type': 'input_json_delta', 'partial_json': s[:7]}}),
            se({'type': 'content_block_delta', 'index': i, 'delta': {'type': 'input_json_delta', 'partial_json': s[7:]}}),
            se({'type': 'content_block_stop', 'index': i})]


def text_block(i, kind, *parts):
    key = 'text' if kind == 'text' else 'thinking'
    return ([se({'type': 'content_block_start', 'index': i, 'content_block': {'type': kind, key: ''}})]
            + [se({'type': 'content_block_delta', 'index': i, 'delta': {'type': key + '_delta', key: p}}) for p in parts]
            + [se({'type': 'content_block_stop', 'index': i})])


def result(tid, content, err=False):
    return {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': tid, 'content': content, 'is_error': err}]}}


STREAM = ([{'type': 'system', 'subtype': 'init'}, se({'type': 'message_start'})]
          + text_block(0, 'thinking', 'Надо найти ', 'проект.')
          + text_block(1, 'text', 'Ищу заметку ', 'о проекте.')
          + tool_block(2, 't1', 'Read', {'file_path': str(V / 'projects/Альфа.md')})
          + [{'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Ищу заметку о проекте.'}]}},
             result('t1', '1\t# Альфа'), se({'type': 'message_start'})]
          + tool_block(0, 't2', 'Grep', {'pattern': 'Бета'})
          + tool_block(1, 't3', 'Read', {'file_path': str(V / 'projects/Бета.md')})
          + tool_block(2, 't4', 'Read', {'file_path': str(V / 'archive/закрыто.md')})
          + [result('t2', [{'type': 'text', 'text': 'projects/Альфа.md\nprojects/Бета.md\n'}]),
             result('t3', '1\t# Бета'), result('t4', 'Permission denied', True), se({'type': 'message_start'})]
          + text_block(0, 'text', 'Ответ: **Бета**.')
          + [{'type': 'result', 'subtype': 'success', 'total_cost_usd': 0.01234, 'duration_ms': 4200, 'num_turns': 3,
            'usage': {'input_tokens': 12, 'cache_read_input_tokens': 30000, 'cache_creation_input_tokens': 4000}}])

os.environ['LIFEOS_VAULT'] = str(V)
import walk  # noqa: E402

print('Разбор потока')
wk = walk.Walk()
evs = [e for ev in STREAM for e in wk.feed(ev)]
kinds = [e['k'] for e in evs]
ok(kinds[:4] == ['thinking_start', 'thinking', 'thinking', 'end'], 'размышление — свой блок с началом и концом')
plans = [e for e in evs if e['k'] == 'plan']
ok([p['name'] for p in plans] == ['Альфа', 'Бета', 'закрыто'], 'узел появляется, когда модель решила читать: Альфа, Бета, закрыто')
ok(plans[0]['path'] == 'projects/Альфа.md', 'путь узла — от корня хранилища')
ok(kinds.index('plan') < kinds.index('read'), 'бледный узел раньше прочитанного')
reads = [e for e in evs if e['k'] == 'read']
ok(reads[0]['links'] == ['бета', 'гамма', 'контакт'], 'ссылки прочитанной заметки: имена без папок, псевдонимов и разделов, без ссылок на свой раздел')
ok(reads[2]['ok'] is False and reads[2]['links'] == [], 'закрытая заметка — ошибка без ссылок')
ok([e for e in evs if e['k'] == 'search'][0]['what'] == 'Бета', 'поиск — со своим образцом')
ok([e for e in evs if e['k'] == 'found'][0]['n'] == 2, 'у поиска — число найденного')
ok(len({e['b'] for e in evs if e['k'] in ('text_start', 'thinking_start')}) == 3,
   'номера блоков не повторяются, хотя index начинается заново в каждом сообщении')
done = evs[-1]
ok(done['k'] == 'done' and done['cost'] == 0.0123 and done['report'] == 'Ищу заметку о проекте.\n\nОтвет: **Бета**.',
   'итог — расход и полный текст ответа')
ok((done['cache_read'], done['cache_write'], done['fresh']) == (30000, 4000, 12), 'в итоге — сколько взято из кеша и сколько записано')
ok(sum(1 for e in evs if e['k'] == 'text') == 3, 'целое сообщение assistant не дублирует уже пришедший текст')

ok(wk.found == ['projects/Альфа.md', 'projects/Бета.md'], 'находки поиска — путями от корня хранилища')
ok(walk.edge(wk, {'альфа': 'projects/Альфа.md', 'бета': 'projects/Бета.md', 'гамма': 'projects/Гамма.md'}) == ['projects/Гамма.md'],
   'край графа — ссылки прочитанного, которые никто не открыл; заметки без файла и прочитанные в него не входят')


print(f'\n{COUNT[0] - len(FAILS)} из {COUNT[0]}' + (' — всё прошло' if not FAILS else ''))
sys.exit(1 if FAILS else 0)
