"""Раздел «Соцсети» пульта: подключённые сети, их цифры и контент-план. Читает то, что уже собрали `lifeos social` и
`lifeos threads` (`STATE/social/<сеть>.json`, `STATE/threads*.json`), и заметки постов `lifeos post` (папка `posts`).
Сеть отсюда не зовётся никогда: ни выгрузки, ни публикации — их делают сами команды.

- **Сети** (`data()['nets']`): у каждой — настроена ли на чтение и на публикацию, аккаунт, когда забрано, сколько постов,
  медиана просмотров, последний пост и лучшие, неделя (постов и просмотров за 7 дней). Подписчики — только если они
  есть в выгрузке (`followers`): сборщики их пока не читают.
- **Контент-план** (`data()['posts']`): «одобренные» — заметки с `publish` (время ставит владелец), «предложенные» —
  черновики без него, «вышедшие» — из `published/`. У поста — время, сети, что уже вышло, замечания `post.read` и
  длина против предела каждой сети. Закрытое и исключённое (`vault.safe`) не показывается.
- **Запись** — только две, обе по руке человека и через `edit.save` (отпечаток версии, папки со своим писателем):
  `set_post` меняет в шапке поста `publish` и `networks` и больше ничего; пост, который уже куда-то вышел, — не
  трогается. `new_post` кладёт пустой черновик в папку постов (`edit.draft`: своё имя, чужую заметку не перезаписывает).
  `publish` ставит только человек (AGENTS.md: «ключ `publish` ставит только владелец, не модель»): страница присылает
  его с пульта, модель этот путь не зовёт.
"""
import datetime
import hashlib
import json
import re
import statistics
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import CONF, STATE, cfg  # noqa: E402
from workspace_app import edit, vault  # noqa: E402

Refuse = edit.Refuse
ROOT = vault.ROOT                                            # хранилище, путь без ссылок — как у post.POSTS
WHEN = '%Y-%m-%d %H:%M'
PREVIEW = 600                                                # знаков текста поста на карточку
TOP = 5
PUBLISHED_SHOWN = 30


def _post():
    from core import postview  # Read-only local parser; publishing is external.
    return postview


def _social():
    return types.SimpleNamespace(
        NETS=("vk", "telegram", "instagram"),
        TITLES={"threads": "Threads", "vk": "ВКонтакте", "telegram": "Telegram", "instagram": "Instagram"},
    )


def _load(p):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _views(p):
    return (p.get('stats') or {}).get('views')


def _brief(p, net):
    s = p.get('stats') or {}
    return {'date': str(p.get('timestamp') or '')[:16].replace('T', ' '), 'text': ' '.join(str(p.get('text') or '').split())[:280],
            'url': p.get('permalink') or '', 'stats': {k: s.get(k) for k in ('views', 'likes', 'replies', 'reposts', 'saved') if s.get(k) is not None}}


def _net(net, title, st, ready, can_post, account=''):
    """Карточка сети по её выгрузке. st — None: выгрузки ещё не было."""
    out = {'id': net, 'title': title, 'ready': ready, 'publish': can_post, 'account': account, 'fetched': '', 'count': 0,
           'median': None, 'followers': None, 'last': None, 'top': [], 'week': None}
    if not st:
        return out
    posts = [p for p in st.get('posts') or [] if isinstance(p, dict)]
    own = [p for p in posts if _views(p) is not None]
    out.update(account=str(st.get('account') or st.get('username') or account), fetched=str(st.get('fetched') or ''), count=len(posts),
               followers=st.get('followers'))
    if own:
        out['median'] = round(statistics.median(_views(p) for p in own))
        out['top'] = [_brief(p, net) for p in sorted(own, key=lambda p: -_views(p))[:TOP]]
    dated = sorted((p for p in posts if p.get('timestamp')), key=lambda p: str(p['timestamp']))
    if dated:
        out['last'] = _brief(dated[-1], net)
        since = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
        week = [p for p in dated if str(p['timestamp'])[:10] >= since]
        out['week'] = {'posts': len(week), 'views': sum(_views(p) or 0 for p in week)}
    return out


