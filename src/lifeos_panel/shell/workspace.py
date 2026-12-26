#!/usr/bin/env python3
"""Оболочка: страницы-заметки с представлениями данных, «Хранилище» и чат с Claude, который их пишет.

    lifeos workspace run [--port 8794]   оболочка и чат на порту; страницы и данные — на порту +1; только 127.0.0.1
    lifeos workspace check               проверить страницы: шапки, блоки, представления
    lifeos workspace where               где страницы, состояние, откуда идёт чат
    lifeos workspace refresh server|deepseek   обновить цифры сервера и сайта или баланс DeepSeek — без модели
    lifeos workspace password            пароль и код для входа извне (спросит в терминале)

Устройство (решения владельца 03.11, life/projects/life-os/decisions/decisions-2026-11-03.md): всё — заметки с типами и
правила обращения с ними; данные — по запросу страницы, без копий и пересборки; лишней инфраструктуры нет.

- **Страница — заметка `type: page`** в `workspace/` хранилища (ключ `workspace_pages`): шапка `title`, `order`, `icon`;
  тело — обычный текст и блоки ```` ```lifeos-view```` ````: имя представления первой строкой или YAML с ключом `view`
  и параметрами. Модель правит страницу как заметку — блок добавить, убрать, переставить.
- **Представление — функция данных + отрисовка.** Общие — здесь: карточки пульта Obsidian (`dashboard`, `server`,
  `site`, `deepseek`, `calendar`, `tasks`, `apps`, `money` — данные `workspace_app/lib/pult.js`), `notes` —
  список заметок папки (или всех заметок вида `type`), `note` — текст заметки, `model` — дело компании из `lifeos model`
  (цифры и тревоги, доска сделок, сводки из `STATE/model/`; заметки изменились — сначала пересчёт). Свои у хранилища — `workspace/views/<имя>.py` (данные: JSON в stdout;
  параметры блока — JSON в stdin) и `<имя>.js` (`lifeosViews['<имя>'] = (el, data, params, api) => …`); их пишет модель.
  `api`: `md`, `esc`, `open(заметка)`, `newNote()` — редактор «Новая заметка» оболочки (во входящие; ни текста, ни папки
  страница не задаёт), `toast`; в разметке то же — `data-note`, `data-new`.
  Данные отдаются **по запросу** страницы; общие — с кешем по отпечатку файлов хранилища, свои — отдельным процессом с
  пределом времени. По дороге функция проверяет заметки: найденное (`problems`) видно на странице.
- **Два порта, два источника.** На порту оболочки — меню, карточки, чат. На порту +1 — отрисовка страниц, заметок и
  «Хранилища» (только чтение, `workspace_app/vault.py`: закрытое и исключённое не видно) и данные представлений. Скрипт
  страницы до чата не достаёт; наружу — только `postMessage`: открыть заметку, перейти, действие из `ACTIONS`.
- **Чат** (`workspace_app/chat.py`: сессия, граф хода «прочитано · записано», счётчики, ссылки `[[…]]`): режим `workspace_permissions` (по умолчанию `auto`, как в VS Code), папка `workspace_cwd` — тот же запуск
  Claude Code, что в VS Code: та же папка, правила, навыки и память; разговоры у каждого свои и не связываются (04.11). Модель не правит оболочку: этот файл и `workspace_app/` ей запрещены.
- **После хода** страницы проверяются; целые — версия в git хранилища (коммит только папки страниц), сломанные — нет,
  и модель узнаёт о них в начале следующего хода. Откат — новая версия с содержимым старой.
- **Разговоры идут параллельно** (`chat.RUNS`, `TURNS`): в каждом — свой ход, свой «Стоп» и свои вопросы «можно?»
  (мост подтверждений знает свой разговор — `WORKSPACE_ASK_SID`). Проверку и версию делает ход, который закончился
  последним: пока другой ещё пишет, его недописанные страницы не проверяются и в чужую версию не попадают. Дайджест —
  один на всех. Вид чата — `workspace_chat`: `tabs` (по умолчанию) — разговор вкладкой рядом со страницами, `panel` —
  прежняя панель справа.
- **Дайджест — только после галочек** разделов — источников `lifeos collect --list`, подключённых в хранилище; **по
  расписанию** — настройка (`WS/settings.json`, по умолчанию выключено), отдельным разговором.
- **Цифры «Сегодня» обновляются без модели**: кнопка в карточке — действие из `ACTIONS` (`collect.js`), после него
  страницы перерисовывают карточки пульта на месте, не перезагружаясь. Модель берёт готовое (`server/*.md`,
  `server/snapshot.json`) и сама обновляет только при дайджесте или по просьбе — `lifeos workspace refresh`.
- **Заметки с пульта** (`workspace_app/edit.py`) — единственная запись в хранилище по руке человека: «Новая заметка»
  кладёт мысль во входящие, как бот, без модели и разбора; «Изменить» у заметки открывает её текст в редакторе оболочки, правка сохраняется сама.
  Файл к заметке (📎, вставка, перетаскивание) — в `<папка заметки>/files/` (`edit.attach`), ссылку в текст вставляет редактор.
  Свойства в редакторе — строками «имя — значение», как в Obsidian (`shell.js`, `fmBlocks`/`fmWrite`): нетронутое уходит
  байт в байт, вложенное правится текстом YAML, служебные (`note_meta`, `vault.META`) спрятаны; «---» первой строкой — новое
  свойство. В просмотре — список пунктами, вложенное с отступом, внизу «Связи»: на что ссылается и кто ссылается сюда.
  Только порт оболочки, только видное в «Хранилище» и не в папках со своим писателем, только если заметка не
  менялась с открытия. Редактор рисует оболочка; страница лишь просит его открыть (`workspace-edit`).
- **Без связи** (решение владельца 08.11 — отдельного режима «Мак не в сети» нет): оболочка открывается из своей копии
  последнего состояния в телефоне (`shell.js`, `state`: меню, страницы, настройки чата — без сообщений и списка
  разговоров) и обновляется в фоне; вид — из кеша телефона (`static/sw.js`), сеть молчит дольше 4 с — из кеша сразу.
  Нет связи — видно старое; новая заметка и правка пишутся как обычно и ждут на телефоне (черновик, очередь `queue` с
  номером — без повторов, правки `edits` с версией, от которой правили), связь вернулась — уходят сами; заметка с тех
  пор менялась — отказ, как любой правке. Что со связью — строкой в карточке «Сервер» (`workspace-link` страницам).
  Чтение `/api/` — с пределом 25 с (дайджест — 70 с). Вид — с номером версии в ссылках (`?v=`, `with_versions`).
  Страницы (`page/sw.js`, `page.js`): вид — без входа и в кеше телефона, последние данные — копией у адреса страниц;
  страница открывается из копии и подменяется свежей, свежее не пришло — «данные от …» и повтор, когда связь
  вернётся; вход истёк — просит у оболочки билет (`workspace-auth`).
- **Что открыть при входе** — «Сегодня», чат или новая заметка: `start` в `WS/settings.json`, одно на все устройства.
- Social pages and post controls require workspace_social: yes. The optional refresh-metrics
  action calls only the vault's fixed CLI command when workspace_refresh_metrics: yes.
- **Настройки — вкладка оболочки, не страница**: старт, расписание дайджеста, интеграции, сайт (адрес, счётчик, ссылки,
  метрики, снимок сервера), модели (меню чата и модель по ключу), версии страниц, входы. Интеграции —
  `workspace_app/settings.py`: пишется только названное в `items()`, секрет наружу не отдаётся (страница
  знает лишь «задан»). Рисует их сама оболочка на своём порту — скрипт страницы до них не достаёт.
- **Модель и режим действий выбираются в чате** (`WS/chat-prefs.json`): модель — псевдоним Claude Code или по
  умолчанию; какие псевдонимы в меню, в каком порядке и какая модель за «по умолчанию» — вкладка «Модели» настроек
  (`models` в `WS/settings.json`; не задано — все и `workspace_model`); режим «авто» (`workspace_permissions`) или «с подтверждением» — `manual` и `--permission-prompt-tool`:
  Claude Code спрашивает `lib/approve_mcp.py`, тот — оболочку (ключ свой у каждого запуска), оболочка — человека
  в чате. Нет ответа за `ASK_WAIT` секунд, «стоп» или нет связи — отказ. Правила `deny` (код оболочки) действуют в
  обоих режимах.
- **Вложения** — файлы из поля ввода кладутся в `WS/uploads/` (вне хранилища и git), модели уходят их пути.
- `/api` оболочки — с заголовком `X-Workspace` и своим `Origin`; чужой `Host` — отказ на обоих портах.
- **Извне** (через туннель и nginx: `workspace_domain` — оболочка, `workspace_pages_domain` — страницы) — только после
  входа. Имён может быть несколько (`workspace_domain: [os.example.ru:8443, lifeos.example.ru]` и страницы — тем же
  порядком): пары по порядку, у каждого запроса источники — своей пары (пока новый вход проверяют, прежний работает);
  первая пара — основная. Вход — пароль и код (`workspace_auth.py`, `lifeos workspace password`); без настроенного входа извне не пускает вовсе.
  Туннель ведёт на свои порты Мака (порт оболочки +2 и +3): там **любой** запрос — извне, со входом, даже без
  заголовков (иначе программа на самом сервере, зайдя на 127.0.0.1 туннеля, сошла бы за Мак). На портах самого Мака
  извне — запрос с заголовками прокси (`X-Forwarded-For`, `X-Lifeos-Remote`) или с чужим именем. Страницам — билет оболочки и своя cookie; CSP не даёт
  скрипту страницы ни слать данные наружу (`connect-src 'self'`), ни встраивать оболочку в чужую рамку.
  Исключение одно — оболочке (не страницам) `connect-src` на адрес `stats_url`: она сама спрашивает сервис статистики
  (`stats_target`, `shell.js` `pollStats`), чтобы виджеты сервера были свежими и без Мака.
- **Новый вход извне** (Автор, 20.11): удачный вход — запись (`workspace_auth.py`, `logins.json`), карточка «Новый вход»
  (представление `logins`, первое на «Сегодня»), пуш на другие устройства (`webpush.py`: пуш пустой, текст сервис-воркер
  берёт у `/api/push/last`; подписка — «Настройки → Входы» или страница входа) и сообщение владельцу через бота
  (`lifeos bot say`, если бот подключён: `bot_host`). Тап по карточке — вкладка оболочки `login:<id>` (рисует оболочка,
  не страница): данные входа, «Это я» и «Это не я». «Это не я» закрывает сессию входа, проверяет журнал и другие входы
  и шлёт итог в бот; итог — там же, на вкладке. Отмечает только оболочка (`/api/login/mark`), страница лишь просит.
"""
import argparse
import datetime
import hashlib
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from runtime_cli import parser as runtime_parser, prepare

if __name__ == '__main__':
    prepare('workspace')

import yaml

from core import CLI, CLI_RUN, CONF, OWNER, VAULT, cfg, agentbin, hub_status, private, tasklines, view_environment, run_cli  # noqa: E402
from core import STATE as VSTATE  # noqa: E402
import workspace_auth as auth  # noqa: E402
import webpush  # noqa: E402
from workspace_app import automation, chat, edit, guard, socialpage, tasks, vault  # noqa: E402
from workspace_app import settings as integ  # noqa: E402

HERE = Path(__file__).resolve().parent
APP = HERE / 'workspace_app'
SHELL_FILES = (Path(__file__).resolve(), HERE / 'core.py', HERE / 'runtime_cli.py', HERE / 'panel_support', HERE / 'view_api', APP,
               HERE.parent / '__main__.py', HERE.parent / '__init__.py', HERE.parent / 'obsidian_plugin', HERE.parent / 'remote')
LIB = {                                                # /lib/ на порту страниц — только этот список
    'tokens.css': APP / 'static' / 'tokens.css',
    'theme.js': APP / 'static' / 'theme.js',
    'lod.css': APP / 'lib' / 'lod.css',
    'main.js': HERE.parent / 'obsidian_plugin' / 'main.js',
    'styles.css': HERE.parent / 'obsidian_plugin' / 'styles.css',
    'shim.js': APP / 'lib' / 'shim.js',
    'page.js': APP / 'page' / 'page.js',
    'page.css': APP / 'page' / 'page.css',
}
COLLECT = APP / 'lib' / 'collect.js'

# Вид (стили, скрипты, шрифты) телефон держит у себя: HTML отдаётся с номером версии в каждой ссылке на /app/ и /lib/
# (`?v=` — отпечаток файла), файл с номером кешируется насовсем — новая версия придёт под новым номером. HTML и данные
# не кешируются никогда. Шрифты зовутся из CSS без номера — им месяц.
ASSET_REF = re.compile(r'((?:href|src)=")(/(?:app|lib)/[^"?#]+)(")')
_VER = {}


def asset_path(url):
    if url.startswith('/app/'):
        return Base.under(None, APP / 'static', url[5:])
    if url.startswith('/lib/fonts/'):
        return Base.under(None, APP / 'static' / 'fonts', url[11:])
    if url.startswith('/lib/'):
        return LIB.get(url[5:])
    return None


def asset_version(p):
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key not in _VER:
        _VER[key] = hashlib.sha256(p.read_bytes()).hexdigest()[:10]
    return _VER[key]


def with_versions(html):
    def sub(m):
        p = asset_path(m.group(2))
        return m.group(0) if not p or not p.is_file() else f'{m.group(1)}{m.group(2)}?v={asset_version(p)}{m.group(3)}'
    return ASSET_REF.sub(sub, html)
SLUG = re.sub(r'[^\w.-]+', '-', str(VAULT)).strip('-')


def _where(key, env, default):
    v = os.environ.get(env) or cfg.get(key)
    if not v:
        return default
    p = Path(os.path.expanduser(str(v[0] if isinstance(v, list) else v)))
    return (p if p.is_absolute() else VAULT / p).resolve()


