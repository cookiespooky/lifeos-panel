// Проверка расширения без VS Code: сбор данных на выдуманном хранилище и разбор их кодом плагина.
//   node lifeos/shell/workspace_app/lib/pult_check.js
// Сами карточки рисует страница оболочки; здесь — данные и разбор их кодом плагина.
const fs = require("fs");
const os = require("os");
const path = require("path");

const ext = require("./pult.js");

let bad = 0;
const ok = (cond, what) => { console.log((cond ? "ok   " : "FAIL ") + what); if (!cond) bad++; };

const vault = fs.mkdtempSync(path.join(os.tmpdir(), "lifeos-pult-"));
const put = (rel, text) => { fs.mkdirSync(path.dirname(path.join(vault, rel)), { recursive: true }); fs.writeFileSync(path.join(vault, rel), text); };
put("lifeos.yaml", "owner: Проба\nfinance_note: finance/Деньги.md   # откуда пульт читает деньги\n");
put("Home.md", "---\ncssclasses: [lifeos-home]\n---\n```lifeos-dashboard\n```\n");
put("finance/Обзор.md", "```lifeos-finance\n```\n");
put("finance/Деньги.md", "# Деньги\n");
put("Витрина.md", "```lifeos-dashboard\ndemo\n```\n");
put("tasks/backlog.md", "# Задачи\n- [ ] Оплатить сервер 📅 2026-10-09 #tails\n- [x] Сдать макет ✅ 2026-10-07\n- [ ] \nтекст\n");
put("archive/old.md", "- [ ] задача из архива\n");
put("chat/2026-10-08 Разговор — мак.md", "- [ ] строка в чате\n");
put("journal/2026-10-08.md", "- [ ] Позвонить\n");
put("journal/заметка.md", "без даты\n");
put("projects/a/README.md", "a\n");
put("projects/b/README.md", "b\n");
put(".obsidian/plugins/lifeos-chat/data.json", JSON.stringify({ deepseekKey: "sk-secret", deepseekBalance: { at: 1, available: true, infos: [] } }));
put("server/snapshot.json", JSON.stringify({ collected: 1, host: { name: "demo" } }));

ok(ext.vaultOf(path.join(vault, "finance", "Обзор.md")) === vault, "хранилище находится по lifeos.yaml над заметкой");
ok(ext.vaultOf(path.join(os.tmpdir(), "нет", "x.md")) === null || !fs.existsSync(path.join(os.tmpdir(), "lifeos.yaml")), "вне хранилища — ничего");
ok(ext.kindOf(fs.readFileSync(path.join(vault, "Home.md"), "utf8")) === "dashboard", "Home — пульт");
ok(ext.kindOf(fs.readFileSync(path.join(vault, "finance/Обзор.md"), "utf8")) === "finance", "Обзор — деньги");
ok(ext.kindOf(fs.readFileSync(path.join(vault, "Витрина.md"), "utf8")) === "demo", "demo в блоке — витрина");
ok(ext.kindOf("# просто заметка\n") === null, "заметка без блока — не пульт");

