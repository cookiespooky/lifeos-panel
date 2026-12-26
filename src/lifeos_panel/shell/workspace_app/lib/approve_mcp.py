#!/usr/bin/env python3
"""Кто отвечает Claude Code на «можно?» в режиме «с подтверждением»: MCP-сервер с одним инструментом `approve`.

Claude Code зовёт его (`--permission-prompt-tool mcp__lifeos__approve`) перед каждым действием, на которое у него нет
разрешения; сервер спрашивает оболочку (`WORKSPACE_ASK_URL`, ключ `WORKSPACE_ASK_KEY` — свой у каждого запуска
оболочки; разговор — `WORKSPACE_ASK_SID`), оболочка показывает вопрос в его чате и ждёт ответа человека. Нет ответа или нет связи — отказ.
Только stdlib; протокол — JSON-RPC построчно в stdin/stdout.
"""
import json
import os
import sys
import urllib.request

TOOL = {
    'name': 'approve',
    'description': 'Спросить человека, можно ли выполнить действие.',
    'inputSchema': {'type': 'object', 'properties': {'tool_name': {'type': 'string'}, 'input': {'type': 'object'},
                                                     'tool_use_id': {'type': 'string'}}, 'required': ['tool_name', 'input']},
}


def ask(args):
    body = json.dumps({'tool': args.get('tool_name'), 'input': args.get('input') or {}, 'id': args.get('tool_use_id') or '',
                       'sid': os.environ.get('WORKSPACE_ASK_SID', '')}).encode()
    r = urllib.request.Request(os.environ['WORKSPACE_ASK_URL'], data=body, method='POST', headers={
        'Content-Type': 'application/json', 'X-Workspace-Key': os.environ['WORKSPACE_ASK_KEY']})
    try:
        with urllib.request.urlopen(r, timeout=24 * 3600) as resp:
            d = json.loads(resp.read() or b'{}')
    except Exception as e:                                    # нет оболочки — не разрешаем
        return {'behavior': 'deny', 'message': f'оболочка не ответила: {e}'[:200]}
    if d.get('allow'):
        return {'behavior': 'allow', 'updatedInput': args.get('input') or {}}
    return {'behavior': 'deny', 'message': d.get('message') or 'человек не разрешил это действие'}


def reply(mid, result=None, error=None):
    msg = {'jsonrpc': '2.0', 'id': mid, **({'error': error} if error else {'result': result})}
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + '\n')
    sys.stdout.flush()


for line in sys.stdin:
    try:
        m = json.loads(line)
    except ValueError:
        continue
    method, mid = m.get('method'), m.get('id')
    if mid is None:                                          # уведомления ответа не ждут
        continue
    if method == 'initialize':
        reply(mid, {'protocolVersion': (m.get('params') or {}).get('protocolVersion') or '2025-06-18',
                    'capabilities': {'tools': {}}, 'serverInfo': {'name': 'lifeos', 'version': '1'}})
    elif method == 'tools/list':
        reply(mid, {'tools': [TOOL]})
    elif method == 'tools/call':
        p = m.get('params') or {}
        if p.get('name') != 'approve':
            reply(mid, error={'code': -32602, 'message': 'нет такого инструмента'})
            continue
        reply(mid, {'content': [{'type': 'text', 'text': json.dumps(ask(p.get('arguments') or {}), ensure_ascii=False)}]})
    elif method == 'ping':
        reply(mid, {})
    else:
        reply(mid, error={'code': -32601, 'message': 'нет такого метода'})