PAGES = _where('workspace_pages', 'LIFEOS_WORKSPACE_PAGES', VAULT / 'workspace')
LOCAL = PAGES / 'views'
WS = _where('workspace_dir', 'LIFEOS_WORKSPACE', Path.home() / '.local' / 'share' / 'lifeos' / 'workspace' / SLUG)
SETTINGS = WS / 'settings.json'
PREFS = WS / 'chat-prefs.json'                         # модель и режим действий чата
UPLOADS = WS / 'uploads'                               # вложения из поля ввода — вне хранилища
DIGESTS = WS / 'digests'                               # сводки сборщиков для модели — вне хранилища и git: в них переписка
DIGEST_WAIT = int(cfg.get('workspace_digest_wait') or 90)   # сколько ждать раздел, дальше — «не дождались»
DIGEST_RUN = {'proc': None, 'stopped': False}             # идущий сбор дайджеста — его останавливает «Стоп»
# Идущий дайджест — от сбора до конца хода модели: разговор и что сейчас (для шапки, страниц и подхвата). Нажали
# «Дайджест», когда он уже идёт, — оболочка открывает тот разговор, а не запускает второй.
DIGEST = {'sid': None, 'status': '', 'at': 0}
STATE = WS / 'state'                                   # память инструментов (баланс DeepSeek), вне хранилища
CWD = _where('workspace_cwd', 'LIFEOS_WORKSPACE_CWD', VAULT)
MODE = str(cfg.get('workspace_permissions') or 'auto')
BUDGET = cfg.get('workspace_budget')
MODEL = str(cfg.get('workspace_model') or '')
PAGE_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,40}')
NAME = re.compile(r'[a-z][a-z0-9-]{0,40}')
PULT = ('dashboard', 'server', 'site', 'deepseek', 'calendar', 'tasks', 'apps', 'money', 'system')   # карточки пульта Obsidian; system — жизненные показатели
SHARED = PULT + ('notes', 'note', 'model', 'task', 'logins')
ACTIONS = {'refresh-server': 'сервер и сайт обновлены', 'refresh-deepseek': 'баланс DeepSeek обновлён'}
if str(cfg.get('workspace_refresh_metrics', '')).lower() == 'yes':
    ACTIONS['refresh-metrics'] = 'Metrics refreshed'
LOCAL_TIMEOUT = 20
MODELS = (('', 'по умолчанию'), ('fable', 'Fable'), ('opus', 'Opus'), ('sonnet', 'Sonnet'), ('haiku', 'Haiku'))
PROVIDERS = (('codex', 'Codex'), ('claude', 'Claude Code'))
UPLOAD_MAX = 25 * 1024 * 1024
ASK_WAIT = 900                                         # сколько ждать «разрешить» человека, потом — отказ
ASK = {'key': secrets.token_urlsafe(24), 'port': 0}    # ключ моста подтверждений; свой у каждого запуска
ASKS = {}                                              # id → вопрос модели, который ждёт человека


def _names(key):
    v = cfg.get(key) or []
    return [x for x in (str(y).strip() for y in (v if isinstance(v, list) else [v])) if x]


# Оболочка извне (например os.example.ru) и её страницы — другое имя, другой источник. Списком — несколько входов:
# пары «оболочка, страницы» по порядку, первая — основная. Имя может быть с портом (os.example.ru:8443 — вход не на 443):
# источники — с портом, сверка имени запроса — без него. Страниц меньше, чем оболочек, — у лишних оболочек страниц нет.
_PD = _names('workspace_pages_domain')
PAIRS = [(d, _PD[i] if i < len(_PD) else '') for i, d in enumerate(_names('workspace_domain'))]


def bare_host(domain):
    """`имя:порт` → `имя`; имя без порта — как есть."""
    name, _, port = domain.rpartition(':')
    return name.lower() if name and port.isdigit() else domain.lower()
AUTH = auth.Store(CONF, WS, OWNER)
EVERY = (0, 1, 2, 3, 4, 6, 8, 12, 24)
START = ('today', 'chat', 'note')                     # что открыть при входе — настройка оболочки
THEME = ('auto', 'light', 'dark')                     # тема оболочки и страниц; auto — как в системе
DIGEST_ASK = re.compile(r'(?i)^\W*(дайджест|что нового|разбери инбокс|посмотри телеграм|телеграм и почту|всё полностью|обнови тредс)\b')
BLOCK = re.compile(r'(?ms)^```lifeos-view[ \t]*\n(.*?)^```[ \t]*$')
LOCK = threading.Lock()                                # settings.json, git, «сломанное» после хода
BROKEN = {'note': ''}
TURNS = set()                                          # идущие ходы — от начала до сохранения версии после ответа
TURN_LOCK = threading.Lock()                           # начало хода и проверка с версией после последнего
CHAT_VIEW = 'panel' if str(cfg.get('workspace_chat') or '').strip() == 'panel' else 'tabs'   # разговоры вкладками или панелью


def busy():
    """Разговоры, в которых идёт ход."""
    return sorted(set(chat.busy()) | TURNS)


# --- новый вход: карточка на «Сегодня», пуш, бот; «это я» / «это не я» (workspace_auth.Store.mark) ---
PUSH = webpush.Keys(CONF)


def ua_short(ua):
    ua = str(ua or '')
    os_ = ('iPhone' if 'iPhone' in ua else 'iPad' if 'iPad' in ua else 'Android' if 'Android' in ua
           else 'Mac' if 'Mac OS' in ua else 'Windows' if 'Windows' in ua else 'Linux' if 'Linux' in ua else '')
    br = ('Яндекс Браузер' if 'YaBrowser' in ua else 'Edge' if 'Edg/' in ua else 'Firefox' if 'Firefox' in ua
          else 'Chrome' if ('Chrome' in ua or 'CriOS' in ua) else 'Safari' if 'Safari' in ua else '')
    return ' · '.join(x for x in (os_, br) if x) or 'браузер'


def login_what(rec):
    """Одной строкой: чей вход, откуда, когда — для карточки, пуша и бота."""
    when = time.strftime('%d.%m %H:%M', time.localtime(rec.get('at', 0)))
    where = [f'устройство {rec["device"]}' if rec.get('device') else ua_short(rec.get('ua')),
             f'адрес {rec["ip"]}' if rec.get('ip') else '']
    return f'{rec.get("user") or "вход"} · ' + ' · '.join(x for x in where if x) + f' · {when}'


def push_contact():
    if cfg.get('workspace_push_contact'):
        return str(cfg['workspace_push_contact'])
    return f'https://{bare_host(PAIRS[0][0])}' if PAIRS else 'mailto:lifeos@localhost'


def bot_on():
    return bool(cfg.get('bot_host') or os.environ.get('LIFEOS_BOT_LOCAL'))


def bot_say(text):
    """Владельцу через бота компании (`lifeos bot say`), если бот подключён; ошибка — в журнал оболочки, не наружу."""
    if not bot_on():
        return 'бот не подключён'
    try:
        p = subprocess.run([*CLI_RUN, 'bot', 'say', text], cwd=VAULT, capture_output=True, text=True, timeout=90,
                           env=dict(os.environ, LIFEOS_VAULT=str(VAULT)), encoding='utf-8')
    except (OSError, subprocess.TimeoutExpired) as e:
        print('бот: ' + str(e)[:200], file=sys.stderr)
        return 'бот не ответил'
    if p.returncode:
        print('бот: ' + (p.stderr or p.stdout).strip()[-200:], file=sys.stderr)
        return 'бот не принял'
    return 'ok'


def push_all(skip=''):
    """Пустой пуш на все подписки, кроме сессии skip; умершие подписки забываются."""
    for ep in AUTH.push_targets(skip):
        r = webpush.send(PUSH, ep, push_contact())
        if r == 'gone':
            AUTH.push_remove(ep)
        elif r != 'ok':
            print('пуш: ' + r, file=sys.stderr)


def announce_login(rec):
    """Новый вход: карточки перерисовать, пуш на другие устройства, сообщение в бот. Отдельным потоком."""
    HUB.send('data', {'all': True})
    push_all(skip=rec['id'])
    bot_say(f'🔐 Новый вход в пульт: {login_what(rec)}.\n'
            'Не вы — на другом своём устройстве: «Сегодня» → «Новый вход» → «Это не я».')


def announce_not_mine(rec):
    c = rec.get('check') or {}
    by = rec.get('by') or {}
    lines = [f'⚠️ Вход отмечен «это не я»: {login_what(rec)}.',
             ('Сессия закрыта.' if rec.get('closed') else 'Сессия уже была закрыта.')
             + (f' Отметил: {by["user"]}' + (f', {by["device"]}' if by.get('device') else '') + '.' if by.get('user') else ''),
             f'Проверка за {c.get("days", auth.CHECK_DAYS)} дн.: неудачных попыток — {c.get("fails", 0)}'
             + (' (' + ', '.join(f'{ip} ×{n}' for ip, n in c.get('fail_from') or []) + ')' if c.get('fail_from') else '')
             + f'; входов «{rec.get("user")}» — {c.get("logins", 0)}; других открытых — {len(c.get("others") or [])}'
             + f'; неподтверждённых — {len(c.get("unconfirmed") or [])}.']
    lines += [a.replace('`', '') for a in c.get('advice') or []]
    bot_say('\n'.join(lines))

chat.STORE = WS / 'sessions.json'                      # разговоры оболочки
chat.LIMITS = WS / 'limits.json'
chat.PROMPT = WS / 'prompt.md'                         # промпт оболочки — собирается при запуске (render_prompt)
automation.STORE = WS / 'automation-events.jsonl'      # обезличенные повторяемые действия модели


class Refuse(Exception):
    pass


# --- страницы --------------------------------------------------------------------------------------------------

def split_note(text):
    m = re.match(r'---\n(.*?)\n---\n?', text, re.S)
    if not m:
        return {}, text
    meta = yaml.safe_load(m.group(1)) or {}
    if not isinstance(meta, dict):
        raise ValueError('шапка — не словарь')
    return meta, text[m.end():]


def parse_block(src):
    """Блок lifeos-view → {'view': имя, параметры…}. Имя одной строкой или YAML с ключом view."""
    data = yaml.safe_load(src) if src.strip() else None
    if isinstance(data, str):
        data = {'view': data.strip()}
    if not isinstance(data, dict) or not data.get('view'):
        raise ValueError('в блоке нет view')
    data['view'] = str(data['view']).strip()
    return data


def known_view(name):
    return name in SHARED or (NAME.fullmatch(name) and (LOCAL / f'{name}.py').is_file() and (LOCAL / f'{name}.js').is_file())


def read_page(f):
    """{id, title, order, icon, segments, error}: сегменты — текст Markdown и блоки представлений."""
    p = {'id': f.stem, 'title': f.stem, 'order': 100, 'icon': '', 'sidebar': True, 'note': f.relative_to(VAULT).as_posix(), 'segments': [], 'error': ''}
    try:
        meta, body = split_note(f.read_text(encoding='utf-8'))
    except (ValueError, yaml.YAMLError, OSError) as e:
        p['error'] = f'шапка не читается: {str(e).splitlines()[0][:120]}'
        return p
    if meta.get('type') != 'page':
        return None
    if not PAGE_ID.fullmatch(f.stem):
        p['error'] = 'имя заметки — только строчные латинские буквы, цифры и дефис (это адрес страницы)'
        return p
    p['title'] = str(meta.get('title') or f.stem).strip()[:40]
    p['sidebar'] = meta.get('sidebar') is not False
    p['icon'] = str(meta.get('icon') or '')[:20]
    try:
        p['order'] = float(meta.get('order', 100))
    except (TypeError, ValueError):
        p['error'] = 'order — число'
    errors, at = [], 0
    for m in BLOCK.finditer(body):
        if body[at:m.start()].strip():
            p['segments'].append({'md': body[at:m.start()]})
        try:
            b = parse_block(m.group(1))
            if not known_view(b['view']):
                errors.append(f'нет представления «{b["view"]}»')
            p['segments'].append({'block': b})
        except (ValueError, yaml.YAMLError) as e:
            errors.append(f'блок не читается: {str(e).splitlines()[0][:100]}')
        at = m.end()
    if body[at:].strip():
        p['segments'].append({'md': body[at:]})
    p['error'] = p['error'] or '; '.join(errors)
    return p


def pages():
    out = []
    for f in sorted(PAGES.glob('*.md')) if PAGES.is_dir() else []:
        if not f.name.startswith(('.', '_')) and (p := read_page(f)):
            out.append(p)
    return sorted(out, key=lambda p: (p['order'], p['title']))


def check_local():
    """Свои представления: оба файла на месте и Python компилируется. `_имя.py` — общий модуль своих представлений
    (`from _summary import …`), не представление: пары .js и имени-адреса у него нет, проверяется только компиляция —
    как `_…` среди страниц, которые `pages()` пропускает."""
    errs = []
    for py in sorted(LOCAL.glob('*.py')) if LOCAL.is_dir() else []:
        if py.stem.startswith('_'):
            try:
                compile(py.read_text(encoding='utf-8'), str(py), 'exec')
            except SyntaxError as e:
                errs.append(f'views/{py.name}, строка {e.lineno}: {e.msg}')
            continue
        if not NAME.fullmatch(py.stem):
            errs.append(f'views/{py.name}: имя — строчные латинские буквы, цифры, дефис')
            continue
        try:
            compile(py.read_text(encoding='utf-8'), str(py), 'exec')
        except SyntaxError as e:
            errs.append(f'views/{py.name}, строка {e.lineno}: {e.msg}')
        if not py.with_suffix('.js').is_file():
            errs.append(f'views/{py.stem}: нет {py.stem}.js')
    return errs


def problems_now():
    """Что сломано в страницах и своих представлениях — для человека и для модели."""
    return [f'«{p["title"]}» — {p["error"]}' for p in pages() if p['error']] + check_local()


