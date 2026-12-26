// Данные пульта Obsidian для вкладок оболочки (pult.js) — отдельным процессом, JSON в stdout:
//   node collect.js data <хранилище>             строки задач, дни, деньги, снимок сервера, баланс DeepSeek — JSON
//   node collect.js refresh-server <хранилище>   «обновить» у сервера: сервис статистики → server/*.md и snapshot.json
//   node collect.js refresh-deepseek <хранилище> баланс DeepSeek по ключу из настроек плагина
// Баланс DeepSeek — файл WORKSPACE_STATE/memo.json (вне хранилища и вне git).
"use strict";
const fs = require("fs");
const path = require("path");

const ext = require("./pult.js");

const [what, vault] = process.argv.slice(2);
const memoFile = path.join(process.env.WORKSPACE_STATE || path.join(__dirname, ".state"), "memo.json");
const readMemo = () => { try { return JSON.parse(fs.readFileSync(memoFile, "utf8")); } catch (e) { return {}; } };
const memo = {
  get: (k) => readMemo()[k],
  update: async (k, v) => {
    const all = Object.assign(readMemo(), { [k]: v });
    fs.mkdirSync(path.dirname(memoFile), { recursive: true });
    fs.writeFileSync(memoFile, JSON.stringify(all));
  },
};

async function httpGet(url, headers) {          // то же, что httpGet расширения
  const r = await fetch(url, { headers, signal: AbortSignal.timeout(30000) });
  let json = null;
  try { json = await r.json(); } catch (e) { /* не JSON — статус скажет */ }
  if (r.status < 400 && json == null) throw new Error("ответ не разобрался");
  return { status: r.status, json };
}

(async () => {
  if (!vault || !fs.existsSync(path.join(vault, "lifeos.yaml"))) throw new Error("нет хранилища: " + vault);
  if (what === "data") return ext.collect(vault, memo);
  if (what === "refresh-server") return { alerts: await ext.refreshServer(vault, httpGet) };
  if (what === "refresh-deepseek") return { balance: await ext.refreshDeepseek(vault, httpGet, memo) };
  throw new Error("нет команды " + what);
})().then((out) => process.stdout.write(JSON.stringify(out)), (e) => { process.stderr.write(String(e.message || e)); process.exit(1); });
