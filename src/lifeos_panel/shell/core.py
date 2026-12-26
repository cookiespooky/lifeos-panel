"""The panel's access to the core: CLI operations and panel-owned helpers.

The panel discovers paths through `lifeos path --json` and parses its own configuration.
Core operations use the CLI; no core code directory is added to this process.
"""
from collections import UserDict
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

# Match CLI UTF-8 behaviour even when launchd or pythonw starts the panel directly.
os.environ.setdefault('PYTHONUTF8', '1')
for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, 'reconfigure') and (_stream.encoding or '').lower().replace('-', '') != 'utf8':
        _stream.reconfigure(encoding='utf-8', errors='backslashreplace')

_PATH_FIELDS = {'VAULT': 'vault', 'CONF': 'conf', 'STATE': 'state', 'CODE': 'code',
                'CONFIG': 'config', 'CLI': 'cli', 'SITE': 'site'}
_PATHS = frozenset((*_PATH_FIELDS, 'cfg', 'CLI_RUN', 'OWNER'))
_LOCAL_MODULES = frozenset(('private', 'tasklines', 'agentbin', 'cli', 'links', 'fakebin', 'postview'))
_ATTRIBUTES = {
    'ignored': ('private', 'ignored'),
    'is_private': ('private', 'private'),
}
_context = None
_settings = None
_context_lock = threading.RLock()