# --- данные представлений ---------------------------------------------------------------------------------------

_CACHE = {}


def fingerprint():
    """Отпечаток хранилища: число и время изменения заметок и файлов, которые читает пульт. ~0,1 с на 2,5 тыс. файлов."""
    n, top = 0, 0.0
    for root, dirs, files in os.walk(VAULT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', '__pycache__')]
        for f in files:
            if f.endswith(('.md', '.json', '.yaml')):
                try:
                    t = os.stat(os.path.join(root, f)).st_mtime
                except OSError:
                    continue
                n += 1
                top = max(top, t)
    plugin = VAULT / '.obsidian' / 'plugins' / 'lifeos-chat' / 'data.json'
    memo = STATE / 'memo.json'                         # баланс DeepSeek — вне хранилища; обновлённый из чата тоже виден
    return n, top, plugin.stat().st_mtime if plugin.exists() else 0, memo.stat().st_mtime if memo.exists() else 0


def cached(key, build):
    fp = fingerprint()
    hit = _CACHE.get(key)
    if hit and hit[0] == fp:
        return hit[1]
    value = build()
    _CACHE[key] = (fp, value)
    return value


DUE = re.compile(r'📅\s*(\S+)')
LINK = re.compile(r'\[\[([^\]|#]+)')
CODE = re.compile(r'`[^`\n]*`')


def names():
    """На что можно сослаться [[…]]: заметка — по имени без .md и с ним, остальной файл (pdf, картинка) — по имени."""
    def build():
        out = set()
        for _, _, fs in os.walk(VAULT):
            for f in fs:
                out.add(f.lower())
                if f.endswith('.md'):
                    out.add(f[:-3].lower())
        return out
    return cached('names', build)


def task_problems(tasks):
    """Ошибки в строках задач: срок не дата, ссылка на заметку, которой нет, одна открытая задача в двух местах, время
    без дня ⏳, повторённый 🆔 и ⛔ на id, которого нет."""
    out, seen, known, copies, ids, deps = [], {}, names(), {}, {}, []
    for t in tasks:
        raw, where = t['raw'], f'{t["file"]}:{t["line"] + 1}'
        if '(конфликт' in t['file']:                    # копия синка — одной строкой, а не сотней повторов; сводит владелец
            copies[t['file']] = copies.get(t['file'], 0) + 1
            continue
        for d in DUE.findall(raw):
            try:
                datetime.date.fromisoformat(d[:10])
            except ValueError:
                out.append({'where': where, 'what': f'срок «{d}» — не дата'})
        for n in LINK.findall(CODE.sub('', raw)):     # [[…]] внутри `кода` — пример, а не ссылка
            if Path(n.strip()).name.lower() not in known:
                out.append({'where': where, 'what': f'ссылка на заметку, которой нет: [[{n.strip()}]]'})
        x = tasklines.parse(raw)
        if x:
            out += [{'where': where, 'what': w} for w in tasklines.problems(x)]
            if x['id']:
                if x['id'] in ids:
                    out.append({'where': where, 'what': f'🆔 {x["id"]} уже есть в {ids[x["id"]]}'})
                ids.setdefault(x['id'], where)
            deps += [(where, d) for d in x['deps']]
        if re.match(r'^\s*[-*] \[ \]', raw):
            key = re.sub(r'\s+', ' ', re.sub(r'[⏫🔼🔽⏬🔺]|📅\s*\S+|#[\w-]+', '', raw.split(']', 1)[1])).strip().lower()
            if len(key) > 10:
                if key in seen and seen[key] != t['file']:
                    out.append({'where': where, 'what': f'та же открытая задача есть в {seen[key]}'})
                seen.setdefault(key, t['file'])
    out += [{'where': w, 'what': f'⛔ {d} — задачи с таким 🆔 нет'} for w, d in deps if d not in ids]
    return [{'where': f, 'what': f'копия после конфликта синка ({n} задач) — свести с основной заметкой'} for f, n in copies.items()] + out[:50]


def pult():
    def build():
        p = subprocess.run(['node', str(COLLECT), 'data', str(VAULT)], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, WORKSPACE_STATE=str(STATE)), encoding='utf-8')
        if p.returncode:
            raise Refuse('данные пульта не собрались: ' + p.stderr.strip()[-300:])
        d = json.loads(p.stdout)
        d['vaultName'] = VAULT.name
        try:
            d['dailyFolder'] = json.loads((VAULT / '.obsidian' / 'daily-notes.json').read_text(encoding='utf-8')).get('folder') or 'journal'
        except (OSError, ValueError):
            d['dailyFolder'] = 'journal'
        d['problems'] = task_problems(d.get('tasks') or [])
        # копия после конфликта синка — не задачи, а то, что надо свести (о ней — в проверке выше); пункты в чужих
        # материалах (`…/files/…`: аудит, план заказчика) — не задачи владельца
        d['tasks'] = [t for t in d.get('tasks') or [] if '(конфликт' not in t['file'] and '/files/' not in '/' + t['file']]
        return d
    return cached('pult', build)


def notes_data(params):
    """Список заметок: папка `in` (или всё хранилище), `type`, `limit`; без текста — только то, что нужно списку."""
    where = str(params.get('in') or '').strip('/')
    root = (vault.ROOT / where).resolve() if where else vault.ROOT
    if not root.exists() or (root != vault.ROOT and not vault.shown(root)):
        raise Refuse(f'нет папки «{where}»')
    want, limit = params.get('type'), min(int(params.get('limit') or 200), 2000)
    out, problems = [], []
    for f in sorted(root.rglob('*.md')) if root.is_dir() else [root]:
        if not vault.shown(f) or f.name.startswith('_'):
            continue
        rel = f.relative_to(vault.ROOT).as_posix()
        text = f.read_text(encoding='utf-8', errors='replace')
        try:
            meta, body = split_note(text)
        except (ValueError, yaml.YAMLError) as e:
            problems.append({'where': rel, 'what': f'шапка не читается: {str(e).splitlines()[0][:80]}'})
            meta, body = {}, re.sub(r'\A---\n.*?\n---\n?', '', text, flags=re.S)
        if want and meta.get('type') != want:
            continue
        h1 = re.search(r'(?m)^# (.+)$', body)
        out.append({'path': rel, 'title': str(meta.get('title') or (h1.group(1).strip() if h1 else f.stem)),
                    'type': meta.get('type'), 'updated': str(meta.get('updated') or meta.get('created') or '')[:10],
                    'mtime': int(f.stat().st_mtime)})
    out.sort(key=lambda x: -x['mtime'])
    return {'notes': out[:limit], 'total': len(out), 'problems': problems}


MODEL_SECTIONS = ('Сегодня', 'Сделки', 'Деньги', 'База')     # сводки `lifeos model`: STATE/model/<имя>.md, не в хранилище
MODEL_LOCK = threading.Lock()


def model_stale(summary):
    """Пересчёт нужен, если подсчёта нет, он был не сегодня или какая-то заметка новее его. Свои страницы оболочки
    и сводки-заметки (`model_notes`) не в счёт: их не пишет человек, а сводки пишет сам пересчёт."""
    try:
        at = summary.stat().st_mtime
    except OSError:
        return True
    if datetime.date.fromtimestamp(at) != datetime.date.today():
        return True
    notes = str(cfg.get('model_notes') or '').strip().strip('/')   # сводки-заметки пишет сам пересчёт
    skip = {(VAULT / notes / f'{n}.md') for n in MODEL_SECTIONS} if notes else set()
    for root, dirs, files in os.walk(VAULT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and Path(root, d) != PAGES]
        for f in files:
            p = Path(root, f)
            if f.endswith('.md') and p not in skip and p.stat().st_mtime > at:
                return True
    return False


def model_data(params):
    """Дело компании (`lifeos model`): `show` — `today` (цифры и тревоги), `board` (доска сделок) или сводка
    («Сегодня», «Сделки», «Деньги», «База») текстом. Данные — `STATE/model.json` и `STATE/model/` хранилища; заметки
    изменились — сначала пересчёт (`lifeos model`: он единственный пишет вычисленные блоки и сводки). Ошибки в заметках,
    из-за которых пересчёт ничего не записал, — в `problems`, а данные остаются от прошлого подсчёта."""
    if not (VAULT / 'settings.md').is_file():
        raise Refuse('это хранилище не ведёт дело типовыми заметками: нет settings.md (lifeos model)')
    summary, problems = VSTATE / 'model.json', []
    with MODEL_LOCK:
        if model_stale(summary):
            p = subprocess.run([*CLI_RUN, 'model'], capture_output=True, text=True, timeout=120,
                               cwd=VAULT, env=dict(os.environ, LIFEOS_VAULT=str(VAULT)), encoding='utf-8')
            if p.returncode:
                for line in p.stdout.splitlines():            # при ошибках model печатает только их: «заметка: что не так»
                    where, _, what = line.partition(': ')
                    if what:
                        problems.append({'where': where if where.endswith('.md') else where + '.md', 'what': what})
                problems = problems[:50] or [{'where': 'settings.md', 'what': 'пересчёт не прошёл: ' + p.stderr.strip()[-200:]}]
    show = str(params.get('show') or 'today')
    if show in MODEL_SECTIONS:
        f = VSTATE / 'model' / f'{show}.md'
        try:
            text = f.read_text(encoding='utf-8')
        except OSError:
            raise Refuse(f'сводки «{show}» ещё нет: ' + (problems[0]['what'] if problems else 'lifeos model не запускался'))
        return {'kind': 'md', 'name': show, 'text': text, 'fm': [],
                'at': f'{datetime.datetime.fromtimestamp(f.stat().st_mtime):%d.%m.%Y %H:%M}', 'show': show, 'problems': problems}
    if show not in ('today', 'board'):
        raise Refuse('show — today, board или ' + ', '.join(MODEL_SECTIONS))
    try:
        d = json.loads(summary.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise Refuse('подсчёта ещё нет: ' + (problems[0]['what'] if problems else 'lifeos model не запускался'))
    keep = ('today', 'kpi', 'alerts', 'tasks') if show == 'today' else ('today', 'deals', 'stages', 'won', 'lost')
    for w in d.get('warnings') or []:                 # замечания пересчёта: он прошёл, но заметку стоит поправить
        where, _, what = w.partition(': ')
        problems.append({'where': where + '.md', 'what': what})
    return {**{k: d.get(k) for k in keep}, 'show': show, 'problems': problems[:50]}


def local_data(name, params):
    """Своё представление хранилища — отдельным процессом: параметры в stdin, JSON из stdout, предел времени."""
    py = LOCAL / f'{name}.py'
    if not NAME.fullmatch(name) or not py.is_file():
        raise Refuse(f'нет представления «{name}»')
    env = view_environment()
    try:
        p = subprocess.run([sys.executable, str(py)], input=json.dumps(params, ensure_ascii=False, default=str),
                           capture_output=True, text=True, cwd=VAULT, env=env, timeout=LOCAL_TIMEOUT, encoding='utf-8')
    except subprocess.TimeoutExpired:
        raise Refuse(f'представление «{name}» не ответило за {LOCAL_TIMEOUT} с')
    if p.returncode:
        raise Refuse(f'представление «{name}» упало: ' + p.stderr.strip()[-400:])
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise Refuse(f'представление «{name}» вернуло не JSON')


def view_data(name, params, me=''):
    if name in PULT:
        return pult()
    if name == 'logins':                                 # новые входы извне — карточка «Новый вход»; отмечает оболочка
        new = [x for x in AUTH.logins('new') if x['id'] != me]   # вошедший свою карточку не видит
        return {'logins': [{**x, 'what': login_what(x)} for x in new[:5]], 'total': len(new)}
    if name == 'notes':
        return notes_data(params)
    if name == 'model':
        return model_data(params)
    if name == 'task':                                   # карточка задачи — только чтение; правит оболочка (/api/task/*)
        try:
            return tasks.card(params)
        except edit.Refuse as e:
            raise Refuse(str(e))
    if name == 'note':
        found = vault.read(str(params.get('path') or ''))
        if not found:
            raise Refuse('такой заметки нет')
        return found
    return local_data(name, params)


def resolve(name):
    """[[имя]] → путь заметки или файла в хранилище, если он один и виден. Файл — с расширением в ссылке
    (`[[files/…/фото.png]]` или `[[фото.png]]`, как в Obsidian): его открывает «Хранилище» — картинку и PDF показом,
    остальное — кнопкой «Скачать» (Пример 27.11: картинка по ссылке давала «заметка не найдена»)."""
    name = str(name or '').split('|')[0].split('#')[0].strip()
    if not name:
        return None
    for c in (name, name + '.md'):
        if p := vault.safe(c):
            return p.relative_to(vault.ROOT).as_posix()

    def index():
        out = {}
        for r, ds, fs in os.walk(VAULT):
            ds[:] = [d for d in ds if not d.startswith('.')]
            for f in fs:
                key = f[:-3] if f.endswith('.md') else f
                out.setdefault(key.lower(), []).append(os.path.relpath(os.path.join(r, f), VAULT).replace(os.sep, '/'))
        return out
    key = Path(name).name.lower()
    hits = [h for h in cached('index', index).get(key, []) if vault.safe(h)]
    if not hits and Path(key).suffix not in ('', '.md'):   # отпечаток видит только заметки — новый файл ищется заново
        _CACHE['index'] = (fingerprint(), found := index())
        hits = [h for h in found.get(key, []) if vault.safe(h)]
    return hits[0] if len(hits) == 1 else None


def action(name, auto=False):
    if name not in ACTIONS:
        raise Refuse('нет такого действия')
    if name == 'refresh-metrics':
        try:
            run_cli('refresh-metrics', timeout=55)
        except RuntimeError as error:
            raise Refuse('Metrics refresh failed') from error
        return ACTIONS[name]
    # auto — по расписанию: сервис статистики отдаёт из своего кэша, свежий сбор (fresh) — только по кнопке
    p = subprocess.run(['node', str(COLLECT), name, str(VAULT)], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, WORKSPACE_STATE=str(STATE), **({'LIFEOS_PULT_AUTO': '1'} if auto else {})), encoding='utf-8')
    _CACHE.pop('pult', None)                            # и при отказе: снимок мог получить тревогу «сервер не ответил»
    if p.returncode:
        raise Refuse(p.stderr.strip()[-300:] or 'не получилось')
    return ACTIONS[name]


