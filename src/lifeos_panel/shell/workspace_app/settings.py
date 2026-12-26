"""Раздел «Настройки» пульта: подключения, их ключи и секреты.

Подключение живёт на своей вкладке настроек (`tab`): «Интеграции» — по умолчанию, «Сайт» — адрес, счётчик и ссылки
сайта, его метрики и снимок сервера, «Модели» — модель по ключу (меню моделей чата пишет оболочка, `workspace.py`).

Страница узнаёт только, задан ли секрет, — само значение сервер наружу не отдаёт никогда. Записать можно лишь то, что
названо в `items()`: адреса и названия — строкой в `lifeos.yaml` хранилища (значение проверяется по образцу),
секреты — файлом в `CONF` с правами 600. Всё остальное в `lifeos.yaml` (что включено, что разрешено модели) со
страницы не меняется. Пустое поле секрета — «оставить как есть»; убрать секрет со страницы нельзя.
"""
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import CLI_RUN, CONF, CONFIG, VAULT, cfg, lst  # noqa: E402
from core import tg_tool_unavailable  # noqa: E402

LOCK = threading.Lock()
MARK = '# Подключения — пишет страница настроек пульта'
HOST = r'[A-Za-z0-9.-]{3,100}'
MAIL = r'[^\s#"\'\[\],]{1,64}@[A-Za-z0-9.-]{3,100}'
NAME = r'[^\n\r#"\'\[\]]{1,100}'
WORD = r'-?[\w.@-]{1,80}'
SITE_LINK = r'[^\n\r#"\'\[\],=]{1,60} = https?://[^\s,\[\]"\'#]{3,300}'   # «подпись = адрес» для карточки сайта


class Refuse(Exception):
    pass


def y(key, label, pattern, hint='', many=False):
    """Строка lifeos.yaml; many — список `[a, b]`, на странице по пункту в строке, образец — у каждого пункта."""
    return {'key': key, 'label': label, 'kind': 'yaml', 're': pattern, 'hint': hint, 'many': many}


def s(key, label, hint=''):
    return {'key': key, 'label': label, 'kind': 'secret', 'hint': hint}


def info(label, text, ok=True):
    return {'key': '', 'label': label, 'kind': 'info', 'text': text, 'set': ok}


def has(name):
    f = CONF / name
    return f.is_file() and f.stat().st_size > 0


