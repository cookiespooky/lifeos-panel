"""Вход в оболочку `lifeos workspace` извне: пароль + код из приложения-аутентификатора, сессии, билеты страниц.

Нужен, только когда оболочку открывают не с этого компьютера (через туннель и nginx на `workspace_domain`). Запрос
с самого Мака (`127.0.0.1`, без заголовков прокси) входа не спрашивает: кто сидит за Маком, тому и так доступно всё.

- **Пароль** — только хеш scrypt (`CONF/workspace/login.json`, права 600); не короче 12 знаков.
- **Второй фактор** — TOTP (RFC 6238, 30 с, 6 цифр): секрет там же, код годится один раз.
- **Входов может быть несколько** (владелец и, например, технический для того, кто дорабатывает пульт; права у всех
  одни): у каждого свои пароль и код, человек находится по паре «пароль + код» — поля логина нет. Сессия помнит, чья
  она; смена пароля одного закрывает только его входы. Прежний `login.json` с одним входом читается как вход владельца.
- **Устройство** — имя из сертификата устройства (заголовок `X-Lifeos-Device` от Caddy пульта, dev/panel-passthrough)
  пишется в сессию и журнал: ему можно верить, адресу (`X-Real-IP`) — нет, его сообщает сервер перед Маком.
- **Подбор** — после 5 неверных попыток подряд вход закрыт на минуту, дальше пауза удваивается до часа; общая на
  всех (подбор с многих адресов не обходит её). Каждая попытка — строка в `WS/auth/log.jsonl`.
- **Сессия** — случайный токен в cookie `HttpOnly; Secure; SameSite=Lax` (Strict не шёл с
  переходом по ссылке из приложений; запись защищает `X-Workspace` и свой `Origin`); на диске — только его sha256. Живёт 30
  дней, без захода 14 дней — кончается. Список входов и «выйти везде» — в настройках оболочки.
- **Страницы** (другой поддомен) пускаются по билету: оболочка выдаёт одноразовый билет на 60 с, страница меняет его
  на свою cookie, привязанную к сессии оболочки, — отзыв сессии закрывает и её страницы.
- **Новый вход** — запись в `WS/auth/logins.json` (id — id сессии; последние `LOGINS_KEEP`): кто, когда, устройство,
  адрес, браузер и отметка `new` → `mine` («это я») или `not-mine` («это не я»). Отметка помнит, кто её поставил:
  подтверждение с того же входа видно на его странице. «Это не я» закрывает сессию входа и проверяет (`inspect`):
  неудачные попытки за `CHECK_DAYS` дней и их адреса, другие живые входы того же логина, неподтверждённые входы,
  закрыт ли вход после подбора, — с советом, что делать. «Это я» — один раз; «это не я» — и после «это я».
- **Пуш** — подписки браузеров (`WS/auth/push.json`): адрес службы пушей и сессия, с которой подписались (с Мака —
  `mac`). Подписка закрытой сессии в рассылку не идёт и забывается при рассылке.

    lifeos workspace password                 задать пароль и код владельца (спросит дважды, покажет ключ для приложения)
    lifeos workspace password --user Имя      то же для другого входа; --remove — убрать вход и закрыть его сессии
"""
import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import sys
import threading
import time
from pathlib import Path

LOCK = threading.Lock()
SESSION_DAYS, IDLE_DAYS = 30, 14
TICKET_TTL = 60
FAILS_FREE, LOCK_BASE, LOCK_MAX = 5, 60, 3600
LOGIN = re.compile(r'^[a-z][a-z0-9._-]{1,31}$')    # логин — латиницей: его набирают на телефоне и хранит связка ключей
LOGIN_RULE = 'логин — латиницей: строчные буквы, цифры, точка, _ и -, от 2 до 32 знаков, например example'
SCRYPT = {'n': 2 ** 15, 'r': 8, 'p': 1}
COOKIE, PAGES_COOKIE = 'ws_session', 'ws_pages'
LOGINS_KEEP, CHECK_DAYS = 100, 7