def _parse(text):
    out = {}
    for line in text.splitlines():
        line = re.sub(r'\s+#.*$', '', line).rstrip()
        if not line or line.lstrip().startswith('#'):
            continue
        m = re.match(r'^([A-Za-z_]\w*):\s*(.*)$', line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if val.startswith('[') and val.endswith(']'):
            out[key] = [x.strip().strip('"\'') for x in val[1:-1].split(',') if x.strip()]
        else:
            out[key] = val.strip('"\'')
    return out


def _bash():
    """Git Bash on Windows, which runs bin/lifeos (a bash script Windows cannot start by itself). Not the
    `bash.exe` of System32: that one is WSL, another machine with other paths."""
    git = shutil.which('git')
    for c in (os.environ.get('LIFEOS_BASH'), git and Path(git).resolve().parents[1] / 'bin' / 'bash.exe',
              Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Git' / 'bin' / 'bash.exe'):
        if c and Path(c).is_file():
            return str(c)
    return shutil.which('bash') or 'bash'


def _bootstrap_command():
    """Find the CLI before its authoritative command prefix is known."""
    supplied = os.environ.get('LIFEOS_CLI')
    if supplied and supplied.lstrip().startswith('['):
        command = json.loads(supplied)
        if not isinstance(command, list) or not command or not all(isinstance(s, str) and s for s in command):
            raise RuntimeError('LIFEOS_CLI must name an executable or a nonempty JSON command array')
        return command
    if supplied:
        executable = os.path.expanduser(supplied)
    else:
        executable = shutil.which('lifeos')
    if not executable:
        raise RuntimeError('Life OS CLI is missing: install lifeos or set LIFEOS_CLI')
    return [_bash(), Path(executable).as_posix()] if os.name == 'nt' else [executable]


def _load_context():
    """Resolve once through the CLI; keep the panel's mutable settings object stable."""
    global _context, _settings
    with _context_lock:
        if _context is not None:
            return _context
        try:
            command = [*_bootstrap_command(), 'path', '--json']
            result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=15,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode:
                raise RuntimeError(f'lifeos path failed: {result.stderr.strip()[:300]}')
            data = json.loads(result.stdout)
            if not isinstance(data, dict):
                raise ValueError('path response must be an object')
            for field in _PATH_FIELDS.values():
                value = data[field]
                if not (field == 'site' and value is None) and not (isinstance(value, str) and value):
                    raise ValueError(f'invalid {field} path')
            prefix = data['cli_run']
            if not isinstance(prefix, list) or not prefix or not all(isinstance(s, str) and s for s in prefix):
                raise ValueError('invalid executable prefix')
            data['owner']  # A missing field signals an incompatible CLI.
            settings = UserDict(_parse(Path(data['config']).read_text(encoding='utf-8')))
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            raise RuntimeError('cannot discover panel paths: lifeos path --json must support config, site, cli and cli_run') from error
        _settings, _context = settings, data
        return _context


def lst(key, default=()):
    """Read a list using the existing flat-config semantics."""
    _load_context()
    value = _settings.get(key, list(default))
    return value if isinstance(value, list) else [value] if value else []


def path(key, default=None):
    """Resolve a configured path against the CLI-reported vault."""
    context = _load_context()
    value = _settings.get(key, default)
    if value is None:
        sys.exit(f"error: {context['config']} has no key «{key}»\nhint: add «{key}: <path>» to it")
    value = value[0] if isinstance(value, list) else value
    target = Path(os.path.expanduser(value))
    return (target if target.is_absolute() else Path(context['vault']) / target).resolve()


def __getattr__(name):
    """Expose CLI-reported paths and panel-owned helpers."""
    if name in _PATHS:
        context = _load_context()
        if name in _PATH_FIELDS:
            value = context[_PATH_FIELDS[name]]
            return Path(value) if value is not None else None
        if name == 'cfg':
            return _settings
        return context['cli_run' if name == 'CLI_RUN' else 'owner']
    if name in _LOCAL_MODULES:
        return importlib.import_module(f'panel_support.{name}')
    if name in _ATTRIBUTES:
        module, attr = _ATTRIBUTES[name]
        local = importlib.import_module(f'panel_support.{module}')
        return getattr(local, attr)
    raise AttributeError(f'{__name__!r} has no attribute {name!r}')


class _MissingHub(RuntimeError):
    """The CLI dispatcher explicitly rejected the optional hub command."""


def run_cli(*arguments, payload=None, timeout=90, json_output=True):
    """Call the core with vault and CONF preserved; sensitive payloads travel only through stdin."""
    command = [*__getattr__('CLI_RUN'), *arguments] + (['--json'] if json_output else [])
    env = dict(os.environ, LIFEOS_VAULT=str(__getattr__('VAULT')), LIFEOS_CONF=str(__getattr__('CONF')))
    try:
        result = subprocess.run(command, env=env, input=json.dumps(payload, ensure_ascii=False) if payload is not None else None,
                                capture_output=True, text=True, encoding='utf-8', timeout=timeout,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            message = result.stderr.strip()
            if (arguments[0] == 'hub' and result.returncode == 2 and
                    re.fullmatch(r'lifeos: no tool «hub» in the core(?: or in .+)?', message.partition('\n')[0])):
                raise _MissingHub('This core has no hub command')
            try:
                message = json.loads(message)['error']
            except (ValueError, KeyError, TypeError):
                pass
            raise RuntimeError(f"lifeos {arguments[0]} failed: {message[:300]}")
        return json.loads(result.stdout) if json_output else result.stdout
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise RuntimeError('cannot read core CLI response') from error


def hub_status():
    """Read this machine's hub state through the CLI; never fetch or write."""
    try:
        status = run_cli('hub', 'status', '--offline', timeout=15)
    except _MissingHub as error:
        # A vault moved from a multi-machine setup must not silently become active.
        if __getattr__('cfg').get('hub_lock'):
            raise
        for marker in (__getattr__('CONF') / 'hub', __getattr__('VAULT') / '.lifeos' / 'hub.json'):
            try:
                marker.lstat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise RuntimeError('Cannot verify local hub settings') from exc
            raise error
        return dict(enabled=False, role='active', machine='', holder=None, since=None, orphan=None,
                    last_checkpoint=None, checkpoint_every=None)
    required = {'machine', 'holder', 'since', 'orphan', 'last_checkpoint', 'checkpoint_every'}
    if (not isinstance(status, dict) or not required.issubset(status)
            or status.get('role') not in ('active', 'standby') or type(status.get('enabled')) is not bool
            or type(status['checkpoint_every']) is not int or status['checkpoint_every'] <= 0
            or (status['last_checkpoint'] is not None and type(status['last_checkpoint']) not in (int, float))):
        raise RuntimeError('Invalid offline hub status')
    return status


def tg_tool_unavailable():
    """Check only local tool availability; do not contact Telegram or the intake bot."""
    try:
        return run_cli('bot', 'availability')['hint']
    except RuntimeError as error:
        return str(error)


def issue_yougile(login, password, company):
    """The core issues and stores the key; no secret is returned to the panel."""
    return run_cli('yougile', 'key', '--credentials-stdin', payload={
        'login': login, 'password': password, 'company': company})


def refresh_site_metrics():
    return run_cli('metrics', 'refresh-if-stale', timeout=300)['refreshed']


def panel_env():
    """Read the optional panel tunnel settings without importing the panel."""
    f = __getattr__("CONF") / "panel-tls" / "panel.env"
    out = {}
    if f.is_file():
        for ln in f.read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip().strip('"\'')
    return out


def view_environment():
    """Give custom views only the panel API, including legacy import names."""
    here = Path(__file__).resolve().parent
    compat = here / 'view_api'
    return dict(os.environ, LIFEOS_VAULT=str(__getattr__('VAULT')), LIFEOS_CONF=str(__getattr__('CONF')),
                LIFEOS_CLI=__getattr__('CLI').as_posix(), LIFEOS_CODE=str(compat), LIFEOS_PANEL_CODE=str(here),
                PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=os.pathsep.join((str(compat), str(here))))