def items():
    """Подключения хранилища. Порядок — порядок на странице."""
    chain = cfg.get('mail_keychain')
    sber = [('sber/secret', 'секрет приложения'), ('sber/client.pem', 'сертификат'), ('sber/tokens.json', 'токены')]
    cals = [str(x) for x in (lst('calendars') or [])]
    mp = [('mp/wb', 'Wildberries'), ('mp/ozon', 'Ozon'), ('mp/ym', 'Яндекс Маркет'), ('mp/avito', 'Авито')]
    tg_missing = tg_tool_unavailable()
    tg_field = [info('tg-tool', tg_missing, False)] if tg_missing else []
    from workspace_app import socialpage
    entries = [
        {'id': 'site', 'tab': 'site', 'title': 'Сайт', 'what': 'Свой сайт: карточка «Сайт» на «Сегодня» и метрики в сводке (`lifeos metrics`) — по его адресу.',
         'how': 'Адрес — домен без https://. Счётчик Метрики — номер из её кабинета: он может стоять на нескольких доменах, '
                'визиты считаются только по этому адресу. Ссылки — по одной в строке: «подпись = адрес», они встают кнопками в карточку.',
         'link': 'https://metrika.yandex.ru/list', 'check': None,
         'fields': [y('site_host', 'адрес сайта', HOST, 'example.ru'), y('metrika_counter', 'счётчик Метрики', r'\d{4,12}', '00000000'),
                    y('site_links', 'ссылки карточки', SITE_LINK, 'Вебмастер = https://webmaster.yandex.ru', many=True)]},
        {'id': 'mail', 'title': 'Почта', 'what': 'Письма ящика читаются; ничего не отправляется и не отмечается прочитанным.',
         'how': 'Нужен пароль приложения, а не пароль от почты. В Яндексе: Яндекс ID → Безопасность → Пароли приложений → «Почта».',
         'link': 'https://id.yandex.ru/security/app-passwords', 'check': ['mail', 'folders'],
         'fields': [y('mail_host', 'сервер IMAP', HOST, 'imap.yandex.ru'), y('mail_account', 'адрес ящика', MAIL, 'name@example.com'),
                    info('пароль приложения', f'в Связке ключей macOS, запись «{chain}»') if chain else s('mail-password', 'пароль приложения')]},
        {'id': 'yougile', 'title': 'YouGile', 'what': 'Доска сделок читается по колонкам; задачи на ней не создаются и не переносятся.',
         'how': 'Ключ выпускается под входом владельца компании в YouGile — формой ниже; пароль нужен один раз и не сохраняется. '
                'Потом «Проверить» покажет доски: название нужной — в поле «доска сделок».',
         'link': 'https://ru.yougile.com/api-v2#/', 'check': ['yougile', 'boards'], 'issue': True,
         'fields': [s('yougile/key', 'ключ API'), y('yougile_board', 'доска сделок', NAME, 'название или id доски'),
                    y('yougile_company', 'компания', NAME, 'если у аккаунта их несколько')]},
        {'id': 'sber', 'title': 'Сбер, счёт', 'what': 'Операции по счёту читаются; платежей из системы нет.',
         'how': 'Сертификат и токены ставятся в терминале: `lifeos sber setup <файл.p12>` и `lifeos sber token`. Токен обновления '
                'меняется при каждом обращении к банку, поэтому со страницы эта папка не правится.',
         'link': 'https://developers.sber.ru/docs/ru/sber-api/overview', 'check': ['sber', 'check'],
         'fields': [info('client_id', str(cfg.get('sber_client_id') or 'не задан — sber_client_id в lifeos.yaml'), bool(cfg.get('sber_client_id')))]
                   + [info(label, 'на месте' if has(name) else 'нет', has(name)) for name, label in sber]},
        {'id': 'bot', 'title': 'Telegram — бот-приёмник', 'what': 'Бот принимает пересланное владельцем и сообщения рабочих групп, куда его добавили.',
         'how': 'Бот подключает отдельный tg-tool; настройка — в его AI-SETUP.md. Токен хранится только на машине бота.',
         'link': '', 'check': ['bot', 'status'],
         'fields': tg_field + [info('сервер', str(cfg.get('bot_host') or 'не задан'), bool(cfg.get('bot_host'))),
                    info('ключ владельца', 'на этом компьютере' if has('bot/owner.key') else 'нет', has('bot/owner.key'))]},
        {'id': 'telegram-account', 'title': 'Telegram — личный аккаунт',
         'what': 'Новые сообщения читаются без отметки о прочтении; отправки из аккаунта нет.',
         'how': 'Личный аккаунт подключает отдельный tg-tool по его AI-SETUP.md; файл сессии — ключ от аккаунта.',
         'link': '', 'check': ['tg', '--list'], 'fields': tg_field},
        {'id': 'model', 'tab': 'models', 'title': 'Модель по ключу', 'what': 'Разбор без Claude Code — когда агента рядом нет. Телефоны и реквизиты такой модели не отдаются.',
         'how': 'Ключ берётся в кабинете поставщика модели; адрес — любой с OpenAI-совместимым /chat/completions.',
         'link': 'https://platform.deepseek.com/api_keys', 'check': None,
         'fields': [s('model-key', 'ключ модели'), y('model_url', 'адрес', r'https://[\w./:-]{3,200}', 'https://api.deepseek.com'),
                    y('model_name', 'модель', WORD, 'deepseek-chat')]},
        {'id': 'social', 'title': 'Соцсети', 'what': 'Статистика постов читается; публикация включается отдельно, не здесь.',
         'how': 'Токены выдаёт каждая сеть в своём кабинете разработчика: `lifeos social --help` говорит, какие права нужны.',
         'link': '', 'check': ['social', 'check'],
         'fields': [y('vk_owner', 'ВКонтакте: сообщество', WORD, '-123456'), s('vk-token', 'ВКонтакте: токен'),
                    y('telegram_channel', 'Telegram: канал', WORD, 'имя без @'), s('telegram-post-token', 'Telegram: токен бота канала'),
                    s('instagram-token', 'Instagram: токен'), s('threads-token', 'Threads: токен')]},
        {'id': 'stats', 'tab': 'site', 'title': 'Сервер и сайт', 'what': 'Снимок сервера и сайта для карточек пульта: нагрузка, сервисы, посещаемость. Только чтение.',
         'how': 'Свой сборщик статистики на сервере: адрес и токен печатает `lifeos/stats-server/deploy.sh --pervyy`.',
         'link': '', 'check': ['workspace', 'refresh', 'server'],
         'fields': [y('stats_url', 'адрес', r'https://[\w./:-]{3,200}', 'https://stats.example.ru'), s('stats-token', 'токен')]},
        {'id': 'calendar', 'title': 'Календари', 'what': 'События читаются; в календарь ничего не пишется.',
         'how': 'Календари называются в `lifeos.yaml` (`calendars: [Работа, Личное]`), у каждого — файл `calendar/<имя>` в папке '
                'ключей: закрытый адрес .ics или CalDAV с паролем приложения. Как его получить — `lifeos cal --help`.',
         'link': '', 'check': ['cal', 'check'],
         'fields': [info(n, 'на месте' if has('calendar/' + n) else 'нет файла', has('calendar/' + n)) for n in cals]
                   or [info('календари', 'не названы — calendars в lifeos.yaml', False)]},
        {'id': 'mp', 'title': 'Маркетплейсы', 'what': 'Заказы, остатки, отзывы и деньги читаются; ответить, поменять цену или остаток отсюда нельзя.',
         'how': 'Ключ каждой площадки кладётся в терминале: `lifeos mp key <площадка>` — что выпустить в кабинете, команда скажет.',
         'link': '', 'check': ['mp', 'check'],
         'fields': [info(label, 'на месте' if has(name) else 'нет', has(name)) for name, label in mp]},
        {'id': 'wordstat', 'title': 'Вордстат', 'what': 'Частоты запросов в Яндексе для статей. Платно: 20–50 ₽ за 1000 запросов, тратит только команда с подтверждением.',
         'how': 'Сервисный аккаунт Yandex Cloud с ролью search-api.webSearch.user и его API-ключ; каталог — если у ключа он не свой.',
         'link': 'https://console.yandex.cloud/', 'check': ['wordstat', 'status'],
         'fields': [s('yandex-cloud-key', 'API-ключ'), y('yc_folder', 'каталог', WORD, 'b1g…')]},
        {'id': 'metrics', 'tab': 'site', 'title': 'Вебмастер и Метрика', 'what': 'Показы, клики и визиты сайта за неделю — для сводки. Только чтение.',
         'how': 'OAuth-токен Яндекса с доступом к Вебмастеру и Метрике (README `lifeos metrics`).',
         'link': 'https://oauth.yandex.ru/', 'check': ['metrics', 'site', '--dry-run'],
         'fields': [s('yandex-token', 'токен')]},
        {'id': 'tg', 'title': 'Telegram — личный аккаунт', 'what': 'Читается только по прямому разрешению владельца; дайджест берёт Telegram у бота-приёмника.',
         'how': 'Вход — в терминале: `lifeos tg login`; ключи приложения — в `telegram.env` папки ключей.',
         'link': 'https://my.telegram.org', 'check': None,
         'fields': [info('ключи приложения', 'на месте' if has('telegram.env') else 'нет', has('telegram.env'))]},
    ]
    return [item for item in entries if item['id'] != 'social' or socialpage.enabled()]