class Refuse(Exception):
    pass


class Store:
    """Файлы входа: учётка в папке ключей, сессии и журнал — в папке состояния оболочки."""

    def __init__(self, conf, ws, owner=''):
        self.owner = owner or 'владелец'                   # имя владельца: так зовётся прежний единственный вход
        self.login = Path(conf) / 'workspace' / 'login.json'
        self.dir = Path(ws) / 'auth'
        self.sessions = self.dir / 'sessions.json'
        self.state = self.dir / 'state.json'
        self.log_file = self.dir / 'log.jsonl'
        self.logins_file = self.dir / 'logins.json'
        self.push_file = self.dir / 'push.json'
        self.tickets = {}                                  # sha256(билет) → (сессия, срок); только в памяти

    # --- файлы ---
    def _read(self, f, default):
        try:
            return json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return default

    def _write(self, f, data, private=True):
        f.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(f.parent, 0o700)
        tmp = f.with_name(f.name + '.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(data, out, ensure_ascii=False)
        os.replace(tmp, f)

    # login.json: {"sign": …, "users": {имя: {salt, hash, n, r, p, totp, last_step, set}}}; прежний — один вход в корне
    def _users(self, d):
        if 'users' in d:
            return d['users']
        return {self.owner: dict(d)} if d.get('hash') else {}

    def users(self):
        return sorted(self._users(self._read(self.login, {})))

    def enabled(self):
        return any(u.get('hash') and u.get('totp') for u in self._users(self._read(self.login, {})).values())

    def log(self, **row):
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.log_file, 'a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps({'at': int(time.time()), **row}, ensure_ascii=False) + '\n')
        os.chmod(self.log_file, 0o600)

    # --- пароль и код ---
    def set_login(self, password, totp, user=None):
        if len(password) < 12:
            raise Refuse('пароль — не короче 12 знаков')
        named = bool(str(user or '').strip())
        user = str(user or self.owner).strip()[:40] or self.owner
        salt = secrets.token_bytes(16)
        h = hashlib.scrypt(password.encode(), salt=salt, maxmem=2 ** 26, **SCRYPT)
        with LOCK:
            d = self._read(self.login, {})
            users = self._users(d)
            # новый вход — латиницей; прежний (кириллицей, по имени владельца) меняет пароль как раньше, имя — rename_user
            if user not in users and named and not LOGIN.match(user):
                raise Refuse(LOGIN_RULE)
            users[user] = {'salt': salt.hex(), 'hash': h.hex(), **SCRYPT, 'totp': totp, 'last_step': 0, 'set': int(time.time())}
            self._write(self.login, {'sign': d.get('sign') or secrets.token_hex(32), 'users': users})
            self._close(user)                              # новый пароль — прежние входы этого человека закрыты

    def rename_user(self, old, new):
        """Другое имя входа — те же пароль, код и открытые сессии (вход ничего не перевыпускает)."""
        new = str(new or '').strip()
        if not LOGIN.match(new):
            raise Refuse(LOGIN_RULE)
        with LOCK:
            d = self._read(self.login, {})
            users = self._users(d)
            if old not in users:
                raise Refuse(f'нет входа «{old}»: есть {", ".join(sorted(users)) or "никакого"}')
            if new in users:
                raise Refuse(f'вход «{new}» уже есть')
            users[new] = users.pop(old)
            self._write(self.login, {'sign': d.get('sign') or secrets.token_hex(32), 'users': users})
            ss = self._read(self.sessions, {})
            for v in ss.values():
                if v.get('user', self.owner) == old:
                    v['user'] = new
            self._write(self.sessions, ss)

    def remove_user(self, user):
        with LOCK:
            d = self._read(self.login, {})
            users = self._users(d)
            if user not in users:
                raise Refuse(f'нет входа «{user}»: есть {", ".join(sorted(users)) or "никакого"}')
            users.pop(user)
            self._write(self.login, {'sign': d.get('sign') or secrets.token_hex(32), 'users': users})
            self._close(user)

    def _close(self, user):
        ss = self._read(self.sessions, {})
        keep = {k: v for k, v in ss.items() if v.get('user', self.owner) != user}   # сессии без имени — владельца
        self._write(self.sessions, keep)
        self.tickets = {t: v for t, v in self.tickets.items() if v[0] in keep}

    def _password_ok(self, d, password):
        h = hashlib.scrypt(str(password).encode(), salt=bytes.fromhex(d['salt']), n=d['n'], r=d['r'], p=d['p'], maxmem=2 ** 26)
        return hmac.compare_digest(h.hex(), d['hash'])

    def check(self, password, code, ip='', ua='', user=None, device=''):
        return self.check_login(password, code, ip, ua, user, device)[0]

    def check_login(self, password, code, ip='', ua='', user=None, device=''):
        """Пароль и код → (токен новой сессии, запись нового входа). Ошибка — Refuse с одним и тем же текстом (что именно не так, не говорим).
        `user` — логин со страницы входа (по нему телефон запоминает пароль): подходит только этот вход, имя — без
        учёта регистра. Без логина (прежняя страница входа) — как раньше, по паре «пароль + код»."""
        want = str(user).strip().casefold() if user is not None and str(user).strip() else None
        with LOCK:
            d = self._read(self.login, {})
            users = self._users(d)
            if not users:
                raise Refuse('вход не настроен: на Маке — lifeos workspace password')
            st = self._read(self.state, {'fails': 0, 'until': 0})
            now = time.time()
            if st['until'] > now:
                self.log(ok=False, ip=ip, device=device, ua=ua[:120], why='закрыто')
                raise Refuse(f'слишком много попыток — вход закрыт ещё на {int(st["until"] - now) // 60 + 1} мин')
            who, step = None, None
            for name, u in users.items():                  # хеш считается у каждого: по времени ответа не узнать, чей пароль
                pw = self._password_ok(u, password)
                st_ = totp_step(u['totp'], str(code or '').strip(), now)
                if (pw and st_ is not None and st_ > u.get('last_step', 0) and who is None
                        and (want is None or name.casefold() == want)):
                    who, step = name, st_
            if who is None:
                st['fails'] += 1
                if st['fails'] >= FAILS_FREE:
                    st['until'] = now + min(LOCK_MAX, LOCK_BASE * 2 ** (st['fails'] - FAILS_FREE))
                self._write(self.state, st)
                self.log(ok=False, ip=ip, device=device, ua=ua[:120], why='неверно')
                raise Refuse('логин, пароль или код не подошли' if want is not None else 'пароль или код не подошли')
            users[who]['last_step'] = step                 # код не годится второй раз
            self._write(self.login, {**d, 'users': users} if 'users' in d else users[who])
            self._write(self.state, {'fails': 0, 'until': 0})
            token = secrets.token_urlsafe(32)
            ss = self._read(self.sessions, {})
            sess = {'id': secrets.token_hex(4), 'user': who, 'created': int(now), 'seen': int(now), 'ip': ip, 'device': device, 'ua': ua[:160]}
            ss[_h(token)] = sess
            self._write(self.sessions, ss)
            self.log(ok=True, user=who, ip=ip, device=device, ua=ua[:120])
            rec = {'id': sess['id'], 'user': who, 'at': int(now), 'ip': ip, 'device': device, 'ua': ua[:160], 'mark': 'new'}
            ls = self._read(self.logins_file, [])
            self._write(self.logins_file, ([x for x in ls if x.get('id') != rec['id']] + [rec])[-LOGINS_KEEP:])
            return token, rec

    # --- сессии ---
    def session(self, token, ip='', device=''):
        """Живая сессия по токену из cookie или None; отмечает заход."""
        if not token:
            return None
        key = _h(token)
        with LOCK:
            ss = self._read(self.sessions, {})
            s = ss.get(key)
            now = time.time()
            if not s or now - s['created'] > SESSION_DAYS * 86400 or now - s['seen'] > IDLE_DAYS * 86400:
                if s:
                    ss.pop(key)
                    self._write(self.sessions, ss)
                return None
            if now - s['seen'] > 60:
                s['seen'], s['ip'] = int(now), ip or s.get('ip', '')
                s['device'] = device or s.get('device', '')
                self._write(self.sessions, ss)
            return {**s, 'key': key}

    def listing(self, current=''):
        ss = self._read(self.sessions, {})
        return [{k: v for k, v in s.items()} | {'current': key == current} for key, s in
                sorted(ss.items(), key=lambda x: -x[1]['seen'])]

    def revoke(self, sid=None, every=False, current=''):
        with LOCK:
            ss = self._read(self.sessions, {})
            keep = {} if every else {k: s for k, s in ss.items() if s['id'] != sid and not (sid is None and k == current)}
            self._write(self.sessions, keep)
            alive = set(keep)
            self.tickets = {t: v for t, v in self.tickets.items() if v[0] in alive}
            return len(ss) - len(keep)

    def _alive(self, s, now):
        return now - s['created'] <= SESSION_DAYS * 86400 and now - s['seen'] <= IDLE_DAYS * 86400

    def alive_ids(self):
        now = time.time()
        return {s['id'] for s in self._read(self.sessions, {}).values() if self._alive(s, now)}

    # --- новые входы: «это я» / «это не я» ---
    def logins(self, mark=None):
        """Записи входов, новые — первыми; mark — только с этой отметкой."""
        ls = self._read(self.logins_file, [])
        return [x for x in reversed(ls) if mark is None or x.get('mark') == mark]

    def login_record(self, lid):
        rec = next((x for x in self._read(self.logins_file, []) if x.get('id') == lid), None)
        if not rec:
            return None
        now = time.time()
        s = next((s for s in self._read(self.sessions, {}).values() if s['id'] == lid), None)
        return {**rec, 'alive': bool(s and self._alive(s, now)), 'seen': (s or {}).get('seen', 0)}

    def mark(self, lid, mine, by):
        """«Это я» или «это не я» (закрыть сессию входа и проверить). by — кто отметил: user, session, device."""
        now = int(time.time())
        with LOCK:
            ls = self._read(self.logins_file, [])
            rec = next((x for x in ls if x.get('id') == lid), None)
            if not rec:
                raise Refuse('такого входа нет — записи хранятся для последних входов')
            if by.get('session') and by['session'] == lid:   # вошедший свой вход не отмечает — только другое устройство
                raise Refuse('свой вход отмечают с другого устройства или с Мака')
            if rec.get('mark') == 'not-mine':
                raise Refuse('этот вход уже отмечен «это не я» и закрыт')
            if mine and rec.get('mark') == 'mine':
                raise Refuse('этот вход уже подтверждён')
            rec['mark'] = 'mine' if mine else 'not-mine'
            rec['by'] = {**{k: str(by.get(k) or '')[:60] for k in ('user', 'session', 'device')}, 'at': now}
            if not mine:
                ss = self._read(self.sessions, {})
                keep = {k: s for k, s in ss.items() if s['id'] != lid}
                rec['closed'] = len(keep) < len(ss)
                self._write(self.sessions, keep)
                self.tickets = {t: v for t, v in self.tickets.items() if v[0] in keep}
            self._write(self.logins_file, ls)
        if mine:
            return self.login_record(lid)
        report = self.inspect(rec)
        with LOCK:
            ls = self._read(self.logins_file, [])
            for x in ls:
                if x.get('id') == lid:
                    x['check'] = report
            self._write(self.logins_file, ls)
        return self.login_record(lid)

    def inspect(self, rec, now=None):
        """Проверка после «это не я»: только чтение журнала, сессий и записей входов."""
        now = now or time.time()
        since, user = now - CHECK_DAYS * 86400, rec.get('user', '')
        fails, last_fail, ips, oks = 0, 0, {}, 0
        try:
            rows = self.log_file.read_text(encoding='utf-8').splitlines()
        except OSError:
            rows = []
        for line in rows:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get('at', 0) < since:
                continue
            if r.get('ok'):
                oks += r.get('user') == user
            else:
                fails += 1
                last_fail = max(last_fail, r.get('at', 0))
                ip = r.get('device') or r.get('ip') or '?'
                ips[ip] = ips.get(ip, 0) + 1
        others = [{k: s.get(k, '') for k in ('id', 'created', 'seen', 'ip', 'device', 'ua')}
                  for s in self._read(self.sessions, {}).values()
                  if s.get('user', self.owner) == user and s['id'] != rec['id'] and self._alive(s, now)]
        unconfirmed = [x['id'] for x in self._read(self.logins_file, []) if x.get('mark') == 'new' and x.get('id') != rec['id']]
        locked = self._read(self.state, {}).get('until', 0) > now
        cmd = 'lifeos workspace password' + ('' if user == self.owner else f' --user {user}')
        advice = [f'Пароль и код входа «{user}» знает кто-то ещё: смените их на Маке — `{cmd}`. '
                  f'Это закроет все входы «{user}»; войти снова — новыми паролем и кодом.']
        if others:
            advice.append(f'У «{user}» ещё {len(others)} открытых входов — не ваши закройте «Выйти» (Настройки → Входы).')
        if unconfirmed:
            advice.append(f'Неподтверждённых входов: {len(unconfirmed)} — отметьте их на «Сегодня».')
        if fails:
            advice.append(f'Неудачных попыток за {CHECK_DAYS} дн.: {fails} — пароль подбирали; '
                          'новый пароль — длинный и нигде больше не используемый.')
        return {'at': int(now), 'days': CHECK_DAYS, 'fails': fails, 'last_fail': last_fail,
                'fail_from': sorted(ips.items(), key=lambda x: -x[1])[:5], 'logins': oks, 'others': others,
                'unconfirmed': unconfirmed, 'locked': locked, 'advice': advice}

    # --- подписки на пуш ---
    def push_add(self, endpoint, session, user=''):
        with LOCK:
            d = self._read(self.push_file, {})
            d[str(endpoint)] = {'session': session, 'user': user, 'added': int(time.time())}
            self._write(self.push_file, d)

    def push_remove(self, endpoint):
        with LOCK:
            d = self._read(self.push_file, {})
            gone = d.pop(str(endpoint), None)
            self._write(self.push_file, d)
            return bool(gone)

    def push_has(self, endpoint):
        return str(endpoint) in self._read(self.push_file, {})

    def push_targets(self, skip=''):
        """Адреса подписок живых сессий (и Мака), кроме сессии skip; подписки закрытых сессий забываются."""
        alive = self.alive_ids()
        with LOCK:
            d = self._read(self.push_file, {})
            keep = {e: v for e, v in d.items() if v.get('session') == 'mac' or v.get('session') in alive}
            if len(keep) < len(d):
                self._write(self.push_file, keep)
        return [e for e, v in keep.items() if not skip or v.get('session') != skip]

    # --- билеты страниц ---
    def ticket(self, session_key):
        t = secrets.token_urlsafe(24)
        now = time.time()
        with LOCK:
            self.tickets = {k: v for k, v in self.tickets.items() if v[1] > now}
            self.tickets[_h(t)] = (session_key, now + TICKET_TTL)
        return t

    def redeem(self, ticket):
        """Билет → cookie страниц: `<ключ сессии>.<подпись>`; годится, пока жива сессия оболочки."""
        with LOCK:
            v = self.tickets.pop(_h(str(ticket or '')), None)
        if not v or v[1] < time.time():
            return None
        return v[0] + '.' + self._sign(v[0])

    def pages_session_id(self, cookie):
        """id сессии оболочки по cookie страниц или ''."""
        key, _, sig = str(cookie or '').partition('.')
        if not key or not hmac.compare_digest(sig, self._sign(key)):
            return ''
        return (self._read(self.sessions, {}).get(key) or {}).get('id', '')

    def pages_session(self, cookie):
        key, _, sig = str(cookie or '').partition('.')
        if not key or not hmac.compare_digest(sig, self._sign(key)):
            return False
        with LOCK:
            return key in self._read(self.sessions, {})

    def _sign(self, key):
        d = self._read(self.login, {})
        return hmac.new(bytes.fromhex(d.get('sign') or d.get('hash') or '00'), key.encode(), hashlib.sha256).hexdigest()


def _h(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


# --- TOTP, RFC 6238 ---

def totp_at(secret, step):
    key = base64.b32decode(secret.upper() + '=' * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    o = mac[-1] & 15
    return f'{(struct.unpack(">I", mac[o:o + 4])[0] & 0x7fffffff) % 10 ** 6:06d}'


def totp_step(secret, code, now=None):
    """Шаг, на котором код верен (±1 шаг на расхождение часов), или None."""
    if not (len(code) == 6 and code.isdigit()):
        return None
    t = int((now or time.time()) // 30)
    for s in (t, t - 1, t + 1):
        if hmac.compare_digest(totp_at(secret, s), code):
            return s
    return None


def setup(store, owner='Life OS', user=None, remove=False, rename=None):
    """`lifeos workspace password [--user логин] [--remove | --rename новый]`: пароль дважды, новый ключ кода и
    проверка кода из приложения перед записью; --remove — убрать вход; --rename — другое имя, пароль и код те же."""
    if user is None and store.owner not in store.users():
        if not store.users() and not rename:
            sys.exit('укажите логин латиницей: lifeos workspace password --user example')
        if not rename:
            sys.exit(f'чей вход? --user {" | ".join(store.users())}')
    user = user or store.owner
    if rename:
        try:
            store.rename_user(user, rename)
        except Refuse as e:
            sys.exit(str(e))
        return print(f'Вход «{user}» теперь «{rename}»: пароль, код и открытые сессии те же. Входы: {", ".join(store.users())}.')
    if user not in store.users() and not LOGIN.match(user):
        sys.exit(LOGIN_RULE)
    if remove:
        store.remove_user(user)
        return print(f'Вход «{user}» убран, его сессии закрыты. Остались: {", ".join(store.users()) or "никакого"}.')
    if not sys.stdin.isatty():
        sys.exit('запускать в терминале: пароль спрашивается без показа на экране')
    p1 = getpass.getpass('Новый пароль (не короче 12 знаков): ')
    if len(p1) < 12:
        sys.exit('слишком короткий — ничего не записано')
    if getpass.getpass('Ещё раз: ') != p1:
        sys.exit('пароли не совпали — ничего не записано')
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')
    label = f'Life OS:{owner}{"" if user == store.owner else " · " + user}'.replace(' ', '%20')
    print('\nДобавьте код в приложение-аутентификатор (Пароли на iPhone, Яндекс Ключ, Google Authenticator, 1Password):')
    print('  ключ вручную:', ' '.join(secret[i:i + 4] for i in range(0, len(secret), 4)))
    print('  или ссылкой: ', f'otpauth://totp/{label}?secret={secret}&issuer=Life%20OS&digits=6&period=30')
    for _ in range(3):
        code = input('\nШесть цифр из приложения, чтобы проверить: ').strip()
        if totp_step(secret, code) is not None:
            store.set_login(p1, secret, user)
            print(f'Готово: пароль и код «{user}» записаны, его прежние входы закрыты. Входы: {", ".join(store.users())}.')
            return
        print('не подошёл — проверьте время на телефоне и ключ')
    sys.exit('код так и не подошёл — ничего не записано')