# --- версии: git хранилища, только папка страниц --------------------------------------------------------------

_WHO = []


def who():
    """Подпись версии: своя у git пользователя, а если её нет (новая машина, CI) — «Life OS», иначе commit падает."""
    if not _WHO:
        set_ = subprocess.run(['git', '-C', str(VAULT), 'config', 'user.email'], capture_output=True, text=True, encoding='utf-8').stdout.strip()
        _WHO.extend([] if set_ else ['-c', 'user.name=Life OS', '-c', 'user.email=lifeos@localhost'])
        _WHO.append('')
    return [x for x in _WHO if x]


def git(*args, check=False):
    p = subprocess.run(['git', '-C', str(VAULT), '-c', 'commit.gpgsign=false', *(who() if args and args[0] == 'commit' else []), *args],
                       capture_output=True, text=True, encoding='utf-8')
    if check and p.returncode:
        raise RuntimeError(f'git {args[0]}: {(p.stderr or p.stdout).strip()[-300:]}')
    return p


def REL():
    return PAGES.relative_to(VAULT).as_posix()


def versioned():
    """Version pages only in the selected vault's own repository, never a parent repository."""
    if VAULT not in PAGES.parents:
        return False
    result = git('rev-parse', '--show-toplevel')
    return result.returncode == 0 and Path(result.stdout.strip()).resolve() == VAULT.resolve()


def dirty():
    return versioned() and bool(git('status', '--porcelain', '--', REL()).stdout.strip())


def commit(message):
    """Версия папки страниц: коммит только этой папки — чужое, даже подготовленное к коммиту, не входит."""
    if not versioned():
        return None
    with LOCK:
        git('add', '--all', '--', REL(), check=True)
        if not git('diff', '--cached', '--quiet', '--', REL()).returncode:
            return None
        git('commit', '-q', '-m', 'workspace: ' + (' '.join(message.split())[:60] or 'правка'), '--', REL(), check=True)
        return git('rev-parse', '--short', 'HEAD').stdout.strip()


def versions(n=30):
    if not versioned():
        return []
    p = git('log', f'-{n}', '--format=%h\t%ct\t%s', '--', REL())
    return [dict(zip(('rev', 'at', 'title'), (a, int(b), c.removeprefix('workspace: ')))) for a, b, c in
            (ln.split('\t', 2) for ln in p.stdout.splitlines() if ln.count('\t') >= 2)]


def rollback(rev):
    if busy():
        raise Refuse('модель ещё отвечает — откат после её ответа')
    known = {v['rev']: v for v in versions(200)}
    if rev not in known:
        raise Refuse('такой версии нет')
    with LOCK:
        for f in git('diff', '--name-only', '--diff-filter=A', rev, 'HEAD', '--', REL()).stdout.splitlines():
            (VAULT / f).unlink(missing_ok=True)
        git('clean', '-fdq', '--', REL())
        git('checkout', rev, '--', REL(), check=True)
    return commit(f'откат к {rev}: {known[rev]["title"]}')


def needs_seed():
    """Only initialize a missing or completely empty page directory."""
    return not PAGES.exists() or (PAGES.is_dir() and not any(PAGES.iterdir()))


def ensure():
    WS.mkdir(parents=True, exist_ok=True)
    render_prompt()
    if needs_seed():
        PAGES.mkdir(parents=True, exist_ok=True)
        seed = APP / 'seed' / ('model' if (VAULT / 'settings.md').is_file() else 'personal')
        for f in sorted(seed.rglob('*')):
            if f.is_file():
                dst = PAGES / f.relative_to(seed)
                dst.parent.mkdir(parents=True, exist_ok=True)
                with dst.open('xb') as stream:
                    stream.write(f.read_bytes())
        commit('страницы: начало')


# --- чат ------------------------------------------------------------------------------------------------------

def render_prompt():
    text = (APP / 'prompt.md').read_text(encoding='utf-8')
    for k, v in (('pages', str(PAGES)), ('shell', ', '.join(str(p) for p in SHELL_FILES)), ('shared', ', '.join(SHARED)),
                 ('actions', ', '.join(ACTIONS))):
        text = text.replace('{{' + k + '}}', v)
    chat.PROMPT.write_text(text, encoding='utf-8', newline='\n')     # {{lifeos}}, {{owner}} подставит chat._system


# Вход Claude Code токеном (`claude setup-token`) — файлом `CONF/claude-token` (600): на машине, где Claude Code не входил
# сам (сервер, Mac mini компании), каждый запуск модели из оболочки получает его в CLAUDE_CODE_OAUTH_TOKEN. Токен не
# печатается и в журнал не идёт; уже заданная переменная главнее файла.
def claude_token_env():
    f = CONF / 'claude-token'
    if os.environ.get('CLAUDE_CODE_OAUTH_TOKEN') or not f.is_file():
        return
    tok = f.read_text(encoding='utf-8').strip()
    if tok:
        os.environ['CLAUDE_CODE_OAUTH_TOKEN'] = tok


# Сервис статистики для опроса из оболочки (shell.js, pollStats): адрес — stats_url (только https), токен — тот же, что
# берёт pult.js (настройки плагина statsToken, иначе CONF/stats-token). Отдаётся только в /api/state, то есть после
# входа, и только оболочке; CSP оболочки пускает соединения ровно на этот адрес, страницам — по-прежнему только свой.
def stats_target():
    u = urlparse(str(cfg.get('stats_url') or '').strip().rstrip('/'))
    if u.scheme != 'https' or not u.netloc or u.query or u.fragment or not re.fullmatch(r'[A-Za-z0-9.-]+(:\d+)?', u.netloc):
        return None
    tok = ''
    try:
        tok = str(json.loads((VAULT / '.obsidian/plugins/lifeos-chat/data.json').read_text(encoding='utf-8')).get('statsToken') or '')
    except (OSError, ValueError):
        pass
    for f in ([] if tok else [CONF / 'stats-token', Path.home() / '.config/lifeos/stats-token']):
        if f.is_file():
            tok = f.read_text(encoding='utf-8').strip()
            break
    if not tok:
        return None
    return {'url': f'https://{u.netloc}{u.path}', 'origin': f'https://{u.netloc}', 'token': tok}


# The drop box (lifeos/server/drop.py) for notes written while this machine is off: on the stats service's origin, so
# the shell's connect-src already lets it in and an offline copy of the shell can reach it. The phone gets the address,
# a write-only token (CONF/drop-token) and the owner's public key; it seals each note before it leaves.
_DROP_KEY = {}


def drop_target():
    st = stats_target()
    tok_file = CONF / 'drop-token'
    if not st or not tok_file.is_file():
        return None
    crt = CONF / 'bot' / 'owner.crt'
    stamp = crt.stat().st_mtime if crt.is_file() else 0
    if _DROP_KEY.get('stamp') != stamp:
        try:
            _DROP_KEY.update(stamp=stamp, key=run_cli('drop', 'key')['spki'])
        except (RuntimeError, SystemExit, ValueError, OSError, KeyError):
            _DROP_KEY.update(stamp=stamp, key='')
    tok = tok_file.read_text(encoding='utf-8').strip()
    if not (tok and _DROP_KEY.get('key')):
        return None
    return {'url': st['origin'] + '/drop', 'token': tok, 'key': _DROP_KEY['key']}


claude_token_env()


def claude_bin():
    """Claude Code as a command prefix (`[path]`, `[python, script]`), or None — agentbin: variable, PATH, VS Code."""
    return agentbin.claude()


def codex_bin():
    """The local Codex CLI as a command prefix, or None — agentbin."""
    return agentbin.codex()


def _step(c):
    """Строка хода: что модель сделала (после успешного результата)."""
    name, inp = c.get('name') or '', c.get('input') or {}
    if name == 'Bash':
        return 'команда: ' + ' '.join(str(inp.get('description') or automation.command_label(inp.get('command'))).split())[:90]
    if name in ('Write', 'Edit', 'MultiEdit') and inp.get('file_path'):
        p = Path(str(inp['file_path']))
        for root in (vault.ROOT, VAULT):
            try:
                p = p.relative_to(root)
                break
            except ValueError:
                pass
        return ('записано — ' if name == 'Write' else 'изменено — ') + p.as_posix()
    return None


def turn(sid, text, page, emit, ask=None, prepare=None, images=()):
    """Ход в разговоре sid: модель отвечает потоком; после — проверка страниц и версия."""
    session = chat.get(sid) or {}
    provider = session.get('provider') or 'claude'       # сессии до провайдеров остаются Claude
    observe = lambda event: automation.record(provider, sid, event['started'], event['actions'], event['error'],
                                              event['wrote'], event.get('usage'))
    if provider == 'codex':
        binary = codex_bin()
        if not binary:
            raise chat.Refuse('не найден codex: поставьте Codex CLI или задайте LIFEOS_WORKSPACE_CODEX')
    elif provider == 'claude':
        binary = claude_bin()
        if not binary:
            raise chat.Refuse('не найден claude: поставьте Claude Code или задайте CLAUDE_BIN')
    else:
        raise chat.Refuse('неизвестный провайдер: ' + provider)
    with LOCK:
        pending, BROKEN['note'] = BROKEN['note'], ''
    extra = (ask or '') + (f'\n\n[оболочка: после прошлого хода страницы не прошли проверку — {pending}; '
                           f'эти правки не сохранены версией]' if pending else '')
    deny = [f'{tool}({p}{"/**" if p.is_dir() else ""})' for p in SHELL_FILES for tool in ('Edit', 'Write', 'MultiEdit')]
    with TURN_LOCK:
        TURNS.add(sid)
    emit('chat', {'id': sid, 'kind': 'start'})
    if prepare:
        digest_state(emit, sid=sid, status='собираю')
    try:
        if prepare:                                     # дайджест: сначала сборщики (без модели), потом ход
            try:
                ask = prepare(emit, sid)
            except chat.Refuse as e:
                chat.record(sid, text, str(e), emit)
                return
            extra = ask + extra
        pr = prefs()
        if prepare:
            digest_state(emit, status='модель разбирает сводку')
        if provider == 'codex':
            codex_turn(sid, text, page, binary, emit, extra.strip(), pr, observe, images)
        else:
            chat.send(sid, text, page, binary, emit, budget=BUDGET, model=pr['model'] or model_menu()['default'] or MODEL, tool=_step, deny=deny,
                      mode='manual' if pr['confirm'] else MODE, cwd=CWD, extra=extra.strip(),
                      ask_tool=ask_tool(sid) if pr['confirm'] else None, dirs=(DIGESTS,) if prepare else (), observer=observe, images=images)
    finally:
        deny_asks(sid, 'ход закончился')
        if prepare:                                     # дайджест кончился раньше, чем разговор освободился: «уже идёт» не врёт
            digest_state(emit, sid=None, status='')
        with TURN_LOCK:                                 # новый ход не начнётся, пока идёт проверка и версия
            try:
                after_turn(sid, text, emit, last=TURNS == {sid})
            finally:
                TURNS.discard(sid)


def codex_turn(sid, text, page, binary, emit, extra, pr, observe, images):
    """Ход Codex. Запрета правки списком у него нет, а песочница пускает во всю рабочую папку (если она —
    общая папка проектов, то вместе с кодом): файлы оболочки снимаются до хода и возвращаются после; версия Codex —
    в WS/rejected/<время>/, а в ответе — пометка, что он трогал."""
    snap = guard.take(SHELL_FILES)
    try:
        chat.send_codex(sid, text, page, binary, emit, cwd=CWD, extra=extra, confirm=pr['confirm'], observer=observe, images=images)
    finally:
        keep = guard.keep_dir(WS / 'rejected')
        touched = guard.restore(snap, keep)
        if touched:
            note = (f'оболочка вернула свои файлы, их правит не модель: {", ".join(touched)}; '
                    f'версия Codex — {keep}')
            with chat.LOCK:
                data = chat._load()
                s = chat._find(data, sid)
                if s and s['messages']:
                    s['messages'][-1]['note'] = note
                    chat._save(data)
            emit('chat', {'id': sid, 'kind': 'done', 'session': chat.get(sid)})


def after_turn(sid, text, emit, last=True):
    """Проверка страниц и версия — когда других ходов нет (`last`); иначе их сделает тот, что закончится последним."""
    if not dirty():
        emit('pages', {})
        return
    if not last:
        emit('pages', {'reload': True})
        return
    bad = problems_now()
    note, rev = ('страницы не сохранены версией: ' + '; '.join(bad), None) if bad else ('', commit(text))
    if note:
        BROKEN['note'] = '; '.join(bad)
    with chat.LOCK:                                   # пометка — к последнему ответу разговора
        data = chat._load()
        s = chat._find(data, sid)
        if s and s['messages']:
            s['messages'][-1].update({'note': note} if note else {'rev': rev})
            chat._save(data)
    # страницы или представления поменялись — вкладки перезагружаются: уже загруженный JS представления на месте
    # не обновится; без правок ход обновляет вкладки на месте
    emit('pages', {'reload': True})
    emit('chat', {'id': sid, 'kind': 'done', 'session': chat.get(sid)})


# --- дайджест: подтверждение и расписание --------------------------------------------------------------------