const store = new Map();
const memo = { get: (k) => store.get(k), update: async (k, v) => { store.set(k, v); } };
const d = ext.collect(vault, memo);
const files = d.tasks.map((t) => t.file);
ok(d.tasks.length === 3, "строк задач три: две из бэклога и одна из журнала, пустая заготовка не в счёт — " + d.tasks.length);
ok(!files.some((f) => /^(archive|chat)\//.test(f)), "архив и чаты задач не дают");
const pay = d.tasks.find((t) => t.file === "tasks/backlog.md");
ok(pay.line === 1 && pay.raw.startsWith("- [ ] Оплатить"), "у строки задачи — файл, номер и текст");
ok(d.journal.join() === "journal/2026-10-08", "журнал — только заметки с датой в имени");
ok(d.chats.length === 1 && d.chats[0].startsWith("chat/2026-10-08"), "чаты дня — по именам из папки чатов");
ok(d.finance && d.finance.path === "finance/Деньги.md" && d.finance.text === "# Деньги\n", "заметка с деньгами — из finance_note, комментарий в строке не мешает");
ok(d.server && d.server.host.name === "demo", "снимок сервера прочитан");
ok(d.deepseekKey === true && !JSON.stringify(d).includes("sk-secret"), "ключ DeepSeek на страницу не уходит — только «есть»");
ok(/^\d{4}-\d\d-\d\d$/.test(d.today), "сегодня — дата");

put("tasks/backlog.md", "# Задачи\n- [ ] Одна новая и длинная задача\n");
ok(ext.collect(vault).tasks.filter((t) => t.file === "tasks/backlog.md").length === 1, "изменённый файл перечитывается");
fs.unlinkSync(path.join(vault, "journal/2026-10-08.md"));
ok(ext.collect(vault).tasks.length === 1, "удалённый файл из задач уходит");

ok(ext.resolveLink(vault, "tasks/backlog") === path.join(vault, "tasks/backlog.md"), "ссылка без .md");
ok(ext.resolveLink(vault, "Обзор") === path.join(vault, "finance/Обзор.md"), "ссылка по имени заметки");
ok(ext.resolveLink(vault, "README") === null, "имя, которое не одно, — не угадывается");
ok(ext.resolveLink(vault, "../../etc/hosts") === null, "путь за пределы хранилища не открывается");

// разбор тем же кодом, что на странице: настоящий main.js плагина с заглушкой obsidian
const vm = require("vm");
const ctx = vm.createContext({ console, setTimeout, clearTimeout, document: {} });
ctx.window = ctx;
vm.runInContext(fs.readFileSync(path.join(__dirname, "shim.js"), "utf8"), ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "..", "..", "obsidian_plugin", "main.js"), "utf8") +
  "\n;this.api = { parseTaskLine, taskText, setConfig, parseFinance, isoDay, dayOrder, serverAlerts, serverNotes, healthSummary };", ctx);
const first = ext.collect(vault).tasks[0];
ok(ctx.api.taskText(ctx.api.parseTaskLine(first.raw)) === "Одна новая и длинная задача", "строку задачи разбирает код плагина");
// тот же разбор, что vault/tasklines.py: одни примеры на оба языка
const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "fixtures", "tasklines_cases.json"), "utf8"));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const off = [];
for (const c of CASES.parse) {
  const t = ctx.api.parseTaskLine(c.line);
  if (c.want === null) { if (t !== null) off.push(c.line + " — не задача"); continue; }
  for (const [k, v] of Object.entries(c.want)) if (!same(t[k], v)) off.push(c.line + " · " + k + ": " + JSON.stringify(t[k]) + " ≠ " + JSON.stringify(v));
}
ok(!off.length, "строка задачи: разбор как в tasklines.py" + (off.length ? " — " + off.join("; ") : ""));
const dayTs = CASES.day.lines.map((l) => ctx.api.parseTaskLine(l)).sort(ctx.api.dayOrder).map((t) => t.text);
ok(same(dayTs, CASES.day.order), "список дня: по времени, без времени — по приоритету, выполненные вниз — " + dayTs.join(", "));
ok(ctx.api.setConfig(d.config).financeNote === "finance/Деньги.md", "lifeos.yaml разбирает код плагина");

// жизненные показатели (health от сервиса статистики): тревоги — только warn и bad, «выключено» — не тревога
const HL = { at: 1760000000, status: "bad", problems: 2, items: [
  { id: "disk", group: "server", title: "Диск", status: "warn", text: "свободно 10%" },
  { id: "client-mini", group: "client", group_title: "Клиент", title: "Клиент: Mac mini", status: "bad", text: "нет соединения" },
  { id: "mac", group: "mac", title: "Мак", status: "off", text: "спит или без сети" },
  { id: "unit:nginx", group: "units", title: "nginx", status: "ok", text: "работает" }] };