def state():
    """То, что видит страница: поля со значениями из lifeos.yaml и отметкой «задан» у секретов. Самих секретов нет."""
    out = []
    for it in items():
        fields = []
        for f in it['fields']:
            if f['kind'] == 'yaml':
                v = cfg.get(f['key'], '')
                v = ('\n' if f['many'] else ', ').join(map(str, v)) if isinstance(v, list) else str(v or '')
                fields.append({'key': f['key'], 'label': f['label'], 'kind': 'yaml', 'value': v, 'hint': f['hint'], 'set': bool(v),
                               'many': f['many']})
            elif f['kind'] == 'secret':
                fields.append({'key': f['key'], 'label': f['label'], 'kind': 'secret', 'set': has(f['key'])})
            else:
                fields.append({'key': '', 'label': f['label'], 'kind': 'info', 'text': f['text'], 'set': f['set']})
        main = [f for f in fields if f['kind'] != 'yaml' or f['key'] not in ('yougile_company', 'model_url', 'model_name', 'yc_folder', 'site_links')]
        done = sum(1 for f in main if f['set'])
        out.append({'id': it['id'], 'tab': it.get('tab') or 'integrations', 'title': it['title'], 'what': it['what'], 'how': it['how'], 'link': it['link'],
                    'check': bool(it['check']), 'issue': bool(it.get('issue')), 'fields': fields,
                    'state': 'on' if done == len(main) else 'part' if done else 'off'})
    return {'conf': str(CONF), 'config': str(CONFIG), 'items': out}


