// Данные пульта для вкладок оболочки: строки задач, дни, деньги, снимок сервера, баланс DeepSeek — то, что в Obsidian
// делает само приложение. Перенесено 04.11 из расширения VS Code (оно в архиве, тег pre-panel-archive): карточки рисует
// код плагина Obsidian (main.js), а здесь — только найти и прочитать. В хранилище пишется одно — то же, что кнопка
// «обновить» в Obsidian: снимок сервера и заметки в server/. Задачи и остальные заметки только читаются.
const fs = require("fs");
const os = require("os");
const path = require("path");
const vm = require("vm");

const DASH_SKIP = /^(archive|server|system|chat|references|observatory|lifeos|templates)\//;   // как в main.js
const TASK_LINE = /^\s*[-*] \[.\]\s+\S/;
const DATED = /^\d{4}-\d{2}-\d{2}/;
const PLUGIN = path.join(fs.realpathSync(__dirname), "..", "..", "..", "obsidian_plugin");

// Хранилище — ближайшая папка над заметкой, где лежит lifeos.yaml.
function vaultOf(file) {
  for (let d = path.dirname(file); ; d = path.dirname(d)) {
    if (fs.existsSync(path.join(d, "lifeos.yaml"))) return d;
    if (d === path.dirname(d)) return null;
  }
}

