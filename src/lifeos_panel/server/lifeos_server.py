#!/usr/bin/env python3
"""Сервер чата LifeOS: заметка Obsidian -> claude -p на Маке -> ответ кусками.

Плагин lifeos-chat шлёт всю заметку, сервер запускает Claude Code без интерфейса (по подписке, не API)
и отдаёт ответ по мере генерации через опрос: POST /ask -> {job}, GET /job/<id>?from=N -> новый кусок.
Опрос, а не поток: requestUrl в Obsidian на телефоне не умеет читать ответ по частям, зато обходит CORS.

Только stdlib. Слушает домашнюю сеть, поэтому всё, кроме /health, требует токен из ~/.config/lifeos/token.

    lifeos server [--port 8790]
"""

import argparse
import hmac
import ssl
import pairing
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "shell"))
from runtime_cli import parser as runtime_parser, prepare

if __name__ == '__main__':
    prepare('server')

from core import CLI, CLI_RUN, CONF, OWNER, SITE, STATE, VAULT, cfg, lst, path as cfg_path, agentbin, links  # noqa: E402
import syncsrv                                           # синк телефона: Мак — хаб
ROOT = str(VAULT)
TOKEN_FILE = str(CONF / "token")
PROMPT_FILE = os.path.join(HERE, "prompt.md")
CHAT_SETTINGS = str(STATE / "chat-settings.json")      # пишет observe.py build
LOCAL_PROMPT = cfg_path("chat_prompt", "observatory/chat_local.md")   # своё у хранилища: дописывается к общему промпту
# Модель и её команды запускаются из этого процесса: им нужны то же хранилище и тот же Python.
os.environ["LIFEOS_VAULT"] = ROOT
os.environ["LIFEOS_PYTHON"] = sys.executable

SYSTEM_NOTE = str(cfg_path("system", "system") / "Система.md")  # выжимка для пульта в Obsidian
TICK = 15 * 60         # как часто сервер сам освежает выжимку и метрики сайта
TIMEOUT = 300          # секунд на один ответ
JOB_TTL = 600          # сколько держать законченное задание
MAX_NOTE = 200_000     # символов; длиннее — пора начинать новую заметку

# Команды observe.py для модели — только чтение (build запускает сам сервер).
OBSERVE = f"{CLI} observe"        # полный путь: у модели в PATH команды lifeos может не быть
READ_COMMANDS = ["context", "find", "near", "note", "tasks", "contra"]
# Запись — только туда, куда кладёт и «Разложить из ответа» (PLACE_TARGET в плагине), и только когда владелец прямо
# просит (решение 2026-09-26, правило — в prompt.md). Правило Edit(...) покрывает и Write. Всё, что не разрешено,
# в `claude -p` отклоняется без вопроса: заметки, журнал, чаты, задачи, архив, вектор, код — закрыты.
WRITE_DIRS = ["knowledge/hypotheses/**", "knowledge/ideas/**", "knowledge/context/**", "knowledge/reasoning/**", "knowledge/positioning/**",
              "knowledge/backlog.md", "projects/**"]
WRITE_DENY = ["knowledge/hypotheses/_*",                 # шаблон гипотезы
              "knowledge/ideas/_*"] + lst("chat_deny")    # шаблон идеи; своё закрытое — chat_deny в lifeos.yaml
_abs = lambda p: "//" + str(ROOT).lstrip("/") + "/" + p
# Чтение — только хранилище (рабочая папка `claude -p`) и сайт (`--add-dir`): в них Read, Grep и Glob разрешены и без
# правила. Голое "Read" открывало любой файл Мака тому, у кого есть токен (15.11): ключи ~/.ssh, ~/.config/lifeos.
ALLOWED_TOOLS = [f"Read({_abs('**')})"] + [f"Bash({OBSERVE} {c}:*)" for c in READ_COMMANDS] \
    + [f"Bash({OBSERVE} {c})" for c in READ_COMMANDS] \
    + [f"{t}({_abs(p)})" for p in WRITE_DIRS for t in ("Edit", "Write")]
# Секреты закрыты и поверх разрешений (запрет сильнее): даже если ссылка из хранилища ведёт туда.
SECRET_READS = ["~/.ssh/**", "~/.config/**", "~/.claude/**", "~/.aws/**", "~/.gnupg/**", "~/Library/**",
                "**/.env", "**/.env.*", "**/*.key", "**/*.pem",
                "**/.obsidian/plugins/*/data.json"]      # у плагина — токен этого сервера и ключ DeepSeek