const hst = { collected: 1760000000, errors: {}, units: { nginx: { state: "failed", sub: "x" } }, certs: {}, health: HL };
const hal = ctx.api.serverAlerts(hst);
ok(hal.length === 2 && hal[0] === "Диск: свободно 10%" && !hal.some((a) => /Мак|nginx/.test(a)),
  "health: тревоги — только проблемы из жизненных показателей, спящий Мак и старые службы — нет: " + hal.join("; "));
ok(ctx.api.healthSummary(HL) === "2 проблемы" && ctx.api.healthSummary({ status: "ok", problems: 0 }) === "всё работает", "health: статус словами");
ok(/Жизненные показатели · 2 проблемы/.test(ctx.api.serverNotes(hst)["Машина"]) && /Клиент: Mac mini/.test(ctx.api.serverNotes(hst)["Машина"]),
  "health: заметка «Машина» начинается с жизненных показателей");

// «обновить»: сеть подменена, пишутся те же файлы, что пишет кнопка в Obsidian
(async () => {
  put("lifeos.yaml", "owner: Проба\nstats_url: https://stats.example.ru/\nfinance_note: finance/Деньги.md\n");
  put(".obsidian/plugins/lifeos-chat/data.json", JSON.stringify({ deepseekKey: "sk-secret", statsToken: "tok", deepseekBalance: { at: 1, available: true, infos: [] } }));
  const before = fs.readFileSync(path.join(vault, ".obsidian/plugins/lifeos-chat/data.json"), "utf8");
  const calls = [];
  const st = { collected: 1760000000, errors: {}, host: { name: "новый", cpus: 1, uptime_s: 86400, load: [0.1, 0.1, 0.1], mem_total: 2e9, mem_avail: 1e9, disk_total: 15e9, disk_free: 9e9, swap_total: 0, swap_free: 0 },
    units: { nginx: { state: "active", sub: "running" } }, certs: {} };
  const get = async (url, headers) => { calls.push([url, headers.Authorization]); return /deepseek/.test(url)
    ? { status: 200, json: { is_available: true, balance_infos: [{ currency: "USD", total_balance: "9.99" }] } } : { status: 200, json: st }; };
  await ext.refreshServer(vault, get);
  ok(calls[0][0] === "https://stats.example.ru/stats?fresh=1" && calls[0][1] === "Bearer tok", "сервер: адрес из lifeos.yaml, токен из настроек плагина, fresh=1");
  ok(ext.collect(vault, memo).server.host.name === "новый", "сервер: снимок записан и читается пультом");
  ok(fs.readdirSync(path.join(vault, "server")).some((f) => f.endsWith(".md")), "сервер: заметки server/*.md написаны кодом плагина");
  process.env.LIFEOS_PULT_AUTO = "1";                 // по расписанию — из кэша сервиса, без fresh
  calls.length = 0;
  await ext.refreshServer(vault, get);
  delete process.env.LIFEOS_PULT_AUTO;
  ok(calls[0][0] === "https://stats.example.ru/stats", "сервер по расписанию: без fresh=1 — сбор не гоняется заново");
  let err = "";
  await ext.refreshServer(vault, async () => ({ status: 401, json: null })).catch((e) => { err = e.message; });
  ok(err === "токен не подошёл" && ext.collect(vault, memo).server.host.name === "новый", "сервер: отказ не портит снимок");
  await ext.refreshDeepseek(vault, get, memo);
  ok(calls[1][1] === "Bearer sk-secret", "DeepSeek: ключ из настроек плагина");
  ok(ext.collect(vault, memo).deepseek.infos[0].total_balance === "9.99", "DeepSeek: показывается свежий баланс");
  ok(fs.readFileSync(path.join(vault, ".obsidian/plugins/lifeos-chat/data.json"), "utf8") === before, "DeepSeek: настройки плагина не тронуты");

  // сервер без сервиса статистики — снимок по SSH; ssh подменён: пишет свои аргументы и отдаёт снимок
  const bin = fs.mkdtempSync(path.join(os.tmpdir(), "lifeos-ssh-"));
  const argsFile = path.join(bin, "args");
  const snap = { collected: 1770000000, host: { name: "vps", cpus: 1, load: [0, 0, 0], mem_total: 1e9, mem_avail: 5e8, disk_total: 2e10, disk_free: 1e10 },
    units: { "lifeos-bot-x": { state: "active", sub: "running" }, tinyproxy: { state: "failed", sub: "failed" } }, certs: {}, errors: {} };
  // stand-ins in Node, given through $LIFEOS_SSH / $LIFEOS_CURL: Windows starts neither a #!/bin/sh script nor a .cmd
  // without a shell; `fake(name, js)` rewrites one between the cases below
  const fake = (name, js) => {
    const f = path.join(bin, name + ".js");
    fs.writeFileSync(f, js);
    process.env["LIFEOS_" + name.toUpperCase()] = JSON.stringify([process.execPath, f]);
  };
  fake("ssh", `const fs = require("fs"); fs.writeFileSync(${JSON.stringify(argsFile)}, process.argv.slice(2).join("\\n") + "\\n");
fs.readFileSync(0); process.stdout.write(${JSON.stringify(JSON.stringify(snap))});\n`);
  fake("curl", `process.stdout.write("404");\n`);    // туннель жив: Anthropic ответил через прокси
  put("lifeos.yaml", "owner: Проба\nserver_ssh: root@vps.example   # VPS\nserver_key: ~/.ssh/k\nserver_units: [lifeos-bot-x, tinyproxy]\nproxy_check: http://127.0.0.1:3128\n");
  let alerts = -1, sshErr = "";
  try { alerts = await ext.refreshServer(vault, async () => { throw new Error("сети быть не должно"); }); } catch (e) { sshErr = e.message; }
  const args = fs.existsSync(argsFile) ? fs.readFileSync(argsFile, "utf8").trim().split("\n") : [];
  ok(!sshErr && ext.collect(vault, memo).server.host.name === "vps", "сервер по SSH: снимок записан и читается пультом " + sshErr);
  ok(args.includes("root@vps.example") && args.includes(path.join(os.homedir(), ".ssh/k")) && args.slice(-2).join(" ") === "lifeos-bot-x tinyproxy",
    "сервер по SSH: хост, ключ и службы из lifeos.yaml");
  ok(alerts === 1, "сервер по SSH: упавшая служба — тревога");
  ok(ext.collect(vault, memo).server.units["туннель к прокси"].state === "active", "туннель к прокси: ответ через него — жив");
  fake("ssh", `process.stderr.write("Connection timed out\\n"); process.exit(255);\n`);
  sshErr = "";
  await ext.refreshServer(vault, null).catch((e) => { sshErr = e.message; });
  fake("curl", `process.stdout.write("000"); process.exit(7);\n`);
  sshErr = "";
  await ext.refreshServer(vault, null).catch((e) => { sshErr = e.message; });
  const after = ext.collect(vault, memo).server;
  ok(/не ответил: Connection timed out/.test(sshErr) && after.host.name === "vps", "сервер по SSH: нет ответа — ошибка, снимок прежний");
  ok(/не ответил/.test((after.errors || {})["сервер"] || ""), "сервер по SSH: нет ответа — тревога в снимке, а не «всё работает»");
  ok(after.units["туннель к прокси"].state === "failed", "туннель к прокси: нет ответа — тревога");
  delete process.env.LIFEOS_SSH;
  delete process.env.LIFEOS_CURL;
  fs.rmSync(bin, { recursive: true, force: true });

  fs.rmSync(vault, { recursive: true, force: true });
  console.log(bad ? "\nне прошло: " + bad : "\nвсё прошло");
  process.exit(bad ? 1 : 0);
})();
