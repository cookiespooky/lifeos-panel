"""Пуш оболочки на телефон и в браузер (Web Push, RFC 8030 и 8292) — без зависимостей.

Пуш уходит **без содержимого**: шифрование тела (RFC 8291) требует AES-GCM, которого нет в стандартной библиотеке.
Сервис-воркер, получив пустой пуш, сам спрашивает у оболочки, о чём он (`/api/push/last`, со своей cookie), и
показывает уведомление; спросить не вышло — общее «новый вход в пульт». Поэтому через Apple или Google не уходит ни
строки о входе — только «будильник».

- **Ключ VAPID** — P-256, создаётся при первом обращении: `CONF/workspace/vapid.json` (600). Открытая часть — в
  `applicationServerKey` подписки; новый ключ — старые подписки перестают работать, телефон подписывается заново.
- **Подпись** — ES256 (ECDSA P-256 + SHA-256) здесь же, на целых числах Python: подпись раз в пуш, скорость не важна.
- **Куда** — только на адреса известных служб пушей (`HOSTS`): адрес подписки присылает браузер, Мак по чужому адресу
  не ходит. Ответ 404 или 410 — подписка умерла, её надо забыть (`send` возвращает `gone`).
"""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

# --- P-256 (secp256r1) ---
P = 2 ** 256 - 2 ** 224 + 2 ** 192 + 2 ** 96 - 1
A = P - 3
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)

HOSTS = ('push.apple.com', 'fcm.googleapis.com', 'push.services.mozilla.com', 'notify.windows.com',
         'android.googleapis.com')
TTL = 86400


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0] and (p[1] + q[1]) % P == 0:
        return None
    if p == q:
        m = (3 * p[0] * p[0] + A) * pow(2 * p[1], -1, P) % P
    else:
        m = (q[1] - p[1]) * pow(q[0] - p[0], -1, P) % P
    x = (m * m - p[0] - q[0]) % P
    return x, (m * (p[0] - x) - p[1]) % P


def _mul(k, p=G):
    out = None
    while k:
        if k & 1:
            out = _add(out, p)
        p = _add(p, p)
        k >>= 1
    return out


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def public_bytes(d):
    x, y = _mul(d)
    return b'\x04' + x.to_bytes(32, 'big') + y.to_bytes(32, 'big')


def sign(d, msg):
    """ES256: подпись r‖s, 64 байта."""
    e = int.from_bytes(hashlib.sha256(msg).digest(), 'big')
    while True:
        k = secrets.randbelow(N - 1) + 1
        r = _mul(k)[0] % N
        s = pow(k, -1, N) * (e + r * d) % N
        if r and s:
            return r.to_bytes(32, 'big') + s.to_bytes(32, 'big')


def verify(pub, msg, sig):
    """Проверка подписи — для проверки модуля (`workspace_check.py`)."""
    q = (int.from_bytes(pub[1:33], 'big'), int.from_bytes(pub[33:65], 'big'))
    r, s = int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')
    if not (0 < r < N and 0 < s < N):
        return False
    e = int.from_bytes(hashlib.sha256(msg).digest(), 'big')
    w = pow(s, -1, N)
    x = _add(_mul(e * w % N), _mul(r * w % N, q))
    return x is not None and x[0] % N == r


# --- ключ и отправка ---

class Keys:
    def __init__(self, conf):
        self.file = Path(conf) / 'workspace' / 'vapid.json'

    def private(self):
        try:
            return int(json.loads(self.file.read_text(encoding='utf-8'))['d'], 16)
        except (OSError, ValueError, KeyError):
            pass
        d = secrets.randbelow(N - 1) + 1
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_name(self.file.name + '.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump({'d': f'{d:064x}', 'created': int(time.time())}, f)
        os.replace(tmp, self.file)
        return d

    def public(self):
        """Открытый ключ для `applicationServerKey` (base64url, 65 байт)."""
        return b64u(public_bytes(self.private()))


def allowed(endpoint):
    u = urlparse(str(endpoint or ''))
    host = (u.hostname or '').lower()
    return u.scheme == 'https' and any(host == h or host.endswith('.' + h) for h in HOSTS)


def vapid_header(d, endpoint, contact, now=None):
    u = urlparse(endpoint)
    head = b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}, separators=(',', ':')).encode())
    body = b64u(json.dumps({'aud': f'{u.scheme}://{u.netloc}', 'exp': int(now or time.time()) + 12 * 3600, 'sub': contact},
                           separators=(',', ':')).encode())
    jwt = f'{head}.{body}'
    return f'vapid t={jwt}.{b64u(sign(d, jwt.encode()))}, k={b64u(public_bytes(d))}'


def send(keys, endpoint, contact, urgency='high'):
    """Пустой пуш. → 'ok' | 'gone' (подписку забыть) | текст ошибки."""
    if not allowed(endpoint):
        return 'не служба пушей'
    rq = urllib.request.Request(endpoint, data=b'', method='POST', headers={
        'TTL': str(TTL), 'Urgency': urgency, 'Content-Length': '0',
        'Authorization': vapid_header(keys.private(), endpoint, contact)})
    try:
        with urllib.request.urlopen(rq, timeout=20) as r:
            return 'ok' if r.status in (200, 201, 202) else f'ответ {r.status}'
    except urllib.error.HTTPError as e:
        return 'gone' if e.code in (404, 410) else f'ответ {e.code}: {e.read()[:200].decode(errors="replace")}'
    except (OSError, ValueError) as e:
        return f'нет связи: {e}'[:200]