DISALLOWED_TOOLS = [f"{t}({_abs(p)})" for p in WRITE_DENY for t in ("Edit", "Write")] \
    + [f"Read({p})" for p in SECRET_READS]

def system_prompt():
    """Общий промпт с подставленными путём к командам и именем владельца, плюс своё у хранилища."""
    text = open(PROMPT_FILE, encoding="utf-8").read().replace("{{lifeos}}", CLI.as_posix())
    text = text.replace("{{owner}}", f"Владельца зовут {OWNER}." if OWNER else "")
    try:
        with open(LOCAL_PROMPT, encoding="utf-8") as fh:
            text += "\n\n" + fh.read().strip() + "\n"
    except OSError:
        pass
    return text


jobs = {}
jobs_lock = threading.Lock()


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *parts, flush=True)


def claude_bin():
    """Claude Code as a command prefix, or None: $CLAUDE_BIN, PATH, the usual folders, VS Code (agentbin)."""
    return agentbin.claude()


def vault_changed_since_build():
    """Есть ли в заметках, журнале или задачах файл новее индекса: тогда выжимка отстаёт и нужен build."""
    index = str(STATE / "index.json")
    try:
        built = os.path.getmtime(index)
    except OSError:
        return True
    sources = lst("notes", ["inbox"]) + lst("journal", ["journal"]) + [cfg.get("tasks", "tasks")]
    for dirpath, dirnames, filenames in (w for d in sources for w in os.walk(os.path.join(ROOT, d))):
        # чаты и выжимку пишет сама LifeOS — иначе каждая запись выжимки запускала бы новую пересборку
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "Чат"]
        for f in filenames:
            path = os.path.join(dirpath, f)
            if path == SYSTEM_NOTE:
                continue
            if f.endswith((".md", ".canvas")) and os.path.getmtime(path) > built:
                return True
    return False


build_lock = threading.Lock()


def refresh_site_metrics():
    """Refresh stale site metrics in a background thread without delaying the chat."""
    def run():
        try:
            from core import refresh_site_metrics as refresh
            if refresh():
                log("site metrics refreshed")
        except BaseException as e:   # A missing token may raise SystemExit; keep the chat alive.
            log("site metrics refresh failed:", str(e)[:200])
    threading.Thread(target=run, daemon=True).start()


def observe_context():
    refresh_site_metrics()
    # Дополнять новым, а не перечитывать всё: build считает только изменившееся, и запускается, лишь когда
    # в archive/diary/ появилось что-то новее индекса. Два вопроса разом не пересобирают дважды.
    with build_lock:
        if vault_changed_since_build():
            r = subprocess.run([*CLI_RUN, "observe", "build"],
                               cwd=ROOT, capture_output=True, text=True, timeout=120, encoding='utf-8')
            log("build перед ответом:", (r.stdout.strip().splitlines() or ["—"])[0])
    try:
        r = subprocess.run([*CLI_RUN, "observe", "context"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60, encoding='utf-8')
        return r.stdout.strip() or f"(observe.py context ничего не вернул: {r.stderr.strip()[:300]})"
    except Exception as e:  # чат важнее выжимки: без неё тоже отвечаем
        return f"(observe.py context не отработал: {e})"


def split_frontmatter(note):
    """-> (dict простых ключей, тело). Разбор вручную, как в остальных скриптах: без PyYAML."""
    fm = {}
    if note.startswith("---\n"):
        end = note.find("\n---", 4)
        if end != -1:
            for line in note[4:end].splitlines():
                m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
                if m:
                    fm[m.group(1)] = m.group(2).strip().strip('"\'')
            return fm, note[end + 4:].lstrip("\n")
    return fm, note


AI_CALLOUT = re.compile(r"^\s*>\s*\[!(ai|claude)\][+-]?", re.I)
# Сессии Claude Code лежат по проекту, а проект — это cwd сервера (корень хранилища).
SESSIONS = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", ROOT))


def after_last_answer(body):
    """Текст под последним ответом модели — новое сообщение в чате. Ответов нет — всё тело."""
    lines = body.split("\n")
    last = max((i for i, l in enumerate(lines) if AI_CALLOUT.match(l)), default=None)
    if last is None:
        return body.strip()
    i = last + 1
    while i < len(lines) and lines[i].lstrip().startswith(">"):
        i += 1
    return "\n".join(lines[i:]).strip()


def session_exists(sid):
    return bool(re.fullmatch(r"[0-9a-f-]{36}", sid)) and os.path.exists(os.path.join(SESSIONS, sid + ".jsonl"))


TITLE_PROMPT = ("Придумай название для заметки-чата по его первому сообщению: 2–5 слов, по-русски, о чём разговор. "
                "Без кавычек, точки и эмодзи. Ответь только названием.\n\nПервое сообщение:\n\n")


def chat_title(first):
    """Название нового чата — маленькой моделью, без инструментов и сессии. Не вышло — None: имя останется датой."""
    try:
        r = subprocess.run([*claude_bin(), "-p", "--model", "haiku", "--tools", "", "--strict-mcp-config",
                            "--no-session-persistence"], input=TITLE_PROMPT + first[:4000], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        title = re.sub(r'[\\/:*?"<>|#^\[\]`]', "", (r.stdout.strip().splitlines() or [""])[0]).strip(" .«»")
        return title[:60] or None
    except Exception as e:
        log("название чата не вышло:", str(e)[:200])
        return None


def write_system_note(context):
    """Пульт в Obsidian видит систему через эту заметку: выжимку считает Python, а не Dataview. Пишет только Мак."""
    text = context   # пути в выжимке — от корня хранилища, ссылки работают как есть
    note = ("> Собирается на Маке из `observe.py context` каждые 15 минут, если есть новое. "
            "Не править — перезапишется.\n\n" + text.replace("# Система", "## Система", 1) + "\n")
    try:
        with open(SYSTEM_NOTE, encoding="utf-8") as f:
            if f.read() == note:
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(SYSTEM_NOTE), exist_ok=True)
    tmp = SYSTEM_NOTE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline='\n') as f:
        f.write(note)
    os.replace(tmp, SYSTEM_NOTE)


