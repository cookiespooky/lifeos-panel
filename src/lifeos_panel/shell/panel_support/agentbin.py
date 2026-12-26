"""Where the local agent CLIs are — Claude Code and Codex — on macOS, Linux and Windows; one place for the panel and
the chat-graph code.

    import agentbin
    cmd = agentbin.claude()      # → ['…/claude'] or None; start it as [*cmd, '-p', …]
    cmd = agentbin.codex()

Order: the variables (`LIFEOS_WORKSPACE_CLAUDE`, then `CLAUDE_BIN`; `LIFEOS_WORKSPACE_CODEX`) → PATH → the usual
install folders → the newest binary inside the VS Code extension. The result is a command prefix, not a path:

- a Python script (a stand-in in the checks) is started by this Python: `[python, script]`;
- on Windows the extensions ship `claude.exe` / `codex.exe`, not `claude` / `codex`;
- on Windows a `.cmd` / `.bat` (what `npm i -g` puts on PATH) goes through cmd.exe, which cuts an argument at a
  line break and mangles quotes and `%` — the panel passes multi-line prompts as arguments, so a real `.exe`
  anywhere on the list wins over a `.cmd` found earlier.
"""
import os
import re
import shutil
import sys
from pathlib import Path

WINDOWS = os.name == 'nt'


def _version(p):
    return [int(x) for x in re.findall(r'\d+', str(p))]


def _command(path):
    path = str(path)
    return [sys.executable, path] if path.endswith('.py') else [path]


def _first(candidates):
    """The first existing candidate; on Windows the first .exe, if a .cmd/.bat came before it."""
    found = [str(c) for c in candidates if c and Path(c).is_file()]
    if WINDOWS:
        exe = next((c for c in found if c.lower().endswith('.exe')), None)
        if found and found[0].lower().endswith(('.cmd', '.bat')) and exe:
            return exe
    return found[0] if found else None


def _find(variables, name, folders, extension_glob):
    for v in variables:
        if os.environ.get(v):
            return _command(os.environ[v])
    exe = name + ('.exe' if WINDOWS else '')
    home = Path.home()
    extension = sorted(home.glob(extension_glob.format(name=exe)), key=_version)
    found = _first([shutil.which(name)] + [home / f / exe for f in folders] + extension[::-1])
    return _command(found) if found else None


def claude():
    """Claude Code as a command prefix, or None."""
    return _find(('LIFEOS_WORKSPACE_CLAUDE', 'CLAUDE_BIN'), 'claude', ('.local/bin', '.claude/local'),
                 '.vscode/extensions/anthropic.claude-code-*/resources/native-binary/{name}')


def codex():
    """The Codex CLI as a command prefix, or None."""
    return _find(('LIFEOS_WORKSPACE_CODEX',), 'codex', (), '.vscode/extensions/openai.chatgpt-*/bin/*/{name}')