def set_yaml(pairs):
    """Ключи в lifeos.yaml: строка ключа заменяется на месте, новой — место в конце под своей пометкой, пустое убирает."""
    lines = CONFIG.read_text(encoding='utf-8').rstrip('\n').split('\n')
    for k, v in pairs.items():
        at = next((i for i, l in enumerate(lines) if re.match(rf'^{re.escape(k)}:(\s|$)', l)), None)
        if v:
            if at is None:
                if MARK not in lines:
                    lines += ['', MARK]
                lines.append(f'{k}: {v}')
            else:
                tail = re.search(r'\s+#.*$', lines[at])                  # пояснение в конце строки остаётся
                lines[at] = f'{k}: {v}' + (tail.group(0) if tail else '')
            cfg[k] = [x.strip() for x in v[1:-1].split(',') if x.strip()] if v.startswith('[') and v.endswith(']') else v
        else:
            if at is not None:
                del lines[at]
            cfg.pop(k, None)
    tmp = CONFIG.with_name(CONFIG.name + '.new')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, CONFIG)


def put_secret(name, value):
    f = CONF / name
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.new')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # закрыт от чужих с первой секунды
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        out.write(value + '\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, f)


def save(item, values):
    it = next((i for i in items() if i['id'] == item), None)
    if not it or not isinstance(values, dict):
        raise Refuse('такого подключения нет')
    known = {f['key']: f for f in it['fields'] if f['kind'] in ('yaml', 'secret')}
    yaml, secrets = {}, {}
    for k, v in values.items():
        f = known.get(k)
        if not f:
            raise Refuse(f'«{k}» со страницы не меняется')
        v = str(v or '').strip()
        if f['kind'] == 'yaml' and f['many']:                            # список: пункт в строке, каждый по образцу
            got = [x.strip() for x in v.replace('\r', '').split('\n') if x.strip()]
            bad = next((x for x in got if not re.fullmatch(f['re'], x)), None)
            if bad is not None:
                raise Refuse(f'{f["label"]}: «{bad[:60]}» не похоже на ожидаемое' + (f' (например, {f["hint"]})' if f['hint'] else ''))
            was = cfg.get(k) or []
            if got != ([str(x) for x in was] if isinstance(was, list) else [str(was)]):
                yaml[k] = '[' + ', '.join(got) + ']' if got else ''
        elif f['kind'] == 'yaml':
            if v and not re.fullmatch(f['re'], v):
                raise Refuse(f'{f["label"]}: значение не похоже на ожидаемое' + (f' (например, {f["hint"]})' if f['hint'] else ''))
            if v != str(cfg.get(k, '') or ''):
                yaml[k] = v
        elif v:                                                          # пустой секрет — оставить как есть
            if len(v) > 4000 or '\n' in v or '\r' in v:
                raise Refuse(f'{f["label"]}: одна строка до 4000 знаков')
            secrets[k] = v
    with LOCK:
        for k, v in secrets.items():
            put_secret(k, v)
        if yaml:
            set_yaml(yaml)
    return state()


def check(item):
    """Проверка связи той же командой, что в терминале; её вывод — на страницу."""
    it = next((i for i in items() if i['id'] == item), None)
    if not it or not it['check']:
        raise Refuse('у этого подключения проверки нет')
    missing = tg_tool_unavailable() if item in ('bot', 'telegram-account') else None
    if missing:
        return {'ok': False, 'text': 'не установлено: ' + missing}
    try:
        p = subprocess.run([*CLI_RUN, *it['check']], cwd=VAULT, capture_output=True, text=True, timeout=90, encoding='utf-8')
    except subprocess.TimeoutExpired:
        return {'ok': False, 'text': 'проверка не ответила за 90 секунд'}
    return {'ok': p.returncode == 0, 'text': ((p.stdout or '') + (p.stderr or '')).strip()[-4000:] or 'ответа нет'}


def issue(item, login, password, company=''):
    """Issue and store a key through the core CLI, with credentials on stdin only."""
    if item != 'yougile':
        raise Refuse('ключ по логину и паролю выпускается только для YouGile')
    from core import issue_yougile
    try:
        result = issue_yougile(str(login or '').strip(), str(password or ''), str(company or cfg.get('yougile_company') or '').strip())
    except RuntimeError as error:
        raise Refuse(str(error))
    if result.get('needs_company'):
        raise Refuse('у аккаунта несколько компаний — впишите название в поле «компания»: ' + ', '.join(result['companies']))
    return {**state(), 'issued': result['issued_for']}
