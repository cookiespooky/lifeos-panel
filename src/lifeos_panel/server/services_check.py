#!/usr/bin/env python3
"""Check of lifeos service on an invented vault and CONF: which services this machine gets, and that the supervisor
restarts what exits, records pids and leaves nothing behind. No network, no real panel."""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="lifeos-services-check-"))
V, CONF = T / "vault", T / "conf"
(V).mkdir(); (CONF / "panel-tls").mkdir(parents=True)
(V / "lifeos.yaml").write_text("owner: Check\n", encoding="utf-8", newline="\n")
os.environ.update(LIFEOS_VAULT=str(V), LIFEOS_CONF=str(CONF), CADDY=sys.executable)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import services as S  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(("ok   " if cond else "FAIL ") + what)
    fails += not cond


names = lambda: [r[0] for r in S.wanted()]
ok(names() == ["workspace"], "no panel files: only the shell")

(CONF / "panel-tls" / "Caddyfile").write_text("# invented\n", encoding="utf-8", newline="\n")
(CONF / "panel-tls" / "panel.env").write_text('TUNNEL="tunnel@203.0.113.9"\nTPORT="18796"\nLISTEN="127.0.0.1:8443"\nTKEY="' +
                                             (T / "nokey").as_posix() + '"\n', encoding="utf-8", newline="\n")
rows = {r[0]: r for r in S.wanted()}
ok(set(rows) == {"workspace", "panel-caddy", "panel-tunnel"}, "Caddyfile and TUNNEL: Caddy and the tunnel join")
ok(rows["panel-caddy"][1] and "--config" in rows["panel-caddy"][1], "Caddy runs the panel's Caddyfile")
ok(rows["panel-tunnel"][1] is None and "no tunnel key" in rows["panel-tunnel"][2], "no tunnel key: the tunnel is listed with the reason, not started")

(T / "nokey").write_text("invented\n", encoding="utf-8", newline="\n")
argv = S.wanted()[2][1]
ok(argv == [*S.CLI_RUN, "hub", "tunnel"],
   "the tunnel runs through lifeos hub tunnel, which picks the seat by this machine's role")
from core import run_cli  # noqa: E402
targv = run_cli("hub", "tunnel", "--dry-run")["command"]
ok("127.0.0.1:18796:127.0.0.1:8443" in targv and "ExitOnForwardFailure=yes" in targv,
   "the tunnel: -R from the server's port to the local TLS port, gives up when the port is taken")

bin_ = T / "bin"; bin_.mkdir()
for exe in ("python.exe", "pythonw.exe"):
    (bin_ / exe).write_text("", encoding="utf-8", newline="\n")
real = sys.executable
sys.executable = str(bin_ / "pythonw.exe")
want = str(bin_ / "python.exe") if os.name == "nt" else str(bin_ / "pythonw.exe")
ok(S.console_python() == want and S.child_environment()["LIFEOS_PYTHON"] == want,
   "started by pythonw: the Python services run on python.exe, so their children share its hidden console")
sys.executable = real

S.cfg["services"] = ["workspace"]
ok(names() == ["workspace"], "services: in lifeos.yaml narrows the list")
del S.cfg["services"]

# the supervisor: one service that exits at once must come back, one that keeps running must stay
S.BACKOFF, S.TICK = (0,), 0.1
S.wanted = lambda: [("flaky", [sys.executable, "-c", "import sys; sys.exit(3)"], "exits"),
                    ("steady", [sys.executable, "-c", "import time; time.sleep(60)"], "runs")]
th = threading.Thread(target=S.cmd_run, args=(None,), daemon=True)
th.start()
time.sleep(4)
pids = S.read_pids()
steady = pids.get("services", {}).get("steady", {}).get("pid")
log = (S.DIR / "supervisor.log").read_text(encoding="utf-8")
ok(log.count("flaky: exited with 3") >= 2, "a service that exits is restarted, again and again")
ok(S.alive(steady), "a service that runs is left alone")
S.STOP.set()
th.join(10)
ok(not th.is_alive() and not S.alive(steady), "stopping the supervisor stops its services")

S.STOP.clear()
print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