_SECTIONS = {'at': 0, 'list': []}
# Подписи источников ядра на галочках; свои источники хранилища подписывает оно само (`collectors: [имя = Подпись]`).
SOURCE_TITLES = {'inbox': 'Входящие', 'tg': 'Telegram', 'bot': 'Telegram', 'mail': 'Почта', 'cal': 'Календарь',
                 'sber': 'Сбер', 'vtb': 'ВТБ', 'vk': 'ВКонтакте', 'max': 'Max', 'yougile': 'YouGile'}


def source_title(row):
    name, _, box = row['name'].partition(':')
    return row.get('title') or (SOURCE_TITLES.get(name, name) + (f' · {box}' if box else ''))


def digest_sections():
    if time.time() - _SECTIONS['at'] > 600 or not _SECTIONS['list']:
        p = subprocess.run([*CLI_RUN, 'collect', '--list', '--json'], cwd=VAULT,
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, LIFEOS_VAULT=str(VAULT)),
                           encoding='utf-8')
        if p.returncode:
            raise Refuse('список разделов не получен: ' + (p.stderr or p.stdout).strip()[-200:])
        rows = [{'name': r['name'], 'title': source_title(r)} for r in json.loads(p.stdout)['sources'] if r['configured']]
        _SECTIONS.update(at=time.time(), list=rows)
    return _SECTIONS['list']


def digest_message(names, scheduled=False):
    """Разделы с галочек → подпись хода и сбор: сборщики запускает оболочка, до модели (collect_digest)."""
    known = digest_sections()
    titles = {s['name']: s['title'] for s in known}
    names = [s['name'] for s in known if s['name'] in set(names or ())]
    if not names:
        raise Refuse('не выбрано ни одного раздела')
    every = len(names) == len(known)
    shown = ('Дайджест по расписанию' if scheduled else 'Дайджест') + (': все разделы' if every else ': ' + ', '.join(titles[n] for n in names))
    return shown, lambda emit, sid: collect_digest(sid, names, every, titles, emit, scheduled)


def collect_digest(sid, names, every, titles, emit, scheduled=False):
    """Сборщики — сразу все, до модели: ход по разделам — в статус чата, опоздавший раздел не держит остальные
    (`--wait`). Их вывод — файлом вне хранилища; модели — путь к нему и дальше по скиллу."""
    cmd = [*CLI_RUN, 'collect'] + ([] if every else names) + ['--json', '--progress', '--wait', str(DIGEST_WAIT)] + (
        ['--match'] if cfg.get('people_keys') else [])
    DIGESTS.mkdir(parents=True, exist_ok=True)
    out = DIGESTS / time.strftime('%Y-%m-%d %H-%M-%S.json')
    def say(kind, text):
        emit('chat', {'id': sid, 'kind': kind, 'text': text})
        if kind == 'status':
            digest_state(emit, sid=sid, status=text)
    left = [titles[n] for n in names]
    say('status', 'собираю: ' + ', '.join(left))
    done, late, noise = [], [], []
    DIGEST_RUN['stopped'] = False
    with open(out, 'w', encoding='utf-8', newline='\n') as fo:
        os.chmod(out, 0o600)
        p = DIGEST_RUN['proc'] = subprocess.Popen(cmd, cwd=VAULT, stdout=fo, stderr=subprocess.PIPE, text=True,
                                               env=dict(os.environ, LIFEOS_VAULT=str(VAULT)), encoding='utf-8')
        try:
            for line in p.stderr:
                try:
                    ev = json.loads(line)
                except ValueError:
                    noise.append(line.strip())
                    continue
                if 'source' not in ev:
                    if ev.get('error'):
                        noise.append(ev['error'])
                    continue
                t = titles.get(ev['source']) or ev.get('title') or ev['source']
                mark = 'не дождались' if ev.get('late') else '✓' if ev.get('ok') else 'ошибка'
                (late if ev.get('late') else done).append(t)
                say('step', f'{t} — {mark} · {ev.get("s", 0):.0f} с')
                if ev.get('ok'):
                    emit('data', {'digest': t, 'all': True})     # раздел собран — открытые страницы берут свежее
                left = [x for x in left if x != t]
                say('status', ('жду: ' + ', '.join(left)) if left else 'разбираю сводку')
            code = p.wait(timeout=DIGEST_WAIT + 300)
        finally:
            DIGEST_RUN['proc'] = None
    if DIGEST_RUN['stopped']:
        raise chat.Refuse('остановлено, пока шёл сбор')
    if code:
        raise chat.Refuse(f'сборщики дайджеста упали (код {code}): ' + ' '.join(noise)[-300:])
    run = 'lifeos ' + ' '.join(cmd[len(CLI_RUN):])
    ask = (f'Сборщики дайджеста уже отработали (оболочка запустила `{run}`): их JSON — в файле `{out}`. '
           'Прочитай его целиком (большой — частями) и дальше по скиллу digest — с шага после сбора; '
           '`lifeos collect` сам заново не запускай; команды `after_review` — в самом конце, только для разобранного целиком.')
    ask += ((f' Не дождались за {DIGEST_WAIT} с: {", ".join(late)} — их сбор доходит в фоне; скажи об этом человеку одной строкой.' if late else '')
            + (' Это прогон по расписанию: человек сейчас не смотрит, понятное пиши сам, непонятное заводи задачей-вопросом.'
               if scheduled else ''))
    return ask


def digest_state(emit, **kw):
    DIGEST.update(kw, at=int(time.time()))
    emit('digest', digest_now())


def digest_now():
    return {'sid': DIGEST['sid'], 'status': DIGEST['status'], 'at': DIGEST['at']} if DIGEST['sid'] else None


def stop_collect():
    p = DIGEST_RUN['proc']
    if p and p.poll() is None:
        DIGEST_RUN['stopped'] = True
        p.terminate()
        return True
    return False