def ticker():
    while True:
        try:
            write_system_note(observe_context())
        except Exception as e:
            log("system note not built:", str(e)[:200])
        try:
            from core import run_cli
            run_cli('vault-map', json_output=False, timeout=120)
        except Exception as e:
            log("vault map not built:", str(e)[:200])
        time.sleep(TICK)


class Job:
    def __init__(self, note, path, selection=""):
        self.id = uuid.uuid4().hex[:12]
        self.note = note
        self.path = path
        self.selection = selection  # если что-то выделено — вопрос это, ответ встанет под ним
        self.text = ""
        self.done = False
        self.error = None
        self.finished_at = None
        self.proc = None
        # Чат (`type: chat`; старое `chat: true` тоже) — сессия Claude Code: продолжается по `session:` из frontmatter, досылается только
        # новое. Её id пишет в заметку плагин, не сервер: у файла один писатель.
        fm, _ = split_frontmatter(note)
        self.chat = fm.get("type", "").lower() == "chat" or fm.get("chat", "").lower() == "true"
        self.resume = self.chat and session_exists(fm.get("session", ""))
        self.session = fm["session"] if self.resume else (str(uuid.uuid4()) if self.chat else None)
        self.title = None           # новый чат: название для заметки, плагин переименует
        self.title_thread = None

    def run(self):
        started = time.time()
        try:
            fm, body = split_frontmatter(self.note)
            system = (system_prompt()
                      + f"\n\nСегодня {date.today().isoformat()}. Заметка: {self.path or '(без пути)'}."
                      + "\n\n<context>\n" + observe_context() + "\n</context>\n")
            if self.resume:
                memory = ["--resume", self.session]
            elif self.chat:
                memory = ["--session-id", self.session]
            else:
                memory = ["--no-session-persistence"]      # вопрос по выделенному: память — сама заметка
            cmd = [*claude_bin(), "-p",
                   "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                   # источники по умолчанию: CLAUDE.md хранилища и корня и общая память. Сайт в цепочку не
                   # входит (соседний репозиторий, --add-dir CLAUDE.md не грузит), так что это ~3k токенов.
                   "--strict-mcp-config",              # без MCP-коннекторов
                   *memory,
                   "--tools", "Read,Grep,Glob,Bash,Edit,Write",
                   "--allowedTools", *ALLOWED_TOOLS,
                   "--disallowedTools", *DISALLOWED_TOOLS,
                   # запреты чата пишет observe.py build (chat-settings.json): заметки с тегом «приватное»
                   "--settings", CHAT_SETTINGS,
                   *(["--add-dir", str(SITE)] if SITE else []),   # сайт — свой репозиторий вне хранилища: читать можно
                   "--append-system-prompt", system]
            if fm.get("model"):
                cmd += ["--model", fm["model"]]
            if fm.get("effort"):
                cmd += ["--effort", fm["effort"]]
            if self.resume:
                question = after_last_answer(body)
                if not question:
                    raise ValueError("нового сообщения нет — напишите его под последним ответом")
                prompt = ("Новое сообщение владельца в этом чате (написано под твоим последним ответом; если он правил "
                          "что-то выше, этого здесь нет):\n\n" + question)
            elif self.chat:
                question = body
                # параллельно с ответом: Haiku успевает раньше, ответ этим не задерживается
                self.title_thread = threading.Thread(target=lambda: setattr(self, "title", chat_title(body)), daemon=True)
                self.title_thread.start()
                prompt = ("Это заметка-чат, начало разговора: весь текст ниже — сообщение тебе. Дальше владелец будет "
                          "писать под твоими ответами, а ты — помнить разговор.\n\nЗаметка:\n\n" + body)
            elif self.selection:
                question = self.selection
                prompt = ("владелец выделил фрагмент заметки — вопрос в нём. Ответь на выделенное; заметка целиком ниже "
                          "нужна для контекста. Ответ встанет сразу под фрагментом.\n\nВыделенное:\n\n"
                          + self.selection + "\n\nЗаметка целиком:\n\n" + body)
            else:
                raise ValueError("вне чата спрашивают только о выделенном")
            linked, mentioned = links.context(ROOT, self.path, question, body, lst("journal", ["journal"]))
            if linked:
                prompt += ("\n\nЗаметки, на которые ссылается вопрос (подложены автоматически, без ответов модели; "
                           "дневная заметка раскрыта на заметки своего дня):\n\n" + linked)
            if mentioned:
                prompt += "\n\nЕщё упомянуты в заметке — открой сам, если нужно: " + ", ".join(mentioned[:40])
            log(f"job {self.id}: подложено {len(linked)} симв. по ссылкам, упомянуто {len(mentioned)}")
            # Под launchd PATH минимальный, и `python3` в Bash у Claude — системный, без numpy для observe.py.
            env = dict(os.environ, PATH=os.pathsep.join(
                [os.path.dirname(sys.executable), "/usr/local/bin", os.environ.get("PATH", "/usr/bin:/bin")]))
            self.proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env)
            threading.Timer(TIMEOUT, self._kill).start()
            self.proc.stdin.write(prompt)
            self.proc.stdin.close()
            in_text_block = False
            for line in self.proc.stdout:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("type") == "stream_event":
                    e = ev.get("event", {})
                    if e.get("type") == "content_block_start":
                        in_text_block = e.get("content_block", {}).get("type") == "text"
                        if in_text_block and self.text and not self.text.endswith("\n\n"):
                            self.text += "\n\n"   # текст до и после вызова инструмента — разные абзацы
                    elif e.get("type") == "content_block_delta" and e.get("delta", {}).get("type") == "text_delta":
                        self.text += e["delta"]["text"]
                elif ev.get("type") == "result":
                    if ev.get("is_error"):
                        self.error = str(ev.get("result") or ev.get("subtype") or "ошибка claude")[:500]
                    log(f"job {self.id}: {ev.get('duration_ms')} мс, "
                        f"{ev.get('num_turns')} ход., ${ev.get('total_cost_usd', 0):.3f} экв.")
            self.proc.wait()
            if self.proc.returncode and not self.error:
                err = self.proc.stderr.read().strip()
                self.error = (err or f"claude завершился с кодом {self.proc.returncode}")[:500]
            if not self.text.strip() and not self.error:
                self.error = "пустой ответ"
        except Exception as e:
            self.error = str(e)[:500]
        finally:
            if time.time() - started >= TIMEOUT and not self.error:
                self.error = f"не уложился в {TIMEOUT} с"
            if self.title_thread:
                self.title_thread.join(timeout=30)
            self.done = True
            self.finished_at = time.time()
            log(f"job {self.id} done, {len(self.text)} симв., error={self.error!r}")

    def _kill(self):
        if self.proc and self.proc.poll() is None:
            self.error = f"не уложился в {TIMEOUT} с"
            self.proc.kill()