const readText = (p) => { try { return fs.readFileSync(p, "utf8"); } catch (e) { return null; } };
const readJson = (p) => { try { return JSON.parse(fs.readFileSync(p, "utf8")); } catch (e) { return null; } };
const yamlValue = (text, key) => {
  const m = (text || "").match(new RegExp("^" + key + ":[ \\t]*(.*?)[ \\t]*(?:#.*)?$", "m"));
  return m ? m[1].replace(/^["']|["']$/g, "") : "";
};

const taskCache = new Map();   // путь -> [отметка файла, строки задач]: бэклог перечитывается, только когда изменился

// Код плагина вне страницы — ради serverNotes: заметки сервера должны выходить теми же, что пишет Obsidian.
let pluginCode = null;
function plugin() {
  if (pluginCode) return pluginCode;
  const ctx = vm.createContext({ console, setTimeout, clearTimeout, document: {} });
  ctx.window = ctx;
  vm.runInContext(fs.readFileSync(path.join(__dirname, "shim.js"), "utf8"), ctx);
  vm.runInContext(fs.readFileSync(path.join(PLUGIN, "main.js"), "utf8") + "\n;this.api = { setConfig, serverNotes, serverAlerts };", ctx);
  return (pluginCode = ctx.api);
}

const pluginSettings = (vault) => readJson(path.join(vault, ".obsidian", "plugins", "lifeos-chat", "data.json")) || {};
const writeIfChanged = (full, text) => {
  if (readText(full) === text) return;
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, text);
};

// Сервер без сервиса статистики — по SSH: server_ssh (user@host), server_key (ключ, необязательно) и server_units
// (службы systemd) в lifeos.yaml. Снимок той же формы, что у сервиса: машина и службы; только чтение (systemctl show).
const SSH_SNAPSHOT = `
import json, os, socket, subprocess, sys, time
mem = {}
for line in open("/proc/meminfo"):
    k, v = line.split(":", 1)
    mem[k] = int(v.split()[0]) * 1024
st = os.statvfs("/")
host = {"name": socket.gethostname(), "cpus": os.cpu_count(), "load": [round(x, 2) for x in os.getloadavg()],
        "uptime_s": int(float(open("/proc/uptime").read().split()[0])),
        "mem_total": mem["MemTotal"], "mem_avail": mem["MemAvailable"],
        "disk_total": st.f_blocks * st.f_frsize, "disk_free": st.f_bavail * st.f_frsize}
units = {}
for u in sys.argv[1:]:
    out = subprocess.run(["systemctl", "show", u, "-p", "ActiveState,SubState,NRestarts"], capture_output=True, text=True).stdout
    d = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    units[u] = {"state": d.get("ActiveState"), "sub": d.get("SubState"),
                "restarts": int(d["NRestarts"]) if d.get("NRestarts", "").isdigit() else None}
print(json.dumps({"collected": int(time.time()), "host": host, "units": units, "certs": {}, "errors": {}}))
`;
// The program to start, as [command, ...first arguments]: $LIFEOS_SSH / $LIFEOS_CURL (a JSON array or a path) or the
// name on PATH. Checks put a Node stand-in there: Windows starts neither a shebang script nor, without a shell, a .cmd.
function program(name) {
  const v = process.env["LIFEOS_" + name.toUpperCase()];
  if (!v) return [name];
  try { const a = JSON.parse(v); if (Array.isArray(a) && a.length) return a.map(String); } catch (e) { /* a plain path */ }
  return [v];
}
function run(name, args, opts) {
  const [cmd, ...first] = program(name);
  return require("child_process").spawnSync(cmd, first.concat(args), opts);
}

function sshSnapshot(config) {
  const target = yamlValue(config, "server_ssh");
  const raw = yamlValue(config, "server_key");
  const key = /^~[\\/]/.test(raw) ? path.join(os.homedir(), raw.slice(2)) : raw;   // path.join: \ on Windows
  const units = (yamlValue(config, "server_units").match(/[\w@.-]+/g) || []);
  const args = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"].concat(key ? ["-i", key] : [], [target, "python3", "-"], units);
  const r = run("ssh", args, { input: SSH_SNAPSHOT, encoding: "utf8", timeout: 40000 });
  if (r.status !== 0) throw new Error("сервер по SSH не ответил: " + ((r.stderr || r.error?.message || "").trim().split("\n").pop() || "код " + r.status));
  return JSON.parse(r.stdout);
}

// Туннель к прокси (proxy_check: http://127.0.0.1:3128 в lifeos.yaml) — строкой в службах снимка: запрос к Anthropic
// через этот прокси; любой ответ сервера (даже 404) — туннель жив, нет ответа — тревога.
const PROXY_UNIT = "туннель к прокси";
function proxyCheck(config) {
  const proxy = yamlValue(config, "proxy_check");
  if (!proxy) return null;
  const r = run("curl", ["-s", "-o", os.devNull, "-w", "%{http_code}", "-m", "15", "-x", proxy,
    "https://api.anthropic.com/"], { encoding: "utf8", timeout: 20000 });
  const code = (r.stdout || "").trim();
  const up = r.status === 0 && /^[1-5]\d\d$/.test(code);
  return { state: up ? "active" : "failed", sub: up ? "running" : "нет ответа через " + proxy };
}

// «Обновить» у сервера, сайта и приложений — как refreshServer в плагине: ответ сервиса статистики (или снимок по
// SSH) -> заметки server/*.md и server/snapshot.json. get — запрос в сеть: (url, headers) -> { status, json };
// проверка подменяет его.
async function refreshServer(vault, get) {
  const settings = pluginSettings(vault);
  const config = readText(path.join(vault, "lifeos.yaml")) || "";
  const url = (yamlValue(config, "stats_url") || settings.statsUrl || "").replace(/\/+$/, "");
  let snap;
  const snapFile = path.join(vault, "server", "snapshot.json");
  if (!url && yamlValue(config, "server_ssh")) {
    const tunnel = proxyCheck(config);
    try { snap = sshSnapshot(config); } catch (e) {
      // сервер не ответил — прежний снимок с тревогой: карточка не должна показывать «всё работает» по старым данным
      const old = readJson(snapFile) || { units: {}, certs: {} };
      old.errors = Object.assign({}, old.errors, { "сервер": e.message });
      if (tunnel) old.units = Object.assign({}, old.units, { [PROXY_UNIT]: tunnel });
      writeIfChanged(snapFile, JSON.stringify(old));
      throw e;
    }
    if (tunnel) snap.units[PROXY_UNIT] = tunnel;
  } else {
    const token = settings.statsToken || (readText(path.join(os.homedir(), ".config", "lifeos", "stats-token")) || "").trim();
    if (!url) throw new Error("не задан адрес статистики — stats_url в lifeos.yaml (или server_ssh — снимок по SSH)");
    if (!token) throw new Error("не задан токен статистики: ни в настройках плагина, ни в ~/.config/lifeos/stats-token");
    // по расписанию (LIFEOS_PULT_AUTO) — из кэша сервиса; свежий сбор, мимо кэша, — только по кнопке «обновить»
    const r = await get(url + (process.env.LIFEOS_PULT_AUTO ? "/stats" : "/stats?fresh=1"), { Authorization: "Bearer " + token });
    if (r.status >= 400) throw new Error(r.status === 401 ? "токен не подошёл" : "ответ " + r.status);
    snap = r.json;
  }
  const api = plugin();
  api.setConfig(config);
  for (const [name, text] of Object.entries(api.serverNotes(snap))) writeIfChanged(path.join(vault, "server", name + ".md"), text);
  writeIfChanged(snapFile, JSON.stringify(snap));
  return api.serverAlerts(snap).length;
}

// Баланс DeepSeek — по ключу из настроек плагина. Ответ остаётся у расширения (memo): настройки плагина держит в
// памяти Obsidian, и запись в его data.json он затёр бы своей.
async function refreshDeepseek(vault, get, memo) {
  const key = pluginSettings(vault).deepseekKey;
  if (!key) throw new Error("не задан ключ DeepSeek в настройках «Обсерватории»");
  const r = await get("https://api.deepseek.com/user/balance", { Authorization: "Bearer " + key });
  if (r.status >= 400) throw new Error(r.status === 401 ? "ключ не подошёл" : "ответ " + r.status);
  const balance = { at: Math.floor(Date.now() / 1000), available: !!r.json.is_available, infos: r.json.balance_infos || [] };
  await memo.update("deepseek:" + vault, balance);
  return balance;
}

async function httpGet(url, headers) {
  const r = await fetch(url, { headers, signal: AbortSignal.timeout(30000) });
  let json = null;
  try { json = await r.json(); } catch (e) { /* не JSON — значит, ошибка; статус скажет какая */ }
  if (r.status < 400 && json == null) throw new Error("ответ не разобрался");
  return { status: r.status, json };
}

function collect(vault, memo) {
  const config = readText(path.join(vault, "lifeos.yaml")) || "";
  const settings = readJson(path.join(vault, ".obsidian", "plugins", "lifeos-chat", "data.json")) || {};
  const chatDir = String(settings.folder || "chat").replace(/\/+$/, "") + "/";
  const tasks = [], journal = [], chats = [], seen = new Set();
  const walk = (rel) => {
    let items;
    try { items = fs.readdirSync(path.join(vault, rel), { withFileTypes: true }); } catch (e) { return; }
    for (const it of items.sort((a, b) => a.name < b.name ? -1 : 1)) {
      const r = rel ? rel + "/" + it.name : it.name;
      if (it.isDirectory()) {
        // в пропускаемых папках задач нет, а из чатов нужны только имена — по ним календарь показывает чаты дня
        if (it.name.startsWith(".") || it.name === "node_modules" || (DASH_SKIP.test(r + "/") && !(r + "/").startsWith(chatDir))) continue;
        walk(r);
      } else if (it.name.endsWith(".md")) {
        if (DATED.test(it.name)) {
          if (r.startsWith("journal/")) journal.push(r.slice(0, -3));
          else if (r.startsWith(chatDir)) chats.push(r.slice(0, -3));
        }
        if (DASH_SKIP.test(r)) continue;
        const full = path.join(vault, r);
        let st;
        try { st = fs.statSync(full); } catch (e) { continue; }
        const mark = st.mtimeMs + ":" + st.size;
        let hit = taskCache.get(full);
        if (!hit || hit[0] !== mark) {
          const lines = [];
          (readText(full) || "").split("\n").forEach((raw, line) => { if (TASK_LINE.test(raw)) lines.push({ file: r, line, raw }); });
          taskCache.set(full, hit = [mark, lines]);
        }
        seen.add(full);
        tasks.push(...hit[1]);
      }
    }
  };
  walk("");
  for (const k of [...taskCache.keys()]) if (k.startsWith(vault + path.sep) && !seen.has(k)) taskCache.delete(k);

  const fin = yamlValue(config, "finance_note") || settings.financeNote || "";
  const finText = fin ? readText(path.join(vault, fin)) : null;
  const d = new Date();
  const today = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  return { today, config, tasks, journal, chats,
    finance: finText == null ? null : { path: fin, text: finText },
    server: readJson(path.join(vault, "server", "snapshot.json")),
    deepseek: newer(settings.deepseekBalance, memo && memo.get("deepseek:" + vault)), deepseekKey: !!settings.deepseekKey };   // сам ключ на страницу не уходит
}

// Баланс DeepSeek обновляют и Obsidian, и расширение — показывается тот, что свежее.
const newer = (a, b) => (!a ? b : !b ? a : (b.at || 0) > (a.at || 0) ? b : a) || null;

// Что нарисовать на месте заметки: блок lifeos-finance — деньги, lifeos-dashboard — пульт (demo внутри — витрина).
function kindOf(text) {
  const m = (text || "").match(/^```(lifeos-dashboard|lifeos-finance)[ \t]*\n([\s\S]*?)^```/m);
  if (!m) return null;
  return m[1] === "lifeos-finance" ? "finance" : m[2].trim() === "demo" ? "demo" : "dashboard";
}

// Ссылка виджета -> файл: адрес в сети, путь от корня хранилища (с .md или без) или имя заметки, если оно одно.
function resolveLink(vault, p) {
  const clean = String(p).split("|")[0].split("#")[0].trim();
  for (const c of [clean + ".md", clean]) {
    const full = path.join(vault, c);
    if (full.startsWith(vault + path.sep) && fs.existsSync(full) && fs.statSync(full).isFile()) return full;
  }
  const want = path.basename(clean).replace(/\.md$/, "") + ".md";
  const found = [];
  const walk = (dir) => {
    for (const it of fs.readdirSync(dir, { withFileTypes: true })) {
      if (it.name.startsWith(".") || it.name === "node_modules") continue;
      if (it.isDirectory()) walk(path.join(dir, it.name));
      else if (it.name === want) found.push(path.join(dir, it.name));
    }
  };
  try { walk(vault); } catch (e) { /* нечитаемая папка */ }
  return found.length === 1 ? found[0] : null;
}

module.exports = { collect, kindOf, resolveLink, vaultOf, refreshServer, refreshDeepseek, httpGet };
