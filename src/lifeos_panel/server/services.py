#!/usr/bin/env python3
"""The long-running services of this machine, kept alive by one supervisor: the same list on a laptop, a desktop
or a server, wrapped by whatever starts things at logon there.

    lifeos service list            # what would run here and why
    lifeos service run             # supervise in the foreground: start each, restart what exits (5 s … 60 s apart)
    lifeos service status          # is the supervisor alive, each service's pid and last restart
    lifeos service install         # Windows: a Task Scheduler task at logon, started now, no console
    lifeos service remove          # stop the supervisor and its services, remove the task

Every command takes --json; install and remove take --dry-run. The services:
- workspace     the panel shell (`lifeos workspace run`), always;
- panel-caddy   TLS for the panel from outside (`CONF/panel-tls/Caddyfile`, built by panel-tls.sh), if it exists;
- panel-tunnel  the reverse SSH tunnel to the server (`TUNNEL`, `TPORT`, `LISTEN` in `CONF/panel-tls/panel.env`), if set.
`services: [workspace, panel-caddy, panel-tunnel]` in lifeos.yaml narrows the list. Logs: STATE/services/<name>.log,
the supervisor's own: STATE/services/supervisor.log.
"""

import argparse
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shell"))
from core import cli, panel_env  # noqa: E402


def parse_args(argv=None):
    for name in ("stdout", "stderr"):            # pythonw (the task) has no console
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8", newline="\n"))
    ap = argparse.ArgumentParser(prog="lifeos service", description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=["list", "run", "status", "install", "remove"])
    cli.add_common(ap, writes=True)
    return ap.parse_args(argv)


# Parse command-line help before importing values that need a configured vault.
_args = parse_args() if __name__ == "__main__" else None
from core import CLI, CLI_RUN, CONF, STATE, VAULT, cfg, lst  # noqa: E402

DIR = STATE / "services"
PIDS = DIR / "pids.json"
TASK = "LifeOS services"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BACKOFF = (5, 10, 20, 40, 60)
TICK = 1
STOP = threading.Event()     # set by a check to end run(); the task ends it by killing the process


def console_python():
    """The interpreter for the Python services. The task runs pythonw, which has no console; a console program it starts
    with CREATE_NO_WINDOW gets a hidden one. A pythonw service would have none, so every node, git, bash or claude it
    starts without CREATE_NO_WINDOW would open a window of its own. python.exe here gets the hidden console, and all
    its descendants share it."""
    py = Path(sys.executable)
    if os.name == "nt" and py.name.lower() == "pythonw.exe" and py.with_name("python.exe").is_file():
        return str(py.with_name("python.exe"))
    return sys.executable


def child_environment():
    """Keep the vault and key location, and choose a console Python for CLI children on Windows."""
    return dict(os.environ, LIFEOS_VAULT=str(VAULT), LIFEOS_CONF=str(CONF), LIFEOS_PYTHON=console_python())


def wanted():
    """[(name, argv, why)] for this machine; argv None means it cannot run here and why says what is missing."""
    rows = [("workspace", [*CLI_RUN, "workspace", "run"], "the panel shell")]
    caddyfile = CONF / "panel-tls" / "Caddyfile"
    caddy = os.environ.get("CADDY") or shutil.which("caddy")
    if caddyfile.is_file():
        rows.append(("panel-caddy", [caddy, "run", "--adapter", "caddyfile", "--config", str(caddyfile)] if caddy else None,
                     "TLS for the panel from outside" if caddy else "no caddy on PATH (or CADDY=<path>)"))
    pe = panel_env()
    if pe.get("TUNNEL"):
        ssh = shutil.which("ssh")
        key = Path(os.path.expanduser(pe.get("TKEY") or "~/.ssh/lifeos_panel_tunnel"))
        # `lifeos hub tunnel` holds ssh on the seat this machine's role gives (the main one, or its spare SEAT) and
        # dials again when the role changes; without lifeos hub set up it holds TPORT as before
        argv = [*CLI_RUN, "hub", "tunnel"]
        ok = ssh and key.is_file()
        rows.append(("panel-tunnel", argv if ok else None,
                     f"reverse tunnel to {pe['TUNNEL']}" if ok else ("no ssh on PATH" if not ssh else f"no tunnel key {key}")))
    if (CONF / "drop-token").is_file():                 # the phone may leave notes on the server while this machine is off
        ok = (CONF / "bot" / "owner.key").is_file()
        rows.append(("drop-pull", [*CLI_RUN, "drop", "pull", "--every", "120"] if ok else None,
                     "notes from the server's drop box into the inbox, every 2 min" if ok else "no owner key CONF/bot/owner.key"))
    only = set(lst("services")) if cfg.get("services") else None
    return [r for r in rows if only is None or r[0] in only]


def log(line, name="supervisor"):
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / f"{name}.log", "a", encoding="utf-8", newline="\n") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")


def alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill(pid):
    if not alive(pid):
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def read_pids():
    try:
        return json.loads(PIDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_pids(d):
    DIR.mkdir(parents=True, exist_ok=True)
    pending = PIDS.with_suffix(".tmp")
    pending.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    os.replace(pending, PIDS)


def stop_all():
    """The supervisor of a previous run and everything it started: a fresh run never meets its own leftovers."""
    old = read_pids()
    for name, info in old.get("services", {}).items():
        kill(info.get("pid"))
    if old.get("supervisor") != os.getpid():
        kill(old.get("supervisor"))
    return old


def cmd_run(a):
    stop_all()
    procs, state = {}, {"supervisor": os.getpid(), "services": {}}
    rows = [r for r in wanted() if r[1]]
    for name, _, why in wanted():
        if not [r for r in rows if r[0] == name]:
            log(f"{name}: not started — {why}")
    fails = {name: 0 for name, _, _ in rows}

    def start(name, argv):
        out = open(DIR / f"{name}.log", "a", encoding="utf-8", newline="\n")
        p = subprocess.Popen(argv, cwd=str(VAULT), stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             env=child_environment(), creationflags=NO_WINDOW)
        procs[name] = (p, time.time(), out)
        state["services"][name] = {"pid": p.pid, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "restarts": fails[name]}
        write_pids(state)
        log(f"{name}: started, pid {p.pid}")

    DIR.mkdir(parents=True, exist_ok=True)
    for name, argv, _ in rows:
        start(name, argv)
    due = {}
    try:
        while not STOP.is_set():
            time.sleep(TICK)
            for name, argv, _ in rows:
                if name in due:
                    if time.time() >= due[name]:
                        del due[name]
                        start(name, argv)
                    continue
                p, since, out = procs[name]
                if p.poll() is None:
                    if time.time() - since > 300:
                        fails[name] = 0                       # five quiet minutes: the next failure starts the backoff over
                    continue
                out.close()
                wait = BACKOFF[min(fails[name], len(BACKOFF) - 1)]
                fails[name] += 1
                log(f"{name}: exited with {p.returncode}, restart in {wait} s")
                due[name] = time.time() + wait
    except KeyboardInterrupt:
        pass
    finally:
        for p, _, out in procs.values():
            kill(p.pid)
        for p, _, out in procs.values():
            try:                                  # reap it: on POSIX an unreaped child is a zombie that still answers kill(pid, 0)
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            out.close()
        log("supervisor stopped")


def cmd_status(a):
    d = read_pids()
    sv = d.get("supervisor")
    rows = []
    for name, argv, why in wanted():
        info = d.get("services", {}).get(name, {})
        rows.append({"name": name, "can_run": bool(argv), "why": why, "pid": info.get("pid"),
                     "running": alive(info.get("pid")), "started": info.get("started"), "restarts": info.get("restarts")})
    return {"supervisor": sv, "supervisor_running": alive(sv), "services": rows, "logs": str(DIR)}


def status_text(d):
    head = f"supervisor: {'running, pid ' + str(d['supervisor']) if d['supervisor_running'] else 'not running'}"
    lines = [f"  {'✓' if r['running'] else '✗'} {r['name']:<13} " + (f"pid {r['pid']}, since {r['started']}" if r["running"]
             else (r["why"] if not r["can_run"] else "not running")) for r in d["services"]]
    return "\n".join([head] + lines + [f"logs: {d['logs']}"])


def task_command(remove):
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").exists() else py
    if remove:
        ps = f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction SilentlyContinue"
    else:
        ps = (f"$a = New-ScheduledTaskAction -Execute '{pyw}' -Argument '\"{Path(__file__).resolve()}\" run' -WorkingDirectory '{VAULT}'; "
              "$t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; "
              "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
              "-MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Days 0) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1); "
              f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s "
              "-Description 'Life OS: the panel and its tunnel (lifeos service run)' -Force | Out-Null; "
              f"Start-ScheduledTask -TaskName '{TASK}'")
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]


def cmd_install(a, remove=False):
    if platform.system() != "Windows":
        cli.fail("only Windows is set up by this command so far",
                 hint=f"run `{CLI} service run` from the vault under launchd or systemd", code=cli.USAGE, args=a)
    cmd = task_command(remove)
    if cli.dry(a):
        return {"dry_run": True, "command": cmd}
    # A running task ignores a new start (MultipleInstances IgnoreNew): stop it and its services first, so that
    # install after a code change restarts them, and remove leaves nothing running.
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                    f"Stop-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue"],
                   capture_output=True, creationflags=NO_WINDOW)
    stop_all()
    write_pids({})
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    if r.returncode != 0:
        cli.fail("the scheduler refused: " + (r.stderr or r.stdout).strip()[-300:], args=a)
    return {"task": TASK, "removed": remove, "services": [n for n, argv, _ in wanted() if argv]}


def main(argv=None):
    a = _args if _args is not None and argv is None else parse_args(argv)
    if a.what == "list":
        rows = [{"name": n, "can_run": bool(v), "why": w, "argv": v} for n, v, w in wanted()]
        return cli.emit(a, {"services": rows}, lambda d: "\n".join(
            f"  {'✓' if r['can_run'] else '✗'} {r['name']:<13} {r['why']}" for r in d["services"]))
    if a.what == "run":
        if cli.dry(a):
            return cli.emit(a, {"dry_run": True, "would_run": [n for n, v, _ in wanted() if v]}, lambda d: "would run: " + ", ".join(d["would_run"]))
        return cmd_run(a)
    if a.what == "status":
        return cli.emit(a, cmd_status(a), status_text)
    d = cmd_install(a, remove=a.what == "remove")
    return cli.emit(a, d, lambda d: "dry run: " + d["command"][-1][:200] if d.get("dry_run") else
                    (f"task «{TASK}» removed, services stopped" if d["removed"] else f"task «{TASK}» at logon, started: {', '.join(d['services'])}"))


if __name__ == "__main__":
    sys.exit(main())