def settings():
    try:
        s = json.loads(SETTINGS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        s = {}
    return {'every': s.get('every', 0), 'from': s.get('from', 9), 'to': s.get('to', 21),
            'sections': s.get('sections'), 'last': s.get('last', 0),
            'start': s.get('start') if s.get('start') in START else 'today', 'models': s.get('models'),
            'theme': s.get('theme') if s.get('theme') in THEME else 'auto'}


# Меню моделей чата (вкладка «Модели» настроек): какие псевдонимы Claude Code видны, в каком порядке и какая модель идёт
# за «по умолчанию». Не задано — все из MODELS и `workspace_model` из lifeos.yaml (пусто — выбор самого Claude Code).
def model_menu():
    m = settings().get('models') or {}
    known = [k for k, _ in MODELS if k]
    menu = [k for k in m.get('menu', known) if k in known] if isinstance(m.get('menu'), list) else known
    default = m.get('default') if m.get('default') in known else ''
    return {'menu': list(dict.fromkeys(menu)), 'default': default}


def chat_models():
    """Меню чата: «по умолчанию» (с названием модели за ним, если она выбрана) и видные модели по порядку."""
    m, names = model_menu(), dict(MODELS)
    fallback = m['default'] or (MODEL if MODEL in names else '')
    return [['', 'по умолчанию' + (f' · {names[fallback]}' if fallback else '')]] + [[k, names[k]] for k in m['menu']]


def save_models(new):
    known = [k for k, _ in MODELS if k]
    if not isinstance(new, dict) or not isinstance(new.get('menu'), list):
        raise Refuse('меню моделей — списком')
    menu = [str(k) for k in new['menu']]
    if any(k not in known for k in menu) or len(set(menu)) != len(menu):
        raise Refuse('в меню — только: ' + ', '.join(known) + ', каждая один раз')
    default = str(new.get('default') or '')
    if default and default not in known:
        raise Refuse('такой модели нет: ' + default)
    WS.mkdir(parents=True, exist_ok=True)
    write_settings({**settings(), 'models': {'menu': menu, 'default': default}})
    return {**model_menu(), 'all': [list(x) for x in MODELS if x[0]], 'models': chat_models()}


def write_settings(cur):
    with LOCK:
        tmp = SETTINGS.with_name(SETTINGS.name + '.tmp')
        tmp.write_text(json.dumps(cur, ensure_ascii=False), encoding='utf-8', newline='\n')
        os.replace(tmp, SETTINGS)
    return cur


def save_start(start):
    """Что оболочка открывает при входе: «Сегодня», чат или новую заметку. Одно на все устройства."""
    if start not in START:
        raise Refuse('при входе открывается одно из: ' + ', '.join(START))
    WS.mkdir(parents=True, exist_ok=True)
    return write_settings({**settings(), 'start': start})


def save_theme(theme):
    """Тема оболочки и страниц: светлая, тёмная или как в системе. Одна на все устройства, как «При входе»."""
    if theme not in THEME:
        raise Refuse('тема — одна из: ' + ', '.join(THEME))
    WS.mkdir(parents=True, exist_ok=True)
    return write_settings({**settings(), 'theme': theme})


def save_settings(new):
    cur = settings()
    every, start, end = int(new.get('every', cur['every'])), int(new.get('from', cur['from'])), int(new.get('to', cur['to']))
    if every not in EVERY:
        raise Refuse('период — один из: ' + ', '.join(map(str, EVERY)) + ' ч')
    if not (0 <= start < end <= 24):
        raise Refuse('часы — с 0 до 24, начало раньше конца')
    sections = new.get('sections', cur['sections'])
    if sections is not None:
        known = {s['name'] for s in digest_sections()}
        sections = [n for n in sections if n in known]
        if not sections:
            raise Refuse('для расписания нужен хотя бы один раздел')
    cur.update(every=every, sections=sections, **{'from': start, 'to': end})
    return write_settings(cur)


def prefs():
    try:
        d = json.loads(PREFS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    model = d.get('model') if d.get('model') in model_menu()['menu'] else ''     # убранная из меню — «по умолчанию»
    # не выбран — Codex, если он есть на машине, иначе Claude Code: без Codex чат молчал (Mac mini КСВ, 26.11)
    provider = d.get('provider') if d.get('provider') in dict(PROVIDERS) else ('codex' if codex_bin() else 'claude')
    return {'provider': provider, 'model': model, 'confirm': bool(d.get('confirm'))}


def save_prefs(new):
    cur = prefs()
    if 'provider' in new:
        if new['provider'] not in dict(PROVIDERS):
            raise Refuse('такого провайдера нет: ' + ', '.join(k for k, _ in PROVIDERS))
        cur['provider'] = new['provider']
    if 'model' in new:
        if new['model'] and new['model'] not in model_menu()['menu']:
            raise Refuse('такой модели в меню нет: ' + ', '.join(k for k, _ in chat_models() if k) + ' или по умолчанию')
        cur['model'] = new['model']
    if 'confirm' in new:
        cur['confirm'] = bool(new['confirm'])
    with LOCK:
        WS.mkdir(parents=True, exist_ok=True)
        tmp = PREFS.with_name(PREFS.name + '.tmp')
        tmp.write_text(json.dumps(cur), encoding='utf-8', newline='\n')
        os.replace(tmp, PREFS)
    return cur


# --- режим «с подтверждением»: Claude Code → approve_mcp.py → /api/permission/ask → человек ---------------------

def ask_tool(sid):
    conf = {'mcpServers': {'lifeos': {'command': sys.executable, 'args': [str(APP / 'lib' / 'approve_mcp.py')], 'env': {
        'WORKSPACE_ASK_URL': f'http://127.0.0.1:{ASK["port"]}/api/permission/ask', 'WORKSPACE_ASK_KEY': ASK['key'],
        'WORKSPACE_ASK_SID': sid}}}}
    return json.dumps(conf), 'mcp__lifeos__approve'


def _what(tool, inp):
    """Вопрос человеку одной строкой: что модель хочет сделать."""
    if tool == 'Bash':
        return 'команда: ' + str(inp.get('description') or '') + '\n' + str(inp.get('command') or '')[:1500]
    if tool in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit'):
        return ('записать' if tool == 'Write' else 'изменить') + ' ' + str(inp.get('file_path') or inp.get('notebook_path') or '')
    if tool == 'WebFetch':
        return 'открыть ' + str(inp.get('url') or '')
    return tool + ' ' + json.dumps(inp, ensure_ascii=False)[:600]


def ask_human(tool, inp, emit, sid):
    """Зовётся мостом разговора sid: держит запрос, пока человек не ответит. Возвращает (разрешено, пояснение)."""
    if sid not in TURNS:
        return False, 'хода нет'
    aid = secrets.token_hex(6)
    q = {'id': aid, 'sid': sid, 'tool': str(tool or ''), 'what': _what(tool, inp if isinstance(inp, dict) else {}),
         'at': int(time.time()), 'event': threading.Event(), 'answer': None}
    ASKS[aid] = q
    emit('chat', {'id': sid, 'kind': 'ask', 'ask': {k: q[k] for k in ('id', 'tool', 'what', 'at')}})
    q['event'].wait(ASK_WAIT)
    ASKS.pop(aid, None)
    emit('chat', {'id': sid, 'kind': 'asked', 'ask': {'id': aid, 'allow': bool(q['answer'])}})
    if q['answer'] is None:
        return False, f'человек не ответил за {ASK_WAIT // 60} мин'
    return bool(q['answer']), '' if q['answer'] else 'человек не разрешил это действие'


def answer_ask(aid, allow):
    q = ASKS.get(str(aid or ''))
    if not q:
        raise Refuse('этот вопрос уже закрыт')
    q['answer'] = bool(allow)
    q['event'].set()


def deny_asks(sid=None, why=''):
    for q in list(ASKS.values()):
        if sid is None or q['sid'] == sid:
            q['answer'] = False
            q['event'].set()


def pending_asks():
    return [{k: q[k] for k in ('id', 'sid', 'tool', 'what', 'at')} for q in ASKS.values()]


# --- вложения --------------------------------------------------------------------------------------------------

def save_upload(name, body):
    name = re.sub(r'[^\w.\- ()]+', '_', Path(str(name or 'файл')).name).strip(' .') or 'файл'
    if len(body) > UPLOAD_MAX:
        raise Refuse(f'файл больше {UPLOAD_MAX // 1024 // 1024} МБ')
    day = UPLOADS / time.strftime('%Y-%m-%d')
    day.mkdir(parents=True, exist_ok=True)
    f, n = day / name, 1
    while f.exists():
        f, n = day / f'{Path(name).stem}-{n}{Path(name).suffix}', n + 1
    f.write_bytes(body)
    return str(f)


def image_file(path):
    """Only raster images from visible vault files or this workspace's uploads."""
    if not isinstance(path, str) or not path or '\0' in path or len(path) > 4096:
        return None
    p = Path(path)
    ext = p.suffix.lower()
    if '..' in p.parts or ext not in ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
        return None
    try:
        # Never follow an untrusted absolute path before checking its root.
        for root in (vault.ROOT, UPLOADS.resolve()):
            candidate = root / p
            if not candidate.is_relative_to(root) or candidate.resolve() != candidate:
                continue
            if root == vault.ROOT and not vault.safe(candidate.relative_to(root).as_posix()):
                continue
            if not candidate.is_file() or candidate.stat().st_size > UPLOAD_MAX:
                continue
            with candidate.open('rb') as f:
                head = f.read(12)
            if (ext == '.png' and head.startswith(b'\x89PNG\r\n\x1a\n')
                    or ext in ('.jpg', '.jpeg') and head.startswith(b'\xff\xd8\xff')
                    or ext == '.gif' and head.startswith((b'GIF87a', b'GIF89a'))
                    or ext == '.webp' and head.startswith(b'RIFF') and head[8:] == b'WEBP'):
                return candidate
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def attached(files):
    """Пути вложений из сообщения — только из папки вложений этой оболочки."""
    out = []
    for x in files or []:
        p = Path(str(x)).resolve()
        if UPLOADS.resolve() not in p.parents or not p.is_file():
            raise Refuse('вложение не найдено — прикрепите файл ещё раз')
        out.append(str(p))
    return out[:10]


def run_scheduled(emit):
    st = settings()
    every = [s['name'] for s in digest_sections()]
    names = [n for n in st['sections'] or () if n in every] or every   # разделы прежнего digest после переезда — все
    shown, prepare = digest_message(names, scheduled=True)
    sid = chat.new()['id']
    with LOCK:
        st['last'] = int(time.time())
        SETTINGS.write_text(json.dumps(st, ensure_ascii=False), encoding='utf-8', newline='\n')
    turn(sid, shown, {'title': 'по расписанию'}, emit, prepare=prepare)


def due(st, now=None):
    now = now or datetime.datetime.now()
    return bool(st['every']) and st['from'] <= now.hour < st['to'] and time.time() - st['last'] >= st['every'] * 3600 - 60


# Карточка «Сервер» сама — раз в server_refresh_min минут (lifeos.yaml; по умолчанию не обновляется): без модели, то же,
# что кнопка «обновить». Открытые страницы перерисовывают карточки на месте.
SERVER_EVERY = float(cfg.get('server_refresh_min') or 0) * 60
SERVER_LAST = [0.0]


# --- two machines by turns (lifeos hub): take and release from the panel, checkpoints of the working machine ---------
HUBRUN = {'proc': None, 'action': '', 'result': None, 'error': '', 'at': 0}


def hub_state():
    try:
        status = hub_status()
    except RuntimeError as error:
        return {'enabled': False, 'machine': '', 'role': None, 'holder': None, 'since': None, 'orphan': None,
                'running': HUBRUN['action'] if HUBRUN['proc'] else '', 'result': HUBRUN['result'],
                'error': str(error), 'checkpoint_at': None}
    return {'enabled': status['enabled'], 'machine': status['machine'], 'role': status['role'],
            'holder': status['holder'], 'since': status['since'], 'orphan': status['orphan'],
            'running': HUBRUN['action'] if HUBRUN['proc'] else '', 'result': HUBRUN['result'],
            'error': HUBRUN['error'], 'checkpoint_at': status['last_checkpoint']}


def hub_start(what, force=False, emit=None, scheduled=False):
    """Run `lifeos hub <what>` in the background; the outcome goes to every open panel as a `hub` event."""
    if HUBRUN['proc']:
        raise Refuse(f'уже идёт: {HUBRUN["action"]}')
    argv = [*CLI_RUN, 'hub', what, '--json'] + (['--force'] if force else []) + (['--scheduled'] if scheduled else [])
    p = subprocess.Popen(argv, cwd=str(VAULT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8',
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    HUBRUN.update(proc=p, action=what, result=None, error='', at=time.time())

    def wait():
        out, err = p.communicate()
        try:
            HUBRUN['result'] = json.loads(out or '{}')
        except ValueError:
            HUBRUN['result'] = None
        HUBRUN['error'] = '' if p.returncode == 0 else (err.strip().splitlines() or [f'exit {p.returncode}'])[0][:300]
        HUBRUN.update(proc=None, action='')
        (emit or HUB.send)('hub', hub_state())
    threading.Thread(target=wait, daemon=True).start()
    (emit or HUB.send)('hub', hub_state())


def scheduler(emit):
    while True:
        time.sleep(30)
        try:
            status = hub_status()
        except Exception:
            continue  # An unreadable role must not start schedules or checkpoints.
        if status['role'] != 'active':
            continue
        if status['enabled'] and not HUBRUN['proc'] and time.time() - (status['last_checkpoint'] or 0) >= status['checkpoint_every']:
            try:
                hub_start('checkpoint', emit=emit, scheduled=True)
            except Exception:
                pass
        if SERVER_EVERY and time.time() - SERVER_LAST[0] >= SERVER_EVERY:
            SERVER_LAST[0] = time.time()
            try:
                action('refresh-server', auto=True)
            except Exception:
                pass                                    # отказ уже записан тревогой в снимок — его и покажет карточка
            emit('data', {'action': 'refresh-server'})
        try:
            if due(settings()) and not DIGEST['sid'] and len(busy()) < chat.PARALLEL:
                run_scheduled(emit)
        except Exception as e:
            emit('chat', {'kind': 'done', 'error': f'дайджест по расписанию: {e}'[:300]})


# --- сервер ---------------------------------------------------------------------------------------------------

class Hub:
    def __init__(self):
        self.clients, self.lock = [], threading.Lock()

    def add(self):
        q = queue.Queue(maxsize=2000)
        with self.lock:
            self.clients.append(q)
        return q

    def drop(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)

    def alive(self, q):
        with self.lock:
            return q in self.clients

    def send(self, kind, data):
        msg = f'event: {kind}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n'.encode()
        with self.lock:
            for q in list(self.clients):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    self.clients.remove(q)


HUB = Hub()
HOSTS = ('127.0.0.1', 'localhost')
TYPES = {'.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json',
         '.svg': 'image/svg+xml', '.png': 'image/png', '.webmanifest': 'application/manifest+json', '.woff2': 'font/woff2'}


class _Counted:
    """Тело запроса со счётчиком прочитанного: что обработчик не дочитал, дочитывает do_POST."""

    def __init__(self, f):
        self.f, self.n = f, 0

    def read(self, k=-1):
        b = self.f.read(k)
        self.n += len(b)
        return b

    def readline(self, *a):
        b = self.f.readline(*a)
        self.n += len(b)
        return b

    def __getattr__(self, a):
        return getattr(self.f, a)


# Сообщение чата с меткой: браузер даёт ему id (`mid`) и время отправки (`at`, мс, по часам сервера — браузер
# поправляет свои по `now` из /api/state). Застрявшее в сети сообщение могло дойти после того, как человек отправил
# его ещё раз и получил ответ, — и запустить второй ход на то же (9.11). Поэтому опоздавшее (старше LATE) и повтор
# принятого id — отказ без хода, с объяснением; без метки (старый браузер, дайджест по кнопке) — как раньше.
LATE = 30                                              # с
MIDS = {}                                              # принятые id → время приёма; живут CHAT_SEEN
CHAT_SEEN = 3600
CHAT_LOG = WS / 'chat-log.jsonl'                       # строка на сообщение: id, время отправки и прихода, решение; без текста


def chat_log(**row):
    try:
        CHAT_LOG.parent.mkdir(parents=True, exist_ok=True)
        with CHAT_LOG.open('a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    except OSError:
        pass                                            # журнал — подсказка: его поломка не мешает чату


def arrived(data, sid, size):
    """Отказ опоздавшему и повтору (тело ответа 409) или None — сообщение можно запускать."""
    mid, now = str(data.get('mid') or '')[:64], time.time()
    try:
        at = float(data.get('at') or 0) / 1000
    except (TypeError, ValueError):
        at = 0
    row = {'mid': mid or None, 'sent': round(at, 3) if at else None, 'came': round(now, 3), 'sid': sid, 'chars': size}
    for k, t in list(MIDS.items()):
        if now - t > CHAT_SEEN:
            del MIDS[k]
    why = None
    if mid and mid in MIDS:
        why = {'error': 'это сообщение уже принято — второй раз не запускаю', 'repeat': True}
    elif mid and at and now - at > LATE:
        why = {'error': f'сообщение опоздало на {int(now - at)} с — не отправлено, текст снова в поле', 'late': True}
    if why:
        chat_log(**row, verdict='отказ', why=why['error'])
    return why, row


def accepted(row, why=None):
    """Итог сообщения в журнал: принято (id запомнен — повтор получит отказ) или отказано и почему."""
    if not why and row['mid']:
        MIDS[row['mid']] = time.time()
    chat_log(**row, verdict='отказ' if why else 'принято', why=why)


class Base(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    side = 0                                           # чьё имя в паре: 0 — оболочки, 1 — страниц
    always_remote = False                              # порт туннеля: всё, что пришло, — извне

    def log_message(self, *a):
        pass

    def hostname(self):
        return (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]').lower()

    def remote(self):
        """Запрос не с этого Мака: заголовки прокси (nginx ставит их всегда) или чужое имя. Туннель приходит на тот же
        127.0.0.1, поэтому по адресу не отличить."""
        return (self.always_remote or bool(self.headers.get('X-Forwarded-For') or self.headers.get('X-Lifeos-Remote'))
                or self.hostname() not in HOSTS)

    def ip(self):
        """Адрес клиента — со слов прокси: проверить его нельзя, решения по нему не принимаются (журнал и список входов)."""
        return (self.headers.get('X-Real-IP') or (self.headers.get('X-Forwarded-For') or '').split(',')[0]).strip()[:64]

    def device(self):
        """Имя устройства из его сертификата (`CN=sergey-iphone`): его ставит Caddy пульта, когда вход только с сертификатом
        устройства (dev/panel-passthrough). Сервер перед Маком его не подделает — TLS кончается на Маке. Только извне."""
        if not self.remote():
            return ''
        v = self.headers.get('X-Lifeos-Device') or ''
        m = re.search(r'(?:^|,)\s*CN=([a-z0-9-]{1,40})\s*(?:,|$)', v)
        return m.group(1) if m else ''

    def cookie(self, name):
        for part in (self.headers.get('Cookie') or '').split(';'):
            k, _, v = part.strip().partition('=')
            if k == name:
                return v
        return ''

    def names(self):
        """Свои имена извне — без порта, для сверки с именем запроса."""
        return [bare_host(x[self.side]) for x in PAIRS if x[self.side]]

    def pair(self):
        """Пара «оболочка, страницы» по имени запроса: источники — того входа, через который пришли. Не нашлась — основная."""
        host = self.hostname()
        return next((x for x in PAIRS if x[self.side] and bare_host(x[self.side]) == host), PAIRS[0] if PAIRS else ('', ''))

    def host_ok(self):
        host = self.hostname()
        if not self.remote() and host in HOSTS:
            return True
        if self.remote() and host in self.names():
            if AUTH.enabled():
                return True
            self.reply(403, 'вход извне не настроен: на Маке — lifeos workspace password', 'text/plain; charset=utf-8')
            return False
        self.reply(403, 'чужой адрес', 'text/plain')
        return False

    def csp(self):
        return ''

    def security(self):
        out = [('Referrer-Policy', 'no-referrer'), ('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')]
        if (c := self.csp()):
            out.append(('Content-Security-Policy', c))
        return out

    def reply(self, code, body, ctype='application/json', extra=(), cache='no-store'):
        if not isinstance(body, (bytes, bytearray)):
            body = (json.dumps(body, ensure_ascii=False, default=str) if ctype == 'application/json' else str(body)).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype + ('; charset=utf-8' if ctype.startswith(('text/', 'application/j')) else ''))
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache)
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in self.security():
            self.send_header(k, v)
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def file(self, p):
        if not p or not p.is_file() or p.suffix not in TYPES:
            return self.reply(404, 'нет', 'text/plain')
        if p.suffix == '.html':
            return self.reply(200, with_versions(p.read_text(encoding='utf-8')).encode(), 'text/html')
        cache = 'no-store'
        if p.suffix == '.woff2':
            cache = 'private, max-age=2592000'
        elif p.name != 'sw.js' and parse_qs(urlparse(self.path).query).get('v') == [asset_version(p)]:
            cache = 'private, max-age=31536000, immutable'
        self.reply(200, p.read_bytes(), TYPES[p.suffix], cache=cache)

    def under(self, root, rel):
        root = root.resolve()
        p = (root / unquote(rel)).resolve()
        return p if root in p.parents and not any(x.startswith('.') for x in p.relative_to(root).parts) else None


class Shell(Base):
    """Порт оболочки: меню, карточки, чат, версии, действия, дайджест."""
    pages_port = 0
    sess = None

    def own_origin(self):
        return f'https://{self.pair()[0]}' if self.remote() else f'http://{self.hostname()}:{self.server.server_port}'

    def pages_origin(self):
        return f'https://{self.pair()[1]}' if self.remote() else f'http://{self.hostname()}:{self.pages_port}'

    def csp(self):
        st = stats_target()                             # опрос сервиса статистики — только оболочке и только его адрес
        return (f"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                f"font-src 'self'; connect-src 'self'{' ' + st['origin'] if st else ''}; manifest-src 'self'; frame-src {self.pages_origin()}; "
                f"frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")

    def security(self):
        return super().security() + [('X-Frame-Options', 'DENY')]

    def guard(self):
        origin = self.headers.get('Origin')
        if self.headers.get('X-Workspace') != '1' or (origin or self.remote()) and origin != self.own_origin():
            self.reply(403, {'error': 'запрос не со страницы оболочки'})
            return False
        return True

    def signed_in(self, page=False):
        """Извне — только с живой сессией; иначе страница входа или 401. С Мака — без входа."""
        if not self.remote():
            return True
        self.sess = AUTH.session(self.cookie(auth.COOKIE), self.ip(), self.device())
        if self.sess:
            return True
        if page:
            self.reply(302, '', 'text/plain', [('Location', '/login')])
        else:
            self.reply(401, {'error': 'нужен вход', 'login': True})
        return False

    def login(self, data):
        token, rec = AUTH.check_login(data.get('password'), data.get('code'), self.ip(), self.headers.get('User-Agent') or '',
                                      user=data.get('user'), device=self.device())
        threading.Thread(target=announce_login, args=(rec,), daemon=True).start()
        # Lax, а не Strict: Safari не шлёт Strict-куку при переходе по ссылке из Telegram и других приложений
        # (Sec-Fetch-Site: cross-site) — пульт просил вход при живой сессии (Пример 29.11). Запись от чужого сайта
        # по-прежнему закрыта: POST идёт только с X-Workspace и своим Origin (guard), а Lax не шлёт куку в чужих POST.
        self.reply(200, {'ok': True}, extra=[('Set-Cookie', f'{auth.COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Lax; '
                                                            f'Max-Age={auth.SESSION_DAYS * 86400}')])

    def auth_state(self):
        return {'remote': self.remote(), 'enabled': AUTH.enabled(), 'domain': ' и '.join(d for d, _ in PAIRS),
                'sessions': AUTH.listing(self.sess['key'] if self.sess else '')}

    def state(self, sid):
        return {'pages': [{k: p[k] for k in ('id', 'title', 'order', 'icon', 'note', 'error', 'sidebar')} for p in pages()],
                'problems': check_local(), 'pages_port': self.pages_port, 'busy': busy(), 'versions': versions(),
                'sessions': chat.listing(), 'session': chat.get(sid) if sid else None, 'now': int(time.time()), 'digest': digest_now(),
                'cwd': str(CWD), 'mode': MODE, 'schedule': {**settings(), 'choices': EVERY},
                'prefs': prefs(), 'providers': [list(x) for x in PROVIDERS], 'models': chat_models(),
                'model_menu': {**model_menu(), 'all': [list(x) for x in MODELS if x[0]]}, 'limits': chat.limits(), 'asks': pending_asks(),
                'pages_origin': self.pages_origin(), 'remote': self.remote(), 'start': settings()['start'],
                'theme': settings()['theme'], 'social': socialpage.menu(), 'chat_view': CHAT_VIEW, 'parallel': chat.PARALLEL,
                'stats': {k: v for k, v in (stats_target() or {}).items() if k != 'origin'} or None,
                'drop': drop_target(), 'hub': hub_state(),
                'push_key': PUSH.public(), 'bot': bot_on()}

    def do_GET(self):
        if not self.host_ok():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == '/login':                              # вход — до проверки сессии; сессия жива — сразу в пульт
            if self.remote() and AUTH.session(self.cookie(auth.COOKIE), self.ip(), self.device()):
                return self.reply(302, '', 'text/plain', [('Location', '/')])
            return self.file(APP / 'static' / 'login.html')
        if u.path.startswith('/app/'):                      # вид оболочки — без данных, его можно и без входа
            return self.file(self.under(APP / 'static', u.path[5:]))
        if u.path == '/sw.js':                              # сервис-воркер — с корня, иначе не охватит «/»; данных в нём нет
            return self.file(APP / 'static' / 'sw.js')
        if not self.signed_in(page=u.path == '/'):
            return
        if u.path == '/':
            return self.file(APP / 'static' / 'index.html')
        if u.path == '/api/auth':
            return self.reply(200, self.auth_state())
        if u.path == '/api/login/one':                      # страница входа в оболочке: данные, отметка, проверка
            rec = AUTH.login_record(q.get('id', ''))
            if not rec:
                return self.reply(404, {'error': 'такого входа нет — записи хранятся для последних входов'})
            return self.reply(200, {**rec, 'what': login_what(rec), 'browser': ua_short(rec.get('ua')),
                                    'here': bool(self.sess and self.sess['id'] == rec['id']), 'bot': bot_on()})
        if u.path == '/api/push/last':                      # пуш приходит пустым — сервис-воркер спрашивает, о чём он
            new = [x for x in AUTH.logins('new') if not (self.sess and x['id'] == self.sess['id'])]
            if not new:
                return self.reply(200, {'title': 'Пульт', 'body': 'Новых входов нет', 'url': '/'})
            more = f' (и ещё {len(new) - 1})' if len(new) > 1 else ''
            return self.reply(200, {'title': 'Новый вход в пульт', 'body': login_what(new[0]) + more,
                                    'url': '/?login=' + new[0]['id'], 'tag': 'login-' + new[0]['id']})
        if u.path == '/api/state':
            return self.reply(200, self.state(q.get('sid')))
        if u.path == '/api/automations':
            return self.reply(200, automation.report())
        if u.path == '/api/resolve':
            return self.reply(200, {'path': resolve(q.get('name'))})
        if u.path == '/api/digest':
            try:
                return self.reply(200, {'sections': digest_sections()})
            except Refuse as e:
                return self.reply(409, {'error': str(e)})
        if u.path == '/api/events':
            return self.events()
        if u.path == '/api/note':                           # текст заметки для редактора; правится не всякая
            try:
                return self.reply(200, edit.load(q.get('path')))
            except edit.Refuse as e:
                return self.reply(409, {'error': str(e)})
        if u.path == '/api/integrations':                   # что подключено; секретов в ответе нет — только «задан»
            return self.reply(200, integ.state())
        self.reply(404, 'нет', 'text/plain')

    def start(self, sid, text, page, ask=None, prepare=None, images=()):
        if not chat.get(sid):
            raise Refuse('такого разговора нет')
        if sid in busy():
            raise Refuse('модель ещё отвечает — дождитесь ответа или остановите его')
        if len(busy()) >= chat.PARALLEL:
            raise Refuse(f'уже отвечают {len(busy())} разговора — дождитесь одного из них')
        threading.Thread(target=self.run_turn, args=(sid, text, page, ask, prepare, images), daemon=True).start()

    def run_turn(self, sid, text, page, ask, prepare=None, images=()):
        try:
            turn(sid, text, page, HUB.send, ask=ask, prepare=prepare, images=images)
        except chat.Refuse as e:
            HUB.send('chat', {'id': sid, 'kind': 'done', 'error': str(e), 'session': chat.get(sid)})
        except Exception as e:
            HUB.send('chat', {'id': sid, 'kind': 'done', 'error': f'{type(e).__name__}: {e}'[:300], 'session': chat.get(sid)})

    def bridge(self):
        """Вопрос модели от approve_mcp.py: свой ключ вместо заголовков страницы; ответ — когда человек решит."""
        if not secrets.compare_digest(self.headers.get('X-Workspace-Key') or '', ASK['key']) or self.headers.get('Origin'):
            return self.reply(403, {'error': 'не мост подтверждений'})
        try:
            n = int(self.headers.get('Content-Length') or 0)
            d = json.loads(self.rfile.read(min(n, 1_000_000)) or b'{}')
        except ValueError:
            return self.reply(400, {'error': 'не JSON'})
        allow, why = ask_human(d.get('tool'), d.get('input') or {}, HUB.send, str(d.get('sid') or ''))
        self.reply(200, {'allow': allow, 'message': why})

    def upload(self, q):
        n = int(self.headers.get('Content-Length') or 0)
        if n > UPLOAD_MAX:
            raise Refuse(f'файл больше {UPLOAD_MAX // 1024 // 1024} МБ')
        body = self.rfile.read(n)
        path = save_upload(q.get('name'), body)
        return self.reply(200, {'path': path, 'name': q.get('name'), 'size': n, 'image': bool(image_file(path))})

    def do_POST(self):
        # Соединение живёт дольше запроса (HTTP/1.1; Caddy держит его открытым). Тело, которое обработчик не дочитал
        # (выход, билет страниц, отказ до чтения), стало бы началом следующего запроса — «{}GET …» и ответ 501.
        raw = self.rfile
        body = self.rfile = _Counted(raw)
        try:
            self._post()
        finally:
            self.rfile = raw
            try:
                left = int(self.headers.get('Content-Length') or 0) - body.n
            except ValueError:
                left = 0
            if left > 1_000_000:
                self.close_connection = True
            elif left > 0:
                raw.read(left)

    def _post(self):
        if not self.host_ok():
            return
        u = urlparse(self.path)
        if u.path == '/api/permission/ask':
            if self.remote():                               # мост — только с этого Мака
                return self.reply(403, {'error': 'не мост подтверждений'})
            return self.bridge()
        if not self.guard():
            return
        if u.path == '/api/login':
            try:
                n = int(self.headers.get('Content-Length') or 0)
                return self.login(json.loads(self.rfile.read(min(n, 10_000)) or b'{}'))
            except auth.Refuse as e:
                return self.reply(403, {'error': str(e)})
            except ValueError:
                return self.reply(400, {'error': 'не JSON'})
        if not self.signed_in():
            return
        try:
            if u.path == '/api/logout':
                if self.sess:
                    AUTH.revoke(current=self.sess['key'])
                return self.reply(200, {'ok': True}, extra=[('Set-Cookie', f'{auth.COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0')])
            if u.path == '/api/auth/revoke':
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                n = AUTH.revoke(sid=str(body.get('id') or '') or None, every=bool(body.get('all')), current=self.sess['key'] if self.sess else '')
                return self.reply(200, {'revoked': n, **self.auth_state()})
            if u.path in ('/api/login/mark', '/api/push/subscribe', '/api/push/unsubscribe'):
                body = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 10_000)) or b'{}')
                if u.path == '/api/login/mark':             # «это я» / «это не я»: второе закрывает вход и проверяет
                    by = {'user': self.sess['user'] if self.sess else 'Мак', 'session': self.sess['id'] if self.sess else '',
                          'device': (self.sess or {}).get('device') or ua_short(self.headers.get('User-Agent'))}
                    try:
                        rec = AUTH.mark(str(body.get('id') or ''), bool(body.get('mine')), by)
                    except auth.Refuse as e:
                        return self.reply(409, {'error': str(e)})
                    if not body.get('mine'):
                        threading.Thread(target=announce_not_mine, args=(rec,), daemon=True).start()
                    HUB.send('data', {'all': True})
                    return self.reply(200, {**rec, 'what': login_what(rec), 'browser': ua_short(rec.get('ua')),
                                            'here': bool(self.sess and self.sess['id'] == rec['id']), 'bot': bot_on()})
                ep = str(body.get('endpoint') or '')
                if u.path == '/api/push/unsubscribe':
                    return self.reply(200, {'removed': AUTH.push_remove(ep)})
                if not webpush.allowed(ep):
                    return self.reply(400, {'error': 'адрес подписки — не служба пушей'})
                AUTH.push_add(ep, self.sess['id'] if self.sess else 'mac', self.sess['user'] if self.sess else '')
                return self.reply(200, {'ok': True})
            if u.path == '/api/pages-ticket':
                return self.reply(200, {'ticket': AUTH.ticket(self.sess['key'])} if self.sess else {})
            if u.path == '/api/upload':
                return self.upload({k: v[0] for k, v in parse_qs(u.query).items()})
            if u.path == '/api/note/attach':                # файл к заметке — рядом с ней, в её files/
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                n = int(self.headers.get('Content-Length') or 0)
                if n > edit.FILE_MAX:
                    raise Refuse(f'файл больше {edit.FILE_MAX // 1024 // 1024} МБ')
                return self.reply(200, edit.attach(q.get('path'), q.get('name'), self.rfile.read(n)))
            n = int(self.headers.get('Content-Length') or 0)
            if n > 1_000_000:
                raise Refuse('слишком большой запрос')
            data = json.loads(self.rfile.read(n) or b'{}')
            sid, page = str(data.get('sid') or ''), data.get('page') or {}
            if u.path == '/api/chat-image':
                image = image_file(data.get('path'))
                if image:
                    try:
                        with image.open('rb') as f:
                            content = f.read(UPLOAD_MAX + 1)
                        if len(content) <= UPLOAD_MAX:
                            return self.reply(200, content, vault.RAW[image.suffix.lower()])
                    except OSError:
                        pass
                return self.reply(404, {'error': 'Изображение недоступно'})
            if u.path == '/api/new':
                return self.reply(200, {'session': chat.new(prefs()['provider'])})
            if u.path == '/api/chat':
                text = str(data.get('text') or '').strip()
                if not text:
                    raise Refuse('пустое сообщение')
                late, row = arrived(data, sid, len(text))
                if late:
                    return self.reply(409, late)
                files = attached(data.get('files'))
                if DIGEST_ASK.search(text) and not data.get('confirmed') and not files and DIGEST['sid']:
                    chat_log(**row, verdict='дайджест уже идёт — открыт его разговор', why=None)
                    return self.reply(200, {'attach': DIGEST['sid']})
                if DIGEST_ASK.search(text) and not data.get('confirmed') and not files:
                    chat_log(**row, verdict='спрошены разделы дайджеста', why=None)
                    return self.reply(200, {'confirm': 'digest', 'sections': digest_sections()})
                if files:
                    text += '\n\nВложения: ' + ', '.join(Path(f).name for f in files)
                try:
                    self.start(sid, text, page, ('[вложения — файлы, которые человек прикрепил к сообщению: ' + ', '.join(files) + ']') if files else None,
                               images=[f for f in files if image_file(f)])
                except Refuse as e:
                    accepted(row, str(e))
                    raise
                accepted(row)
                return self.reply(200, {'ok': True})
            if u.path == '/api/digest':
                if DIGEST['sid']:                           # уже идёт — подхватить, второй не запускать
                    return self.reply(200, {'attach': DIGEST['sid']})
                shown, prepare = digest_message(data.get('sections'))
                self.start(sid, shown, page, prepare=prepare)
                return self.reply(200, {'ok': True})
            if u.path == '/api/action':
                done = action(str(data.get('name') or ''))
                HUB.send('data', {'action': data.get('name')})     # карточки перерисуются на месте, без перезагрузки
                return self.reply(200, {'ok': True, 'text': done})
            if u.path == '/api/settings':
                if set(data) == {'start'}:
                    return self.reply(200, {'start': save_start(data['start'])['start']})
                if set(data) == {'theme'}:
                    return self.reply(200, {'theme': save_theme(data['theme'])['theme']})
                if set(data) == {'models'}:                 # меню моделей чата — вкладка «Модели»
                    return self.reply(200, save_models(data['models']))
                return self.reply(200, {'schedule': save_settings(data)})
            if u.path == '/api/note/new':                   # мысль во входящие — запись руки человека, не модели
                result = edit.new(data.get('text'), cid=data.get('id'), at=data.get('at'))
                HUB.send('notes', {})
                return self.reply(200, result)
            if u.path == '/api/note/save':
                result = edit.save(data.get('path'), data.get('text'), data.get('rev'))
                HUB.send('notes', {})
                return self.reply(200, result)
            if u.path == '/api/note/delete':                # в корзину хранилища .trash/, не стирание
                result = edit.remove(data.get('path'), data.get('rev'))
                HUB.send('notes', {})
                return self.reply(200, result)
            if u.path == '/api/post/set' and socialpage.enabled():                   # время и сети поста — рукой человека; publish модель не ставит
                return self.reply(200, socialpage.set_post(data.get('path'), data.get('rev'), data.get('change')))
            if u.path == '/api/post/new' and socialpage.enabled():                   # пустой черновик в папке постов
                return self.reply(200, socialpage.new_post())
            if u.path == '/api/task/set':                   # строка задачи: галочка, день, время, срок, приоритет
                return self.reply(200, tasks.change(data))
            if u.path == '/api/task/note':                  # «создать заметку»: строка переезжает в tasks/<текст>.md
                return self.reply(200, tasks.make_note(data))
            if u.path == '/api/hub':                        # «Взять» / «Сдать» машину — lifeos hub take / release
                what = str(data.get('action') or '')
                if what not in ('take', 'release'):
                    raise Refuse('action: take или release')
                if what == 'release' and busy():
                    raise Refuse('идёт ход модели — дождитесь конца или остановите')
                hub_start(what, force=bool(data.get('force')))
                return self.reply(200, {'hub': hub_state()})
            if u.path == '/api/schedule/run':
                if DIGEST['sid']:
                    raise Refuse('дайджест уже идёт')
                threading.Thread(target=self.scheduled, daemon=True).start()
                return self.reply(200, {'ok': True})
            if u.path == '/api/stop':                       # sid — один разговор; без него — все
                deny_asks(sid or None)
                collect = stop_collect() if not sid or sid == DIGEST['sid'] else False
                return self.reply(200, {'stopped': chat.stop(sid or None) or collect})
            if u.path == '/api/prefs':
                return self.reply(200, {'prefs': save_prefs(data)})
            if u.path == '/api/permission/answer':
                answer_ask(data.get('id'), data.get('allow'))
                return self.reply(200, {'ok': True})
            if u.path == '/api/integrations':
                return self.reply(200, integ.save(str(data.get('item') or ''), data.get('values')))
            if u.path == '/api/integrations/check':
                return self.reply(200, integ.check(str(data.get('item') or '')))
            if u.path == '/api/integrations/issue':
                return self.reply(200, integ.issue(str(data.get('item') or ''), data.get('login'), data.get('password'), data.get('company') or ''))
            if u.path == '/api/rollback':
                rev = rollback(str(data.get('rev') or ''))
                HUB.send('pages', {'reload': True})
                return self.reply(200, {'rev': rev})
        except (Refuse, chat.Refuse, integ.Refuse, edit.Refuse) as e:
            return self.reply(409, {'error': str(e)})
        except (ValueError, TypeError, RuntimeError, subprocess.TimeoutExpired) as e:
            return self.reply(400, {'error': str(e)[:300]})
        self.reply(404, {'error': 'нет такого'})

    def scheduled(self):
        try:
            run_scheduled(HUB.send)
        except Exception as e:
            HUB.send('chat', {'kind': 'done', 'error': f'дайджест по расписанию: {e}'[:300]})

    def events(self):
        q = HUB.add()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'keep-alive')
        self.end_headers()
        try:
            self.wfile.write(b': ok\n\n')
            self.wfile.flush()
            # Очередь переполнилась (браузер не читал: телефон в фоне, медленный туннель) — HUB её выбросил, и события
            # сюда больше не придут. Тогда закрыть поток: браузер переподключится и перечитает состояние, иначе он
            # ждёт «done», который уже не придёт, и чат «думает» вечно. Пинг — событием: по нему страница видит, что
            # поток жив (комментарий EventSource не показывает).
            while HUB.alive(q):
                try:
                    msg = q.get(timeout=15)
                except queue.Empty:
                    msg = b'event: ping\ndata: {}\n\n'
                self.wfile.write(msg)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            HUB.drop(q)
            self.close_connection = True