def gc_jobs():
    now = time.time()
    with jobs_lock:
        for jid in [j for j, job in jobs.items() if job.finished_at and now - job.finished_at > JOB_TTL]:
            del jobs[jid]


class Handler(BaseHTTPRequestHandler):
    server_version = "lifeos/1"

    def log_message(self, fmt, *args):
        pass  # задания пишут свой лог; тексты заметок в лог не попадают

    def send_json(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        got = self.headers.get("Authorization", "")
        if self.server.token and hmac.compare_digest(got.encode(), f"Bearer {self.server.token}".encode()):
            return True
        route = urlparse(self.path).path
        if not isinstance(self.connection, ssl.SSLSocket) or not got.startswith("Bearer device-"):
            return False
        return (route == "/check" or route.startswith("/sync/")) and pairing.Devices(CONF, VAULT).accepts(got[7:])

    def do_OPTIONS(self):
        self.send_json(204, {})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/health":
            return self.send_json(200, {"ok": True})
        if not self.authorized():
            return self.send_json(401, {"error": "нет токена"})
        if url.path == "/check":
            return self.send_json(200, {"ok": True, "claude": " ".join(claude_bin() or []) or None})
        if url.path == "/sync/list":
            return self.send_json(200, syncsrv.listing())
        if url.path == "/sync/file":
            try:
                return self.send_json(200, syncsrv.read(parse_qs(url.query).get("path", [""])[0]))
            except syncsrv.Forbidden:
                return self.send_json(403, {"error": "этот путь не синкается"})
            except FileNotFoundError:
                return self.send_json(404, {"error": "файла нет"})
        m = re.match(r"^/job/([0-9a-f]+)$", url.path)
        if m:
            job = jobs.get(m.group(1))
            if not job:
                return self.send_json(404, {"error": "задание не найдено"})
            start = int(parse_qs(url.query).get("from", ["0"])[0])
            text = job.text  # снимок: поток дописывает параллельно
            return self.send_json(200, {"text": text[start:], "length": len(text),
                                        "done": job.done, "error": job.error, "title": job.title})
        self.send_json(404, {"error": "нет такого адреса"})

    def do_POST(self):
        route = urlparse(self.path).path
        if route == "/pair" and isinstance(self.connection, ssl.SSLSocket):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 512 or self.path != "/pair":
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                result = pairing.Devices(CONF, VAULT).claim(data.get("invite")) if isinstance(data, dict) else None
            except ValueError:
                result = None
            return self.send_json(200, result) if result else self.send_json(403, {"error": "Invitation unavailable"})
        if route not in ("/ask", "/sync/put", "/sync/delete"):
            return self.send_json(404, {"error": "нет такого адреса"})
        if not self.authorized():
            return self.send_json(401, {"error": "нет токена"})
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            return self.send_json(400, {"error": "не JSON"})
        if route != "/ask":
            path = data.get("path") or ""
            try:
                if route == "/sync/put":
                    out = syncsrv.put(path, data.get("base"), data.get("data") or "")
                else:
                    out = syncsrv.delete(path, data.get("base"))
                log(f"синк: {route[6:]} {path}")
                return self.send_json(200, out)
            except syncsrv.Conflict as e:
                return self.send_json(409, {"error": "на Маке другая версия", "current": e.current})
            except syncsrv.Forbidden:
                return self.send_json(403, {"error": "этот путь не синкается"})
        note = data.get("note") or ""
        if not note.strip():
            return self.send_json(400, {"error": "пустая заметка"})
        if len(note) > MAX_NOTE:
            return self.send_json(413, {"error": "заметка слишком длинная — начните новый чат"})
        gc_jobs()
        job = Job(note, data.get("path") or "", (data.get("selection") or "")[:20000])
        with jobs_lock:
            jobs[job.id] = job
        threading.Thread(target=job.run, daemon=True).start()
        mode = ("чат, продолжение" if job.resume else "чат, новая сессия") if job.chat else "выделенное"
        log(f"job {job.id} started: {job.path or '-'}, {len(note)} симв., {mode}")
        self.send_json(200, {"job": job.id, "session": job.session})


def main():
    args = runtime_parser('server').parse_args()
    try:
        token = open(TOKEN_FILE, encoding='utf-8').read().strip()
    except FileNotFoundError:
        if args.tls_cert and args.tls_key:
            token = None  # Pair-only sync server. No legacy master token.
        else:
            sys.exit(f"error: no token in {TOKEN_FILE}\nhint: run lifeos-panel server install /path/to/vault")
    if token == "":
        sys.exit("error: empty server token")
    if bool(args.tls_cert) != bool(args.tls_key):
        sys.exit("error: supply both --tls-cert and --tls-key")
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    if args.tls_cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.tls_cert, args.tls_key)
        srv.socket = context.wrap_socket(srv.socket, server_side=True)
    srv.token = token
    threading.Thread(target=ticker, daemon=True).start()
    log(f"lifeos слушает {args.host}:{args.port}, claude: {' '.join(claude_bin() or ['not found'])}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