def nets():
    """Сети: Threads (и его второй аккаунт), ВКонтакте, Telegram, Instagram — настроенные или с выгрузкой."""
    social, out = _social(), []
    owner, channel = str(cfg.get('vk_owner') or '').strip(), str(cfg.get('telegram_channel') or '').strip().lstrip('@')
    tok = {n: (CONF / f).is_file() for n, f in (('vk', 'vk-token'), ('telegram', 'telegram-post-token'), ('instagram', 'instagram-token'))}
    ready = {'vk': bool(owner) and tok['vk'], 'telegram': bool(channel), 'instagram': tok['instagram']}
    can = {'vk': ready['vk'], 'telegram': bool(channel) and tok['telegram'], 'instagram': tok['instagram']}
    th = sorted(Path(STATE).glob('threads*.json'))
    for f in [x for x in th if not x.name.endswith('.prev.json')]:
        name = f.stem[len('threads-'):] if f.stem.startswith('threads-') else ''
        key = 'threads' + (f'@{name}' if name else '')
        token = (CONF / ('threads-token' + (f'-{name}' if name else ''))).is_file()
        out.append(_net(key, 'Threads' + (f' · {name}' if name else ''), _load(f), token, token))
    if not any(n['id'] == 'threads' for n in out) and (CONF / 'threads-token').is_file():
        out.insert(0, _net('threads', 'Threads', None, True, True))
    for net in social.NETS:
        st = _load(Path(STATE) / 'social' / f'{net}.json')
        if ready[net] or st:
            out.append(_net(net, social.TITLES[net], st, ready[net], can[net],
                            account={'vk': owner, 'telegram': channel}.get(net, '')))
    return out


def enabled():
    """Only explicit vault configuration exposes social data and controls."""
    return str(cfg.get('workspace_social', '')).lower() == 'yes'


def menu():
    """Для меню оболочки: есть ли раздел и какие сети в нём. Дёшево — только имена файлов, без разбора выгрузок."""
    if not enabled():
        return {'on': False, 'nets': []}
    try:
        listed = nets()
    except Exception:                                        # noqa: BLE001 — меню не падает из-за кривой выгрузки
        listed = []
    return {'on': True, 'nets': [{'id': n['id'], 'title': n['title']} for n in listed]}


def _stamp(p):
    return hashlib.sha1(p.read_bytes()).hexdigest()


def _card(n, j, done=False):
    post = _post()
    st = post._state(n, j)
    whole = '\n\n'.join(n['parts'])
    rel = n['file'].relative_to(ROOT).as_posix()
    return {'path': rel, 'name': n['file'].stem, 'rev': _stamp(n['file']),
            'when': n['when'].strftime(WHEN) if n['when'] else '', 'publish': str(n['front'].get('publish') or ''),
            'nets': [x for x in n['nets'] if x in post.NETS], 'account': n['account'] or '',
            'out': {k: (v if v != 'unknown' else 'unknown') for k, v in st.items() if v},
            'problems': n['problems'], 'text': whole[:PREVIEW], 'cut': len(whole) > PREVIEW, 'parts': len(n['parts']),
            'length': len(whole), 'longest': max((len(x) for x in n['parts']), default=0), 'image': bool(n['image']),
            'done': done, 'late': bool(n['when'] and not done and any(v is None for v in st.values())
                                       and (post.now() - n['when']).total_seconds() > post.LATE_H * 3600)}


def plan():
    post = _post()
    folder, j = post.POSTS, post.journal()
    out = {'folder': folder.relative_to(ROOT).as_posix() if folder.is_relative_to(ROOT) else str(folder), 'exists': folder.is_dir(),
           'send': post.SEND, 'nets': [[k, _social().TITLES[k], post.LIMITS[k]] for k in post.NETS],
           'approved': [], 'proposed': [], 'published': [], 'late_h': post.LATE_H}
    if not folder.is_dir():
        return out
    for n in post.notes():
        if not vault.safe(n['file'].relative_to(ROOT).as_posix()):
            continue
        (out['approved'] if n['front'].get('publish') else out['proposed']).append(_card(n, j))
    out['approved'].sort(key=lambda c: c['when'] or '9999')
    out['proposed'].sort(key=lambda c: c['name'])
    done = sorted(post.DONE.glob('*.md'), key=lambda f: f.stat().st_mtime, reverse=True) if post.DONE.is_dir() else []
    for f in done[:PUBLISHED_SHOWN]:
        if vault.safe(f.relative_to(ROOT).as_posix()):
            out['published'].append(_card(post.read(f), j, done=True))
    return out