class Pages(Base):
    """Порт страниц: отрисовка страниц, заметок и «Хранилища», данные представлений. Только чтение."""
    side = 1
    shell_port = 0

    @staticmethod
    def page_cookie(c):
        return ('Set-Cookie', f'{auth.PAGES_COOKIE}={c}; Path=/; HttpOnly; Secure; SameSite=Strict; '
                              f'Max-Age={auth.SESSION_DAYS * 86400}')

    def do_POST(self):
        # A page may exchange a single-use ticket, never write vault data.
        self.close_connection = True
        if self.path != '/auth' or not self.remote():
            return self.reply(404, '')
        if not self.host_ok():
            return
        if (self.headers.get('Origin') != f'https://{self.pair()[1]}' or
                self.headers.get('X-Workspace') != '1'):
            return self.reply(403, '')
        try:
            n = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            n = 0
        if not 0 < n <= 256:
            return self.reply(400, '')
        c = AUTH.redeem(self.rfile.read(n).decode('ascii', 'replace'))
        if not c:
            return self.reply(401, '')
        return self.reply(200, {'ok': True}, extra=[self.page_cookie(c)])

    def csp(self):
        shell = f'https://{self.pair()[0]}' if self.remote() else f'http://{self.hostname()}:{self.shell_port}'
        return (f"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                f"font-src 'self'; connect-src 'self'; object-src 'self'; frame-ancestors {shell}; base-uri 'none'; form-action 'none'")

    def do_GET(self):
        if not self.host_ok():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        # вид страницы — без данных, его можно и без входа (как /app/ оболочки): рамка открывается сразу, не дожидаясь
        # билета, а данные (/api/) спросят вход сами — страница тогда просит оболочку о билете (workspace-auth)
        if u.path == '/frame':
            # Serve the same versioned static assets outside older workers' /lib/ cache.
            html = with_versions((APP / 'page' / 'index.html').read_text(encoding='utf-8'))
            return self.reply(200, html.replace('="/lib/', '="/frame/lib/').encode(), 'text/html')
        if u.path.startswith('/frame/lib/'):
            return self.file(LIB.get(u.path[len('/frame/lib/'):]))
        if u.path == '/':
            return self.file(APP / 'page' / 'index.html')
        if u.path == '/sw.js':
            return self.file(APP / 'page' / 'sw.js')
        if u.path.startswith('/lib/fonts/'):
            return self.file(self.under(APP / 'static' / 'fonts', u.path[11:]))
        if u.path.startswith('/lib/'):
            return self.file(LIB.get(u.path[5:]))
        if self.remote():
            if u.path == '/auth':                       # билет оболочки → своя cookie; дальше — куда шли
                c = AUTH.redeem(q.get('t'))
                nxt = q.get('next') or '/'
                if not c or not nxt.startswith('/') or nxt.startswith('//'):
                    return self.reply(401, 'нужен вход в оболочку', 'text/plain; charset=utf-8')
                return self.reply(302, '', 'text/plain', [('Location', nxt), self.page_cookie(c)])
            if not AUTH.pages_session(self.cookie(auth.PAGES_COOKIE)):
                return self.reply(401, 'нужен вход в оболочку', 'text/plain; charset=utf-8')
        try:
            if u.path.startswith('/views/') and u.path.endswith('.js'):
                name = u.path[7:-3]
                return self.file(LOCAL / f'{name}.js' if NAME.fullmatch(name) else None)
            if u.path == '/api/page':
                p = next((x for x in pages() if x['id'] == q.get('id')), None)
                return self.reply(200, p) if p else self.reply(404, {'error': 'такой страницы нет'})
            if u.path == '/api/data':
                params = json.loads(q.get('params') or '{}')
                me = AUTH.pages_session_id(self.cookie(auth.PAGES_COOKIE)) if self.remote() else ''
                return self.reply(200, view_data(str(q.get('view') or ''), params if isinstance(params, dict) else {}, me))
            if u.path == '/api/vault/tree':
                return self.reply(200, vault.tree())
            if u.path == '/api/vault/file':
                found = vault.read(q.get('f') or '')
                return self.reply(200, found) if found else self.reply(404, {'error': 'такого файла в хранилище нет'})
            if u.path == '/api/vault/raw':
                found = vault.raw(q.get('f') or '', q.get('dl') == '1')
                if not found:
                    return self.reply(404, {'error': 'нет'})
                p, kind, attach = found
                extra = [('Content-Disposition', "attachment; filename*=UTF-8''" + quote(p.name))] if attach else []
                return self.reply(200, p.read_bytes(), kind, extra=extra)
            if u.path == '/api/resolve':
                return self.reply(200, {'path': resolve(q.get('name'))})
            if u.path == '/api/social' and socialpage.enabled():                     # «Соцсети»: выгрузки сетей и заметки постов — только чтение
                return self.reply(200, socialpage.data())
        except Refuse as e:
            return self.reply(409, {'error': str(e)})
        except (ValueError, subprocess.TimeoutExpired) as e:
            return self.reply(400, {'error': str(e)[:300]})
        self.reply(404, 'нет', 'text/plain')


class RemoteShell(Shell):
    always_remote = True


class RemotePages(Pages):
    always_remote = True


class WorkspaceServer(ThreadingHTTPServer):
    # A fresh service worker fetches all shell assets concurrently via the proxy.
    request_queue_size = 64


def serve(port):
    ensure()
    Shell.pages_port = port + 1
    Pages.shell_port = port
    ASK['port'] = port
    os.environ.setdefault('MCP_TOOL_TIMEOUT', str((ASK_WAIT + 60) * 1000))   # Claude Code ждёт ответа человека
    shell = WorkspaceServer(('127.0.0.1', port), Shell)
    pg = WorkspaceServer(('127.0.0.1', port + 1), Pages)
    shell.daemon_threads = pg.daemon_threads = True
    threading.Thread(target=pg.serve_forever, daemon=True).start()
    RemoteShell.pages_port, RemotePages.shell_port = port + 1, port
    for p, cls in ((port + 2, RemoteShell), (port + 3, RemotePages)):     # сюда ведёт туннель — только со входом
        srv = WorkspaceServer(('127.0.0.1', p), cls)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=scheduler, args=(HUB.send,), daemon=True).start()
    print(f'оболочка: http://127.0.0.1:{port}/  ·  для туннеля: :{port + 2}, :{port + 3}  ·  страницы: {PAGES}  ·  чат из {CWD}, режим {MODE}', flush=True)
    try:
        shell.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        chat.stop()


def main():
    ap = runtime_parser('workspace')
    a = ap.parse_args()
    if a.port is None:
        a.port = int(cfg.get('workspace_port') or 8794)
    if a.what == 'where':
        print(f'страницы={PAGES}\nсостояние={WS}\nчат_из={CWD}\nрежим={MODE}\nclaude={" ".join(claude_bin() or ["не найден"])}\n'
              f'извне={", ".join(d for d, _ in PAIRS) or "нет (workspace_domain)"} · страницы извне={", ".join(p for _, p in PAIRS if p) or "нет"} · '
              f'вход={"настроен" if AUTH.enabled() else "нет"}')
        return
    if a.what == 'run':
        return serve(a.port)
    if a.what == 'password':
        return auth.setup(AUTH, OWNER or 'Life OS', a.user, a.remove, a.rename)
    if a.what == 'refresh':
        if not a.which:
            ap.error('refresh: server или deepseek')
        try:
            print(action('refresh-' + a.which))
        except Refuse as e:
            sys.exit(f'не обновилось: {e}')
        return
    ps = pages()
    if not ps:
        hint = ('Run lifeos workspace run once to create the first page, then rerun lifeos workspace check.'
                if needs_seed() else 'Check the pages path or add a Markdown page with type: page in its front matter.')
        print(f'No workspace pages found. {hint}', file=sys.stderr)
    for p in ps:
        print(('✗ ' if p['error'] else '✓ ') + f'{p["id"]} — {p["title"]}' + (f': {p["error"]}' if p['error'] else ''))
    for e in check_local():
        print('✗ ' + e)
    sys.exit(1 if problems_now() or not ps else 0)


if __name__ == '__main__':
    main()