def data():
    return {'nets': nets(), 'posts': plan(), 'at': datetime.datetime.now().strftime('%d.%m.%Y %H:%M')}


# --- запись: время и сети поста, новый черновик ------------------------------------------------------------------

FM = re.compile(r'^---\n(.*?)\n---\n?', re.S)
TOP_KEY = re.compile(r'^([^\s#\-][^:]*):(?:\s|$)')


def _in_posts(rel):
    post = _post()
    p = vault.safe(str(rel or '').strip().lstrip('/'))
    if not p or p.suffix != '.md' or p.parent.resolve() != post.POSTS:
        raise Refuse('это не заметка поста: правятся только заметки папки постов (не вышедшие)')
    return p


def _set_keys(text, keys):
    """Шапка с заменёнными ключами: строка ключа (и её список с отступом) — на новую на том же месте; новая — в конце;
    None — ключ уходит. Остальное — байт в байт."""
    m = FM.match(text)
    head, body = (m.group(1), text[m.end():]) if m else ('', '\n' + text)
    blocks, cur = [], None
    for line in head.split('\n') if head else []:
        k = TOP_KEY.match(line)
        if k:
            cur = [k.group(1).strip(), [line]]
            blocks.append(cur)
        elif cur is not None and (line.startswith((' ', '\t', '-')) or not line.strip()):
            cur[1].append(line)
        else:
            cur = None
            blocks.append([None, [line]])
    left = dict(keys)
    out = []
    for k, lines in blocks:
        if k in left:
            v = left.pop(k)
            if v is not None:
                out.append(f'{k}: {v}')
        else:
            out += lines
    out += [f'{k}: {v}' for k, v in left.items() if v is not None]
    return '---\n' + '\n'.join(out) + '\n---\n' + body


def set_post(rel, rev, change):
    """Время и сети поста с пульта. change: publish — «ГГГГ-ММ-ДД ЧЧ:ММ» или '' (назад в предложенные), networks — список."""
    post = _post()
    p = _in_posts(rel)
    if not isinstance(change, dict) or not change or set(change) - {'publish', 'networks'}:
        raise Refuse('с пульта у поста меняются только время (publish) и сети (networks)')
    n = post.read(p)
    out = [net for net, v in post._state(n, post.journal()).items() if v]
    if out:
        raise Refuse('пост уже вышел (' + ', '.join(_social().TITLES.get(x, x) for x in out) + ') — время и сети больше не меняются; остальное — в Obsidian')
    keys = {}
    if 'publish' in change:
        v = str(change['publish'] or '').strip().replace('T', ' ')
        if v:
            try:
                when = datetime.datetime.strptime(v, WHEN)
            except ValueError:
                raise Refuse(f'время «{v}» — не дата и время, нужно так: 2026-10-12 10:00')
            if (post.now() - when).total_seconds() > post.LATE_H * 3600:
                raise Refuse(f'это время прошло больше {post.LATE_H:g} ч назад — пост не выйдет; поставьте будущее')
        keys['publish'] = v or None
    if 'networks' in change:
        nets_ = change['networks']
        if not isinstance(nets_, list) or any(x not in post.NETS for x in nets_) or len(set(nets_)) != len(nets_):
            raise Refuse('сети — из: ' + ', '.join(post.NETS) + ', каждая один раз')
        if n['account'] and any(x != 'threads' for x in nets_):
            raise Refuse(f'у поста второй аккаунт Threads ({n["account"]}) — другие сети отдельной заметкой')
        keys['networks'] = '[' + ', '.join(x for x in post.NETS if x in nets_) + ']'
    text = p.read_text(encoding='utf-8')
    r = edit.save(p.relative_to(ROOT).as_posix(), _set_keys(text, keys), rev)
    return {**r, 'card': _card(post.read(p), post.journal())}


def new_post(now=None):
    """Пустой черновик в папке постов: без publish (не выйдет, пока человек не поставит время). Пишет edit.draft."""
    return edit.draft(_post().POSTS, 'Пост', '---\nnetworks: []\n---\n\n', now)
