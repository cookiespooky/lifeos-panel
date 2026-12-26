// LifeOS Chat: разговор с моделью на Маке. Заметка-чат (`type: chat`, команда «Новый чат») — сессия: сервер помнит
// разговор, сюда досылается только новое, ответ встаёт в конец. В любой другой заметке — вопрос по выделенному
// (или абзац под ответом модели — продолжение ветки), ответ встаёт сразу под ним. Ответ пишется в callout `> [!ai] <модель>`:
// тип общий для любой модели, чтобы анализ вырезал ответы по одному признаку, какая бы модель ни отвечала. Сервер файл не трогает: пишет только этот плагин, поэтому синк не
// конфликтует. requestUrl, а не fetch: на телефоне он обходит CORS и ограничения iOS на http.

const { Plugin, PluginSettingTab, Setting, Notice, MarkdownView, Modal, arrayBufferToBase64, base64ToArrayBuffer, Platform, requestUrl, moment, getAllTags } = require("obsidian");

const DEFAULTS = {
  endpoint: "",    // адрес сервера чата; общий для устройств — server_url в lifeos.yaml, это поле — запасное
  token: "",
  device: "",      // пусто — по платформе: «телефон» или «мак»
  model: "Claude",   // подпись в заголовке ответа; тип callout'а всегда ai
  folder: "chat",    // куда «Новый чат» кладёт заметки; папка вне git и вне анализа
  provider: "claude",          // claude — через сервер на Маке; deepseek — прямо с устройства, Мак не нужен
  deepseekKey: "",             // свой ключ LifeOS; настройки плагина не синкаются
  deepseekModel: "deepseek-chat",
  deepseekBalance: null,       // последний ответ /user/balance и когда он получен — у каждого устройства свой, как ключ
  syncBase: {},                // отпечатки файлов на прошлом синке с Маком: путь → sha1
  statsUrl: "",                // статистика сервера; общий адрес — stats_url в lifeos.yaml, это поле — запасное
  statsToken: "",              // печатает lifeos/stats-server/deploy.sh --pervyy
  financeNote: "",             // заметка с деньгами; общий путь — finance_note в lifeos.yaml, это поле — запасное
};
// ---------- Настройки хранилища: lifeos.yaml ----------
// Всё, что относится к конкретному владельцу, — не в коде, а в lifeos.yaml в корне хранилища: он едет на телефон
// вместе с заметками, поэтому настройка одна на все устройства. На устройстве остаются только токены и ключи
// (data.json плагина не синкается). Формат плоский, как его читает paths.py: `ключ: значение` или `ключ: [a, b]`.
//
//   owner: Имя                          # для промптов
//   server_url: http://mac.local:8790   # сервер чата и синка
//   stats_url: https://stats.example.com
//   finance_note: finance/Деньги.md     # откуда пульт читает деньги
//   finance_view: finance/Обзор         # куда ведёт виджет «Деньги»
//   server_title: Сервер                # как называть сервер в заметках
//   server_addr: 203.0.113.7
//   server_page: system                 # страница оболочки с жизненными показателями (view: system); тап по «Серверу» ведёт туда
//   server_quiet_units: [staging]       # сервисы, чьё «лежит» — не тревога
//   server_alerts: [app.broken = Приложение: сломано записей]     # путь в ответе статистики = текст тревоги
//   site_host: example.com
//   site_links: [Вебмастер = https://…, Метрика = https://…]
//   apps: [shop, game]                  # разделы ответа статистики, которые показывать как приложения
//   app_shop: [Магазин, Магазин, shop.example.com, заказы = orders / days.orders, покупатели = buyers]
//             # заметка, заголовок, адрес, дальше ряды: подпись = окно[ / ряд по дням]. Окно — объект
//             # {d1, d7, prev7, d30[, days]}; «.» — сам раздел. Ряд по дням — массив чисел или «days.поле».
//   server_labels: [users = покупателей, last = последний заказ]   # подписи к остальным полям раздела
function parseYamlFlat(text) {
  const out = {};
  for (let line of String(text || "").split("\n")) {
    line = line.replace(/\s+#.*$/, "").replace(/\s+$/, "");
    if (!line || line.trimStart().startsWith("#")) continue;
    const m = line.match(/^([A-Za-z_]\w*):\s*(.*)$/);
    if (!m) continue;
    const unq = (x) => x.trim().replace(/^["']|["']$/g, "");
    const val = m[2].trim();
    out[m[1]] = val.startsWith("[") && val.endsWith("]") ? val.slice(1, -1).split(",").map(unq).filter(Boolean) : unq(val);
  }
  return out;
}

function dashConfig(y) {
  const list = (v) => Array.isArray(v) ? v : v ? [v] : [];
  const pair = (x, sep) => { const i = x.indexOf(sep); return i < 0 ? [x.trim(), ""] : [x.slice(0, i).trim(), x.slice(i + sep.length).trim()]; };
  return {
    owner: y.owner || "",
    // The tag that closes a note from the model, in the vault's language: private_tag in lifeos.yaml.
    privatePaths: list(y.private),
    mapNote: y.vault_map !== undefined ? y.vault_map : "system/Карта.md",
    mapSources: list(y.vault_map_sources).length ? list(y.vault_map_sources) : list(y.notes).length ? list(y.notes) : ["."],
    statePath: y.state || ".lifeos/state",
    privateTag: "#" + String(y.private_tag || "private").replace(/^#/, ""),
    // Папки, которые модель по ключу (DeepSeek) не видит ни поиском, ни чтением, ни как текущую заметку.
    // По умолчанию — contacts: там телефоны, даты рождения, реквизиты.
    modelDeny: (y.model_deny !== undefined ? list(y.model_deny) : ["contacts"]).map((d) => String(d).replace(/\/+$/, "")).filter(Boolean),
    serverUrl: y.server_url || "", statsUrl: y.stats_url || "",
    financeNote: y.finance_note || "", financeView: y.finance_view || "",
    serverTitle: y.server_title || "Сервер", serverAddr: y.server_addr || "", serverPage: y.server_page || "",
    quietUnits: list(y.server_quiet_units),
    alerts: list(y.server_alerts).map((x) => pair(x, "=")),
    siteHost: y.site_host || "", siteLinks: list(y.site_links).map((x) => pair(x, "=")),
    labels: Object.fromEntries(list(y.server_labels).map((x) => pair(x, "="))),
    apps: list(y.apps).map((id) => {
      const a = list(y["app_" + id]);
      return { id, note: a[0] || id, title: a[1] || a[0] || id, addr: a[2] || "",
        rows: a.slice(3).map((r) => { const [label, spec] = pair(r, "="); const [win, days] = pair(spec, "/"); return { label, win: win || ".", days }; }) };
    }),
  };
}
let CFG = dashConfig({});
function setConfig(text) { CFG = dashConfig(parseYamlFlat(text)); return CFG; }

// Ответ модели: [!ai], а в старых заметках — [!claude]. Этот же признак вырезает observe.py (AI_CALLOUT).
const AI_CALLOUT = /^\s*>\s*\[!(ai|claude)\][+-]?/i;

// Каждый файл пишет одно устройство: чат и входящие задачи носят его имя, поэтому синк не сталкивает правки
// с двух сторон. Настройки плагина не синкаются (data.json у каждого устройства свой), так что имя у каждого устройства своё.
function deviceName(settings) {
  return (settings.device || (Platform.isMobile ? "телефон" : "мак")).trim();
}

const POLL_MS = 700;
const MAX_POLL_FAILURES = 8; // подряд; на телефоне связь моргает

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Пока ответ идёт, в заголовке callout'а стоит невидимая метка: по ней плагин находит свой блок. По тексту искать
// нельзя — редактор Obsidian сам правит вписанное (26.09 перенумеровал список «1.» в «4.»), совпадение пропадало,
// и ответ молча обрывался. Один ответ на заметку за раз (busy), поэтому метка одна; в конце она снимается.
const STREAM_MARK = "⁣";

function callout(text, model, streaming) {
  return "> [!ai] " + model + (streaming ? STREAM_MARK : "") + "\n"
    + text.split("\n").map((l) => (l ? "> " + l : ">")).join("\n");
}

// Границы блока с меткой: от начала строки заголовка до конца последней строки цитаты под ним.
function markedBlock(data) {
  const m = data.lastIndexOf(STREAM_MARK);
  if (m < 0) return null;
  const from = data.lastIndexOf("\n", m) + 1;
  let to = data.indexOf("\n", m);
  if (to < 0) return { from, to: data.length };
  for (;;) {
    const nl = data.indexOf("\n", to + 1);
    const end = nl < 0 ? data.length : nl;
    if (!/^\s*>/.test(data.slice(to + 1, end))) break;
    to = end;
    if (nl < 0) break;
  }
  return { from, to };
}

// Раздел «Куда положить» в ответе: предложения модели, куда ляжет мысль. Разбирает его команда «Разложить из ответа».
const PLACE_HEADING = /^\s*>\s*#{2,4}\s*Куда положить\s*$/;

// Задачи из последнего ответа: строки `- [ ] …` внутри последнего callout'а Claude — до «Куда положить»:
// в черновиках для файлов проектов тоже бывают `- [ ]`, но это текст для файла, а не задачи во входящие.
function answerTasks(note) {
  const lines = note.split("\n");
  let i = lines.length - 1;
  while (i >= 0 && !AI_CALLOUT.test(lines[i])) i--;
  if (i < 0) return [];
  const out = [];
  for (let j = i + 1; j < lines.length && /^\s*>/.test(lines[j]) && !PLACE_HEADING.test(lines[j]); j++) {
    const m = lines[j].match(/^\s*>\s*[-*] \[ \] (.+)$/);
    if (m) out.push(m[1].trim());
  }
  return out;
}

// Ответы модели в заметке: [{ from, to }] — строки заголовка callout'а и последней строки цитаты под ним.
function aiBlocks(lines) {
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    if (!AI_CALLOUT.test(lines[i])) continue;
    let j = i;
    while (j + 1 < lines.length && /^\s*>/.test(lines[j + 1]) && !AI_CALLOUT.test(lines[j + 1])) j++;
    out.push({ from: i, to: j });
    i = j;
  }
  return out;
}

// Куда модели можно предлагать класть. Вектор — решение владельца, архив, код и system/ — не место для мысли.
const PLACE_TARGET = /^(knowledge\/(hypotheses|ideas|context|reasoning|positioning)\/[^/]+\.md|knowledge\/backlog\.md|tasks\/backlog\.md|projects\/.+\.md)$/;
const PLACE_ITEM = /^\d+\.\s+(.+?)\s+→\s+(новый|дописать)\s+`([^`]+)`(?:\s+§\s+(.+?))?\s+—\s+(.+)$/;
const MOVE_ITEM = /^\d+\.\s+(.+?)\s+→\s+переместить\s+`([^`]+)`\s+→\s+`([^`]+)`(?:\s+—\s+(.+))?$/;
const RENAME_ITEM = /^\d+\.\s+имя\s+→\s+«(.+?)»(?:\s+—\s+(.*))?$/;
// Имя, которое дал Obsidian, а не человек; такое модель может предложить заменить. Это же правило — в observe.py.
const DEFAULT_NOTE_NAME = /^(Без названия|Untitled)( \d+)?$/i;

// Предложения из ответа под курсором, иначе — из последнего ответа, где они есть. Черновик читается из заметки
// в момент команды, поэтому правка владельца в блоке ```md и есть то, что ляжет в файл.
function placeItems(note, cursorLine) {
  const lines = note.split("\n");
  const blocks = aiBlocks(lines);
  const hasPlace = (b) => lines.slice(b.from, b.to + 1).some((l) => PLACE_HEADING.test(l));
  const block = blocks.find((b) => b.from <= cursorLine && cursorLine <= b.to && hasPlace(b))
    || blocks.filter(hasPlace).pop();
  if (!block) return [];
  const body = lines.slice(block.from + 1, block.to + 1).map((l) => l.replace(/^\s*>\s?/, ""));
  let k = body.findIndex((l) => /^#{2,4}\s*Куда положить\s*$/.test(l));
  const items = [];
  for (k++; k < body.length; k++) {
    const line = body[k].trim();
    const r = line.match(RENAME_ITEM);
    if (r) { items.push({ kind: "имя", action: "имя", title: r[1].trim(), why: (r[2] || "").trim() }); continue; }
    const mv = line.match(MOVE_ITEM);
    if (mv) {
      items.push({ kind: mv[1].replace(/\*/g, "").trim(), action: "переместить", source: mv[2].trim(), target: mv[3].trim(),
        why: (mv[4] || "").trim() });
      continue;
    }
    const m = line.match(PLACE_ITEM);
    if (!m) continue;
    const item = { kind: m[1].replace(/\*/g, "").trim(), action: m[2], target: m[3].trim(),
      section: (m[4] || "").trim(), why: m[5].trim(), text: "" };
    if (/^```/.test((body[k + 1] || "").trim())) {
      const draft = [];
      for (k += 2; k < body.length && !/^```\s*$/.test(body[k].trim()); k++) draft.push(body[k]);
      item.text = draft.join("\n").replace(/\s+$/, "");
    }
    items.push(item);
  }
  return items;
}

// ---------- DeepSeek: ответ прямо с телефона, без Мака ----------
// Плагин сам ходит в API DeepSeek и сам выполняет инструменты по хранилищу на устройстве. Хранилище целиком модель не
// видит: начинает с карты (system/Карта.md, собирает Мак) и ходит по графу от текущей заметки. Писать она не может —
// предлагает задачи, перенос и запись; плагин вписывает их в «Куда положить», раскладывает владелец (2026-09-27).
const DEEPSEEK_URL = "https://api.deepseek.com/chat/completions";
const DS_MAX_ROUNDS = 6;          // шагов с инструментами на один вопрос
const DS_READ_CAP = 3000;         // знаков на одно чтение заметки
const DS_NOTE_CAP = 8000;         // знаков текущей заметки в вопросе
// $ за миллион токенов в часы пик; вне пика — вдвое меньше. Сверять на api-docs.deepseek.com/quick_start/pricing
// (сверено 2026-10-02: до того вход из кэша считался по $0.07 и расход был завышен в разы).
const DS_PRICE = { in: 0.30, cached: 0.006, out: 1.20 };
// Часы пик DeepSeek: 01:00–04:00 и 06:00–10:00 UTC с понедельника по пятницу (китайские праздники не в счёт — их тут нет).
const dsPeak = (d) => { const h = d.getUTCHours(), day = d.getUTCDay(); return day >= 1 && day <= 5 && ((h >= 1 && h < 4) || (h >= 6 && h < 10)); };
const MAP_NOTE = "system/Карта.md";
const MOVE_SOURCES = /^(inbox|chat)\//;
const PRIORITY_EMOJI = { high: "⏫", medium: "🔼", low: "🔽" };

// Начало промпта постоянное (инструкция + карта): DeepSeek берёт его из кэша, а кэш в полсотни раз дешевле. Дата и заметка —
// в сообщении пользователя, чтобы не ломать кэш.
const dsSystem = (owner) => [
  "Ты помогаешь владельцу хранилища Obsidian (LifeOS), обычно с телефона." + (owner ? " Его зовут " + owner + "." : "") + " Отвечай коротко — 3–6 строк, если он не",
  "просил подробно, — по-русски, обычным Markdown без заголовков первого уровня; не пересказывай вопрос. Ответ оформит",
  "плагин — не начинай с `>`.",
  "",
  "Хранилище целиком ты не видишь. Ниже — карта: что где лежит. Дальше смотри сам: search — найти заметки по словам,",
  "read — read a note or section, links — outgoing links and backlinks, list —",
  "файлы папки. Начинай от текущей заметки и карты, открывай только нужное: каждый шаг стоит токенов, шагов не больше шести.",
  "",
  "Писать в файлы ты не можешь. Если есть что положить — предложи инструментом, владелец сам отметит, что принять:",
  "- propose_tasks — задачи в бэклог. Задача — действие, которое он сделает, а не тема; категория — тег из карты;",
  "  срок — только настоящий, названный им.",
  "- propose_move — переложить заметку из inbox/ или chat/ в knowledge/<папка>/ или projects/<проект>/ — больше никуда.",
  "- propose_write — новый файл или дописать в существующий (в раздел по заголовку). Прежде чем дописывать, открой",
  "  файл: он и раздел должны существовать. Имена новых файлов — английские, по смыслу.",
  "Менять существующее ты не можешь: если задача уже есть в бэклоге — не предлагай её второй раз, а поправку (срок,",
  "приоритет) скажи словами. Вектор (knowledge/vector.md) меняет только владелец — поправку тоже словами.",
  "Нечего класть — ничего не предлагай. Сначала вызови propose_*, потом отвечай; не пиши «предложил», если инструмент",
  "не вызван. Список предложений плагин допишет под ответом сам — не повторяй его.",
].join("\n");

const dsFn = (name, description, properties, required) =>
  ({ type: "function", function: { name, description, parameters: { type: "object", properties, required } } });
const dsStr = (description) => ({ type: "string", description });
const DS_TOOLS = [
  dsFn("search", "Найти заметки по словам. До 8: путь и первая строка.", { query: dsStr("слова") }, ["query"]),
  dsFn("read", "Прочитать заметку по пути или имени; section — только раздел с этим заголовком. До 3000 знаков.",
    { note: dsStr("путь или имя"), section: dsStr("заголовок раздела, необязательно") }, ["note"]),
  dsFn("links", "Graph links: outgoing links and backlinks.", { note: dsStr("путь или имя") }, ["note"]),
  dsFn("list", "Файлы папки.", { folder: dsStr("папка от корня, например projects/lab") }, ["folder"]),
  dsFn("propose_tasks", "Предложить задачи в tasks/backlog.md. Ничего не записывает.", {
    tasks: { type: "array", items: { type: "object", properties: {
      text: dsStr("что сделать"), category: dsStr("тег категории без # из карты"),
      priority: { type: "string", enum: ["high", "medium", "low", "none"] },
      due: dsStr("ГГГГ-ММ-ДД, только настоящий срок") }, required: ["text", "category"] } },
    why: dsStr("почему, одной фразой") }, ["tasks", "why"]),
  dsFn("propose_move", "Предложить переложить заметку из inbox/ или chat/ в другую папку.",
    { note: dsStr("путь заметки"), to_folder: dsStr("папка назначения"), why: dsStr("почему, одной фразой") },
    ["note", "to_folder", "why"]),
  dsFn("propose_write", "Предложить новый файл или дописать в существующий. Ничего не записывает.", {
    kind: dsStr("что это: гипотеза, довод, рассуждение, контекст, позиционирование, проект…"),
    action: { type: "string", enum: ["new", "append"] }, path: dsStr("путь от корня хранилища"),
    section: dsStr("для append: заголовок раздела, необязательно"), text: dsStr("текст ровно в том виде, в каком встанет"),
    why: dsStr("почему, одной фразой") }, ["kind", "action", "path", "text", "why"]),
];

const DS_STATUS = { search: "ищу", read: "читаю", links: "reading links", list: "смотрю папку",
  propose_tasks: "собираю задачи", propose_move: "предлагаю перенос", propose_write: "предлагаю запись" };

async function dsTool(api, name, a, proposals) {
  const s = (v) => String(v == null ? "" : v);
  if (name === "search") return api.search(s(a.query));
  if (name === "read") return api.read(s(a.note), s(a.section));
  if (name === "links") return api.links(s(a.note));
  if (name === "list") return api.list(s(a.folder));
  if (name === "propose_tasks") proposals.push({ type: "tasks", tasks: Array.isArray(a.tasks) ? a.tasks : [], why: s(a.why) });
  else if (name === "propose_move") proposals.push({ type: "move", note: s(a.note), to: s(a.to_folder), why: s(a.why) });
  else if (name === "propose_write") proposals.push({ type: "write", kind: s(a.kind), action: s(a.action), path: s(a.path),
    section: s(a.section), text: s(a.text), why: s(a.why) });
  else return "нет такого инструмента";
  return "предложено; ничего не записано — владелец отметит, что принять";
}

// Один вопрос: «модель → инструменты → модель». DS_MAX_ROUNDS шагов со всеми инструментами, потом один шаг только с
// propose_* (иначе модель, дочитав до лимита, пишет «предложил», ничего не предложив — 27.09), потом ответ без инструментов.
const DS_PROPOSE_TOOLS = DS_TOOLS.filter((t) => t.function.name.startsWith("propose_"));
async function dsRun({ api, post, key, model, system, user, onStatus }) {
  const messages = [{ role: "system", content: system }, { role: "user", content: user }];
  const proposals = [];
  const usage = { hit: 0, miss: 0, out: 0 };
  for (let round = 0; ; round++) {
    const last = round > DS_MAX_ROUNDS;           // последний шаг — без инструментов: пора отвечать
    const proposeOnly = round === DS_MAX_ROUNDS;  // читать больше нельзя, предложить ещё можно
    if (proposeOnly) messages.push({ role: "user", content: "Шаги на чтение кончились. Если есть что предложить — вызови propose_* сейчас, иначе отвечай." });
    const r = await post(DEEPSEEK_URL, key, { model, messages, max_tokens: 2000,
      tools: proposeOnly ? DS_PROPOSE_TOOLS : DS_TOOLS, tool_choice: last ? "none" : "auto" });
    const u = r.usage || {};
    usage.hit += u.prompt_cache_hit_tokens || 0;
    usage.miss += u.prompt_cache_miss_tokens != null ? u.prompt_cache_miss_tokens : (u.prompt_tokens || 0);
    usage.out += u.completion_tokens || 0;
    const msg = r.choices[0].message;
    messages.push(msg);
    if (last || !msg.tool_calls || !msg.tool_calls.length) return { text: (msg.content || "").trim(), proposals, usage };
    if (api.beginRound) api.beginRound();
    for (const call of msg.tool_calls) {
      let args = {};
      try { args = JSON.parse(call.function.arguments || "{}"); } catch (e) { /* модель прислала не JSON */ }
      if (onStatus) await onStatus(call.function.name, args);
      let result;
      try { result = await dsTool(api, call.function.name, args, proposals); } catch (e) { result = "ошибка: " + e.message; }
      messages.push({ role: "tool", tool_call_id: call.id,
        content: typeof result === "string" ? result : JSON.stringify(result) });
    }
  }
}

// Предложения → раздел «Куда положить» того же формата, что у Claude: разбирает и раскладывает одна команда.
// `headings` — тег категории → текст заголовка в бэклоге до « — », `resolve` — имя заметки → путь.
function dsRender(proposals, headings, resolve) {
  const one = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const items = [];
  for (const p of proposals) {
    if (p.type === "tasks") {
      const byCat = {};
      for (const t of p.tasks) {
        const cat = one(t.category).replace(/^#/, "");
        (byCat[cat] = byCat[cat] || []).push(t);
      }
      for (const [cat, ts] of Object.entries(byCat)) {
        const lines = ts.map((t) => "- [ ] " + one(t.text) + (cat ? " #" + cat : "")
          + (PRIORITY_EMOJI[t.priority] ? " " + PRIORITY_EMOJI[t.priority] : "")
          + (/^\d{4}-\d{2}-\d{2}$/.test(one(t.due)) ? " 📅 " + one(t.due) : ""));
        items.push("задачи → дописать `tasks/backlog.md`" + (headings[cat] ? " § " + headings[cat] : "")
          + " — " + (one(p.why) || "задачи из текста") + "\n```md\n" + lines.join("\n") + "\n```");
      }
    } else if (p.type === "move") {
      const from = resolve(p.note) || one(p.note);
      items.push("заметка → переместить `" + from + "` → `" + one(p.to).replace(/\/+$/, "") + "/"
        + from.split("/").pop() + "` — " + one(p.why));
    } else if (p.type === "write" && p.path && p.text) {
      items.push(one(p.kind || "запись") + " → " + (p.action === "new" ? "новый" : "дописать") + " `" + one(p.path) + "`"
        + (p.section ? " § " + one(p.section) : "") + " — " + one(p.why)
        + "\n```md\n" + String(p.text).replace(/\s+$/, "") + "\n```");
    }
  }
  return items.length ? "### Куда положить\n\n" + items.map((it, i) => (i + 1) + ". " + it).join("\n") : "";
}

function dsUsageLine(u) {
  const cost = (u.miss * DS_PRICE.in + u.hit * DS_PRICE.cached + u.out * DS_PRICE.out) / 1e6 * (dsPeak(new Date()) ? 1 : 0.5);
  const k = (n) => (n / 1000).toFixed(1) + "k";
  return "*DeepSeek · вход " + k(u.hit + u.miss) + " (из кэша " + k(u.hit) + ") · выход " + k(u.out)
    + " · ≈$" + cost.toFixed(4) + "*";
}

// Ответы модели не уходят обратно ей же как текст владельца (то же правило, что `aitext.strip_ai` на Маке).
function stripAi(text) {
  const out = [];
  let inside = false;
  for (const line of text.split("\n")) {
    if (AI_CALLOUT.test(line)) { inside = true; continue; }
    if (inside && /^\s*>/.test(line)) continue;
    inside = false;
    out.push(line);
  }
  return out.join("\n");
}

// Раздел заметки по заголовку — до следующего заголовка того же или старшего уровня.
function sectionOf(text, section) {
  const lines = text.split("\n");
  const want = section.replace(/^#+\s*/, "").trim().toLowerCase();
  const at = lines.findIndex((l) => { const h = l.match(/^(#{1,6})\s+(.+?)\s*$/); return h && h[2].toLowerCase().startsWith(want); });
  if (at < 0) return null;
  const level = lines[at].match(/^#+/)[0].length;
  let end = at + 1;
  while (end < lines.length && !(/^#{1,6}\s/.test(lines[end]) && lines[end].match(/^#+/)[0].length <= level)) end++;
  return lines.slice(at, end).join("\n");
}

function firstLine(text) {
  const body = text.replace(/^---\n[\s\S]*?\n---\n?/, "");
  const l = body.split("\n").find((x) => x.trim() && !/^\s*>/.test(x));
  return (l || "").replace(/^#+\s*/, "").trim().slice(0, 120);
}

// Вопрос к DeepSeek: дата и путь, выделенное и заметка без ответов модели — или весь чат.
function dsUserMessage({ date, path, chat, selection, note }) {
  const body = note.replace(/^---\n[\s\S]*?\n---\n?/, "");
  // День недели — словами: «до пятницы» модель без него считает с ошибкой (27.09 назвала пятницей 04.10).
  const weekday = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"][new Date(date + "T12:00:00").getDay()];
  const head = "Сегодня " + date + ", " + weekday + ". Текущая заметка: " + path + ".\n\n";
  if (chat) {
    return head + "Это чат: ниже вся заметка, прошлые ответы — в `> [!ai]`. Ответь на последнее сообщение владельца.\n\n"
      + body.slice(-DS_NOTE_CAP * 2);
  }
  return head + "Вопрос (выделенное владельцем):\n\n" + selection + "\n\nЗаметка целиком, для контекста (без ответов модели):\n\n"
    + stripAi(body).slice(0, DS_NOTE_CAP);
}

// ---------- Синк с Маком ----------
// Мак — хаб (сервер LifeOS, `lifeos/server/syncsrv.py`), телефон — клиент: только по кнопке «Синк» (решение 2026-09-27).
// Три состояния на файл: у себя (L), на Маке (R), на прошлом синке (B). Изменилось с одной стороны — переносится на
// другую; удалено с одной, а другая не менялась — удаляется и там, в корзину; изменилось с обеих — обе версии
// остаются, вторая рядом «(конфликт, <устройство> <дата>)», кроме journal/: там строки объединяются (mergeLines).
// Молча ничего не перезаписывается.
const sha1 = async (buf) => [...new Uint8Array(await crypto.subtle.digest("SHA-1", buf))]
        .map((x) => x.toString(16).padStart(2, "0")).join("");

function syncable(rel, skip) {
  const parts = rel.split("/").filter(Boolean);
  return parts.length > 0 && ![".session", ".session-journal", ".session-wal", ".session-shm"].some((s) => rel.endsWith(s)) && !skip.some((s) => rel.startsWith(s)) && !parts.some((p) => p.startsWith(".") || p.startsWith("_"));
}

function conflictName(path, device, date) {
  const dot = path.lastIndexOf(".");
  const [stem, ext] = dot > path.lastIndexOf("/") ? [path.slice(0, dot), path.slice(dot)] : [path, ""];
  return stem + " (конфликт, " + device + " " + date + ")" + ext;
}

// Дневные заметки пишут оба устройства (ссылки на новые заметки, записи) — копия-конфликт была бы каждый день. Поэтому
// их версии объединяются по строкам: общие строки один раз, строки только с Мака и только отсюда — на своих местах
// (сначала с Мака). Отпечаток прошлого синка — хеш, а не текст, так что слияние двустороннее: строка, удалённая с одной
// стороны, пока другая дописывала, вернётся. Для дневника это лучше, чем потерять запись.
const MERGE_DIRS = /^journal\//;

function mergeLines(theirs, mine) {
  const a = theirs.split("\n"), b = mine.split("\n");
  const n = a.length, m = b.length;
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));   // длина общей подпоследовательности с конца
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) {
    L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  }
  const out = [];
  let i = 0, j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) { out.push(a[i]); i++; j++; }
    else if (j >= m || (i < n && L[i + 1][j] >= L[i][j + 1])) out.push(a[i++]);
    else out.push(b[j++]);
  }
  return out.join("\n");
}

function b64ToText(b64) {
  return new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
}

function textToB64(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

// `remote` — {list, get, put, del} к хабу; `local` — {list, read, write, trash} к хранилищу устройства; `base` — отпечатки
// прошлого синка. Возвращает новые отпечатки и сводку. Ошибка одного файла не останавливает остальные.
async function syncRun({ remote, local, base, device, date }) {
  const r = await remote.list();
  const skip = r.skip || [];
  const L = await local.list(skip);                // путь → отпечаток
  const R = {};
  for (const [p, v] of Object.entries(r.files)) R[p] = v.hash;
  const next = {};
  const s = { down: [], up: [], delLocal: [], delRemote: [], conflicts: [], kept: [], errors: [] };
  const paths = [...new Set([...Object.keys(L), ...Object.keys(R), ...Object.keys(base)])].sort();
  for (const p of paths) {
    const l = L[p], rr = R[p], b = base[p];
    try {
      if (l === rr) { if (l) next[p] = l; continue; }
      if (p.startsWith("system/")) {                // пишет только Мак: всегда с Мака, без конфликтов
        if (rr === undefined) { if (l !== undefined) { await local.trash(p); s.delLocal.push(p); } }
        else { await local.write(p, (await remote.get(p)).data); next[p] = rr; s.down.push(p); }
        continue;
      }
      if (l === b) {                                // здесь не менялось — берём с Мака
        if (rr === undefined) { await local.trash(p); s.delLocal.push(p); }
        else { await local.write(p, (await remote.get(p)).data); next[p] = rr; s.down.push(p); }
      } else if (rr === b) {                        // на Маке не менялось — отдаём своё
        if (l === undefined) { await remote.del(p, b); s.delRemote.push(p); }
        else { next[p] = (await remote.put(p, rr === undefined ? null : rr, await local.read(p))).hash; s.up.push(p); }
      } else if (l === undefined) {                 // удалено здесь, изменено на Маке — вернуть
        await local.write(p, (await remote.get(p)).data); next[p] = rr; s.kept.push(p + " (удалено здесь, изменено на Маке — вернул)");
      } else if (rr === undefined) {                // удалено на Маке, изменено здесь — вернуть
        next[p] = (await remote.put(p, null, await local.read(p))).hash; s.kept.push(p + " (удалено на Маке, изменено здесь — вернул)");
      } else if (MERGE_DIRS.test(p) && p.endsWith(".md")) {   // дневная заметка с обеих сторон — строки объединяются
        const merged = textToB64(mergeLines(b64ToText((await remote.get(p)).data), b64ToText(await local.read(p))));
        next[p] = (await remote.put(p, rr, merged)).hash;
        await local.write(p, merged);
        s.kept.push(p + " (изменено с обеих сторон — строки объединены)");
      } else {                                      // изменено с обеих сторон — обе версии
        // A retry can find the phone copy on either side. Never replace a different
        // copy, including one edited since an earlier conflict on the same day.
        const mine = await local.read(p);
        if (await sha1(base64ToArrayBuffer(mine)) !== l) throw new Error("Local note changed; retry");
        let copy;
        for (let i = 1; ; i++) {
          copy = conflictName(p, device, i === 1 ? date : date + " " + i);
          if (R[copy] === l && (L[copy] === l || next[copy] === l)) break;
          if (R[copy] === l && !(copy in L) && !(copy in base)) {
            await local.createCopy(copy, mine);
            L[copy] = l;
            break;
          }
          if (!(copy in L) && !(copy in R) && !(copy in base) && !(copy in next)) break;
        }
        const theirs = await remote.get(p);
        if (theirs.hash !== rr) throw new Error("Remote note changed; retry");
        if (!(copy in R)) {
          // Store remotely first. On interruption the next pass downloads this
          // very copy instead of issuing a second create against a stale base.
          next[copy] = (await remote.put(copy, null, mine)).hash;
          await local.createCopy(copy, mine);
        } else {
          next[copy] = l;
        }
        if (await local.read(p) !== mine) throw new Error("Local note changed; retry");
        await local.write(p, theirs.data);
        next[p] = rr;
        s.conflicts.push(copy);
      }
    } catch (e) {
      if (b) next[p] = b;                           // не вышло — прошлый отпечаток остаётся, следующий синк попробует снова
      s.errors.push(p + ": " + e.message);
    }
  }
  return { base: next, summary: s, plugin: r.plugin || {} };
}

// Ссылка на источник в строке задачи — перед полями Tasks: 📅, ⏫ и прочие должны стоять в конце строки.
function withSource(line, source) {
  const m = line.match(/^(.*?)(\s*[📅⏳🛫🔁⏫🔼🔽🔺⏬✅].*)?$/u);
  return m[1].replace(/\s+$/, "") + " " + source + (m[2] || "");
}

// Вставить текст в конец раздела `§ Заголовок` (до следующего заголовка того же или старшего уровня) или файла.
function insertInto(data, section, text) {
  if (!section) return data.replace(/\s*$/, "") + "\n\n" + text + "\n";
  const lines = data.split("\n");
  const want = section.replace(/^#+\s*/, "").trim().toLowerCase();
  const at = lines.findIndex((l) => { const h = l.match(/^(#{1,6})\s+(.+?)\s*$/); return h && (h[2].toLowerCase() === want || h[2].toLowerCase().startsWith(want + " ")); });
  if (at < 0) throw new Error("нет раздела «" + section + "»");
  const level = lines[at].match(/^#+/)[0].length;
  let end = at + 1;
  while (end < lines.length && !(/^#{1,6}\s/.test(lines[end]) && lines[end].match(/^#+/)[0].length <= level)) end++;
  let last = end - 1;
  while (last > at && !lines[last].trim()) last--;
  const before = lines.slice(0, last + 1);
  const listy = /^\s*[-*] /.test(lines[last] || "") && /^\s*[-*] /.test(text);
  const pad = last === at || !listy ? [""] : [];     // к списку — вплотную, к заголовку или абзацу — через строку
  return [...before, ...pad, text, "", ...lines.slice(end)].join("\n").replace(/\n{3,}/g, "\n\n");
}

// Продолжение ветки: курсор в абзаце, над которым (через пустые строки или вплотную) стоит ответ модели.
// Тогда вопрос — этот абзац, и ответ встанет под ним, как под выделенным. Иначе null.
function threadAt(ed) {
  const line = (i) => ed.getLine(i);
  const blank = (i) => !line(i).trim();
  const quote = (i) => /^\s*>/.test(line(i));
  const cur = ed.getCursor().line;
  if (blank(cur) || quote(cur)) return null;
  let a = cur;
  while (a > 0 && !blank(a - 1) && !quote(a - 1)) a--;
  let b = cur;
  while (b < ed.lineCount() - 1 && !blank(b + 1) && !quote(b + 1)) b++;
  let k = a - 1;
  while (k >= 0 && blank(k)) k--;
  if (k < 0 || !quote(k)) return null;
  while (k >= 0 && quote(k) && !AI_CALLOUT.test(line(k))) k--;       // вверх по цитате до её заголовка
  if (k < 0 || !AI_CALLOUT.test(line(k))) return null;              // чужая цитата, не ответ модели
  const text = [];
  for (let i = a; i <= b; i++) text.push(line(i));
  return { from: a, to: b, text: text.join("\n").trim(), glued: a > 0 && quote(a - 1) };
}

// Имя, которое даёт «Новый чат»: дата, время, устройство. Переименовывается только чат (type: chat) и только с таким
// именем — своё название владелец сохранит.
const DEFAULT_CHAT_NAME = /^\d{4}-\d{2}-\d{2} \d{2}-\d{2} — .+$/;

function frontmatterOf(app, file) {
  const cache = app.metadataCache.getFileCache(file);
  return (cache && cache.frontmatter) || {};
}

// Есть ли в заметке что-то кроме frontmatter — иначе спрашивать не о чем.
function hasText(note) {
  return !!note.replace(/^---\n[\s\S]*?\n---\n?/, "").trim();
}

// ---------- Сервер на пульте ----------
// Кнопка «Обновить сервер» забирает JSON со своего сервиса статистики (stats_url; lifeos/stats-server) и пишет заметки
// в server/: сводку (её встраивает Home.md) и по заметке на приложение. Каждое устройство пишет свою копию, а
// server/ в sync_skip: один писатель на файл, как везде, и телефону не нужен Мак.
const SERVER_DIR = "server";
const SERVER_BUTTON = "↻ Обновить сервер";
const SPARK = "▁▂▃▄▅▆▇█";

const gb = (n) => (n / 1024 ** 3).toFixed(1);
const pct = (part, whole) => whole ? Math.round(part / whole * 100) : 0;
const when = (ts) => ts ? moment.unix(ts).format("DD.MM HH:mm") : "—";
const trend = (cur, prev) => prev == null ? String(cur) : cur + " (было " + prev + ")";
const dayLabels = (n) => Array.from({ length: n }, (_, i) => moment().subtract(n - 1 - i, "days").format("DD.MM"));

function ago(ts) {
  if (!ts) return "—";
  const s = Date.now() / 1000 - ts;
  if (s < 3600) return Math.max(1, Math.floor(s / 60)) + " мин назад";
  if (s < 86400) return Math.floor(s / 3600) + " ч назад";
  return Math.floor(s / 86400) + " дн. назад";
}

function spark(vals) {
  if (!vals || !vals.length) return "";
  const top = Math.max(...vals);
  return vals.map((v) => SPARK[top ? Math.min(SPARK.length - 1, Math.round(v / top * (SPARK.length - 1))) : 0]).join("");
}

// Таблица Markdown; «|» внутри ячеек экранируется — так же работают и [[ссылка\|подпись]].
function mdTable(head, rows) {
  const cell = (c) => String(c == null ? "—" : c).replace(/\|/g, "\\|");
  return ["| " + head.join(" | ") + " |", "|" + head.map(() => "---|").join("")]
    .concat(rows.map((r) => "| " + r.map(cell).join(" | ") + " |")).join("\n");
}

// Ряд по дням — новые сверху: сегодняшний день интереснее двухнедельной давности.
function dayRows(n, cols) {
  return dayLabels(n).map((d, i) => [d].concat(cols.map((c) => (c || [])[i] ?? 0))).reverse();
}

// Путь внутри ответа статистики: «a.b.c»; «.» или пусто — сам объект.
const dig = (o, path) => !path || path === "." ? o : path.split(".").reduce((x, k) => (x == null ? x : x[k]), o);
const isWindow = (v) => !!v && typeof v === "object" && !Array.isArray(v) && "d7" in v;   // {d1, d7, prev7, d30[, days]}
const WINDOW_KEYS = ["d1", "d7", "prev7", "d30", "days"];
const lab = (key) => CFG.labels[key] || key;

// Ряд по дням для строки приложения: «days.поле» — поле из массива объектов, иначе массив чисел по пути или days окна.
function rowDays(app, row) {
  if (row.days) {
    const [head, ...rest] = row.days.split(".");
    if (Array.isArray(app[head]) && rest.length) return app[head].map((d) => dig(d, rest.join(".")) ?? 0);
    const v = dig(app, row.days);
    return Array.isArray(v) ? v : [];
  }
  const w = dig(app, row.win);
  return w && Array.isArray(w.days) ? w.days : [];
}

// Приложения из конфига, у которых в ответе есть данные: [{ app, data, rows: [{ label, w, days }] }].
function appRows(st, cfg) {
  return (cfg || CFG).apps.map((app) => {
    const data = st[app.id];
    const rows = !data ? [] : app.rows.map((r) => ({ label: r.label, w: dig(data, r.win), days: rowDays(data, r) })).filter((r) => isWindow(r.w));
    return { app, data, rows };
  });
}

// Значение поля словами: отметка времени — «N назад» для last, иначе дата; да/нет — словом.
function fieldText(key, v) {
  if (v == null || v === "") return "—";
  if (typeof v === "boolean") return v ? "да" : "нет";
  if (typeof v === "number" && v > 1e9 && v < 4e9) return /last$/.test(key) ? ago(v) : moment.unix(v).format("DD.MM.YY");
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v)) return moment(v.slice(0, 10)).format("DD.MM.YY");
  return String(v);
}
const windowText = (w) => "сутки " + (w.d1 ?? "—") + " · 7 дн. " + trend(w.d7 ?? 0, w.prev7) + " · 30 дн. " + (w.d30 ?? "—");

// Всё остальное в разделе, чего нет в рядах: числа и строки — строками списка, окна — строкой с окнами, массивы — таблицами.
// Подписи — из server_labels; без подписи остаётся имя поля. -> { lines, tables }.
function describe(obj, skip, indent) {
  const lines = [], tables = [], pre = indent || "";
  for (const [k, v] of Object.entries(obj || {})) {
    if (skip.includes(k)) continue;
    if (Array.isArray(v)) {
      if (!v.length) continue;
      if (v.every((x) => typeof x === "number")) continue;                       // ряды по дням — в таблице «По дням»
      if (Array.isArray(v[0])) tables.push("", "### " + lab(k), mdTable(["что", "сколько"], v.map(([name, n]) => [lab(String(name)), n])));
      else if (typeof v[0] === "object") {
        const keys = Object.keys(v[0]);
        tables.push("", "### " + lab(k), mdTable(keys.map(lab), v.slice(0, 60).map((x) => keys.map((c) => fieldText(c, x[c])))));
      }
    } else if (isWindow(v)) lines.push(pre + "- " + lab(k) + ": " + windowText(v));
    else if (v && typeof v === "object") continue;
    else lines.push(pre + "- " + lab(k) + ": " + fieldText(k, v));
  }
  return { lines, tables };
}

function serverAlerts(st) {
  // сервис отдаёт жизненные показатели — тревоги те же, что на виджете и странице «Система»
  if (st.health && st.health.items) return st.health.items.filter((i) => i.status === "warn" || i.status === "bad").map((i) => i.title + ": " + i.text);
  const out = [];
  for (const [n, u] of Object.entries(st.units || {})) {
    if (u.state !== "active" && !CFG.quietUnits.includes(n)) out.push(n + ": " + u.state + "/" + u.sub);
  }
  const h = st.host;
  if (h && h.disk_free / h.disk_total < 0.15) out.push("диск: свободно " + gb(h.disk_free) + " ГБ");
  if (h && h.mem_avail / h.mem_total < 0.10) out.push("память: свободно " + gb(h.mem_avail) + " ГБ");
  for (const [d, v] of Object.entries(st.certs || {})) {
    if (typeof v !== "number") out.push("сертификат " + d + ": " + v);
    else if (v < 14) out.push("сертификат " + d + ": " + v + " дн.");
  }
  for (const [path, text] of CFG.alerts) { const v = dig(st, path); if (v) out.push(text + " " + v); }   // свои тревоги — server_alerts
  for (const [n, e] of Object.entries(st.errors || {})) out.push("сбор " + n + ": " + e);
  return out;
}

const NOTE_HEAD = "> Пишет плагин «Обсерватория» по кнопке «" + SERVER_BUTTON.slice(2) + "» — прямо с сервера, Мак не нужен. "
  + "Не править: перезапишется.";
const BUTTON_BLOCK = "```lifeos-server\n```";

// Сайт: окна по дням. Поиск сдвинут на задержку Вебмастера — иначе последние дни всегда выглядят провалом.
const WEBMASTER_LAG = 4;
function siteWindows(site, todayIso) {
  const byDay = {};
  for (const d of site.days || []) byDay[d.d] = d;
  const t = new Date((todayIso || isoDay(new Date())) + "T12:00:00");
  const day = (back) => isoDay(new Date(t.getTime() - back * 86400e3));
  const sum = (key, from, n) => { let x = 0; for (let i = from; i < from + n; i++) x += (byDay[day(i)] || {})[key] || 0; return x; };
  const avg = (key, from, n) => {
    let x = 0, c = 0;
    for (let i = from; i < from + n; i++) { const v = (byDay[day(i)] || {})[key]; if (v) { x += v; c++; } }
    return c ? x / c : null;
  };
  const series = (key, from, n) => Array.from({ length: n }, (_, i) => (byDay[day(from + n - 1 - i)] || {})[key] || 0);
  const L = WEBMASTER_LAG;
  return {
    visits: { d1: sum("visits", 0, 1), d7: sum("visits", 0, 7), prev7: sum("visits", 7, 7), d30: sum("visits", 0, 30) },
    organic: { d7: sum("organic", 0, 7), prev7: sum("organic", 7, 7), d30: sum("organic", 0, 30) },
    // посетители — уникальные, суммой по дням не считаются: итоги за окно даёт сервер (Метрика без измерений)
    users: site.users || { d1: null, d7: null, d30: null },
    shows: { d7: sum("shows", L, 7), prev7: sum("shows", L + 7, 7), d30: sum("shows", L, 30) },
    clicks: { d7: sum("clicks", L, 7), prev7: sum("clicks", L + 7, 7), d30: sum("clicks", L, 30) },
    position: { d7: avg("position", L, 7), prev7: avg("position", L + 7, 7) },
    searchTo: day(L),
    visitsDays: (n) => series("visits", 0, n),
    showsDays: (n) => series("shows", L, n),
    table: (n) => Array.from({ length: n }, (_, i) => Object.assign({ d: day(i) }, byDay[day(i)] || {})),
  };
}

// st — ответ /stats. -> { имя заметки: текст }.
function serverNotes(st) {
  const h = st.host;
  const notes = {};
  const apps = appRows(st);

  // Сводка: встроена в Home.md, поэтому без кнопки (кнопка — в самом Home.md, над встраиванием).
  const al = serverAlerts(st);
  const base = [NOTE_HEAD, "",
    "**" + CFG.serverTitle + "** · данные на " + when(st.collected)
      + (h ? " · нагрузка " + h.load[0] + " на " + h.cpus + " ядр. · память " + pct(h.mem_total - h.mem_avail, h.mem_total)
        + "% · диск " + pct(h.disk_total - h.disk_free, h.disk_total) + "%" : "")
      + " · [[" + SERVER_DIR + "/Машина|машина]]", ""];
  if (al.length) base.push("> [!warning] Проверить", ...al.map((a) => "> - " + a), "");
  else base.push("Всё работает.", "");
  const rows = [];
  const link = (n, t) => "[[" + SERVER_DIR + "/" + n + "|" + t + "]]";
  for (const { app, data, rows: rr } of apps) {
    if (!data || !rr.length) rows.push([link(app.note, app.title), "нет данных", "", "", ""]);
    for (const r of rr) rows.push([link(app.note, app.title) + " · " + r.label, r.w.d1 ?? "—", trend(r.w.d7 ?? 0, r.w.prev7), r.w.d30 ?? "—", spark(r.days)]);
  }
  if (st.site) {
    const w = siteWindows(st.site);
    rows.push([link("Сайт", "Сайт") + " · визиты", w.visits.d1, trend(w.visits.d7, w.visits.prev7), w.visits.d30, spark(w.visitsDays(14))]);
  }
  base.push(mdTable(["что", "сутки", "7 дн.", "30 дн.", "14 дн."], rows));
  notes["Сервер"] = base.join("\n") + "\n";

  const top = (name, sub) => [NOTE_HEAD, "", "**" + name + "**" + (sub ? " — " + sub : "") + " · данные на " + when(st.collected)
    + " · ← [[" + SERVER_DIR + "/Сервер|сервер]]", "", BUTTON_BLOCK, ""];

  // Приложения — разделы ответа, названные в apps: ряды из конфига, остальное поле за полем, как пришло.
  for (const { app, data, rows: rr } of apps) {
    const N = top(app.title, app.addr);
    if (!data) N.push("Нет данных: " + ((st.errors || {})[app.id] || "раздел не собрался"));
    else {
      const tables = [];
      const usedTop = ["days"].concat(app.rows.filter((r) => r.win !== ".").map((r) => r.win.split(".")[0]));
      app.rows.forEach((spec, n) => {
        const w = dig(data, spec.win);
        if (!isWindow(w)) return;
        N.push("- " + spec.label + ": " + windowText(w));
        if (spec.win !== ".") {            // у окна бывают свои поля и таблицы — сразу под ним
          const d = describe(w, WINDOW_KEYS, "  ");
          N.push(...d.lines); tables.push(...d.tables);
        }
      });
      const rest = describe(data, usedTop.concat(isWindow(data) ? WINDOW_KEYS : []));
      N.push(...rest.lines, ...tables, ...rest.tables);
      // По дням: массив объектов с датой — таблицей как есть; иначе ряды из конфига и соседние числовые ряды раздела.
      if (Array.isArray(data.days) && data.days.length && typeof data.days[0] === "object") {
        const keys = Object.keys(data.days[0]);
        N.push("", "### По дням", mdTable(keys.map((k) => k === "d" ? "день" : lab(k)),
          data.days.map((d) => keys.map((k) => k === "d" ? moment(d.d).format("DD.MM") : d[k] ?? 0)).reverse()));
      } else {
        const cols = rr.map((r) => [r.label, r.days]);
        for (const [k, v] of Object.entries(data)) {
          if (k !== "days" && Array.isArray(v) && v.length && v.every((x) => typeof x === "number")) cols.push([lab(k), v]);
        }
        const n = Math.max(0, ...cols.map((c) => c[1].length));
        if (n) N.push("", "### По дням", mdTable(["день"].concat(cols.map((c) => c[0])), dayRows(n, cols.map((c) => c[1]))));
      }
    }
    notes[app.note] = N.join("\n") + "\n";
  }

  // Сайт
  const S = top("Сайт", CFG.siteHost);
  const site = st.site;
  if (!site) S.push("Нет данных: " + ((st.errors || {}).site || "раздел не собрался"));
  else {
    const w = siteWindows(site);
    const f1 = (v) => v == null ? "—" : v.toFixed(1);
    S.push("- визиты: сутки " + w.visits.d1 + " · 7 дн. " + trend(w.visits.d7, w.visits.prev7) + " · 30 дн. " + w.visits.d30
        + " · посетителей: сутки " + (w.users.d1 ?? "—") + " · 7 дн. " + (w.users.d7 ?? "—") + " · 30 дн. " + (w.users.d30 ?? "—"),
      "- из поиска: 7 дн. " + trend(w.organic.d7, w.organic.prev7) + " · 30 дн. " + w.organic.d30,
      "- поиск, 7 дн. по " + shortDate(w.searchTo) + " (Вебмастер отстаёт на " + WEBMASTER_LAG + " дня): показы "
        + trend(w.shows.d7, w.shows.prev7) + " · клики " + trend(w.clicks.d7, w.clicks.prev7)
        + " · ср. позиция " + f1(w.position.d7) + (w.position.prev7 != null ? " (было " + f1(w.position.prev7) + ")" : ""),
      "- 30 дн.: показы " + w.shows.d30 + " · клики " + w.clicks.d30 + " · CTR " + (w.shows.d30 ? (w.clicks.d30 / w.shows.d30 * 100).toFixed(1) + "%" : "—"),
      "- данные Яндекса на " + when(site.fetched) + (Object.keys(site.errors || {}).length ? " · не ответили: " + Object.keys(site.errors).join(", ") : ""),
      "", "### Запросы (30 дн.)",
      (site.queries || []).length ? mdTable(["запрос", "показы", "клики", "позиция"],
        site.queries.map((q) => [q.text, Math.round(q.total_shows || 0), Math.round(q.total_clicks || 0), f1(q.avg_show_position)])) : "—",
      "", "### Страницы входа (30 дн.)",
      (site.pages || []).length ? mdTable(["страница", "визиты", "отказы", "время"],
        site.pages.map((pg) => [pg.url, Math.round(pg.visits), pg.bounce + "%", Math.floor(pg.duration / 60) + ":" + pad2(pg.duration % 60)])) : "—",
      "", "### Источники (30 дн.)",
      (site.sources || []).length ? mdTable(["источник", "визиты"], site.sources.map((x) => [x.name, Math.round(x.visits)])) : "—",
      "", "### По дням",
      mdTable(["день", "визиты", "из поиска", "показы", "клики", "позиция"],
        w.table(28).map((d) => [shortDate(d.d), d.visits || 0, d.organic || 0, d.shows == null ? "—" : d.shows, d.clicks == null ? "—" : d.clicks,
          d.position ? f1(d.position) : "—"])));
  }
  notes["Сайт"] = S.join("\n") + "\n";

  // Машина
  const M = top("Машина", CFG.serverAddr);
  if (st.health && st.health.items) {
    const mark = { ok: "✓", warn: "!", bad: "✗", off: "·" };
    M.push("### Жизненные показатели · " + healthSummary(st.health) + " · проверено " + when(st.health.at), "",
      mdTable(["", "что", "состояние"], st.health.items.map((i) => [mark[i.status] || i.status, i.title, i.text])), "");
  }
  if (h) {
    M.push("- " + h.name + " · работает " + Math.floor(h.uptime_s / 86400) + " дн.",
      "- нагрузка " + h.load.join(" / ") + " на " + h.cpus + " ядр.",
      "- память " + gb(h.mem_total - h.mem_avail) + " из " + gb(h.mem_total) + " ГБ"
        + (h.swap_total ? " · swap " + gb(h.swap_total - h.swap_free) + " из " + gb(h.swap_total) + " ГБ" : ""),
      "- диск " + gb(h.disk_total - h.disk_free) + " из " + gb(h.disk_total) + " ГБ, свободно " + gb(h.disk_free) + " ГБ");
  } else M.push("Нет данных о машине: " + ((st.errors || {}).host || "раздел не собрался"));
  if (st.units) {
    M.push("", "### Сервисы", mdTable(["сервис", "состояние", "с", "перезапусков", "память, МБ"],
      Object.entries(st.units).map(([n, u]) => [n, (u.state === "active" ? "✓ " : "✗ ") + u.state + "/" + u.sub,
        u.since ? moment.unix(u.since).format("DD.MM HH:mm") : "—", u.restarts, u.mem ? Math.round(u.mem / 1024 ** 2) : "—"])));
  }
  if (st.certs) {
    M.push("", "### Сертификаты", mdTable(["домен", "осталось дней"], Object.entries(st.certs)
      .sort((a, b) => (typeof a[1] === "number" ? a[1] : -1) - (typeof b[1] === "number" ? b[1] : -1))));
  }
  const errs = Object.entries(st.errors || {});
  if (errs.length) M.push("", "### Не собралось", ...errs.map(([n, e]) => "- " + n + ": " + e));
  notes["Машина"] = M.join("\n") + "\n";
  return notes;
}

// ---------- Деньги: разбор заметки с деньгами (finance_note) ----------
// Цифры не копируются никуда: таблицы читаются из заметки в момент отрисовки, по заголовкам разделов. Нет
// раздела — пустое поле, виджет скажет «нет в заметке». Имена людей и «что внутри» категорий не берутся.
const MONTHS_NOM = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];
const MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const WEEKDAYS = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];

function parseNum(c) {
  const m = String(c == null ? "" : c).replace(/[  ]/g, " ").match(/([−-])?\s*(\d[\d ]*)(?:,(\d+))?/);
  if (!m) return null;
  const v = Number(m[2].replace(/ /g, "") + (m[3] ? "." + m[3] : ""));
  return m[1] ? -v : v;
}

function parseFinance(text, source) {
  const sections = [];
  let cur = { head: "", lines: [] };
  for (const l of text.split("\n")) {
    const m = l.match(/^#{1,4}\s+(.*)$/);
    if (m) { sections.push(cur); cur = { head: m[1].trim(), lines: [] }; } else cur.lines.push(l);
  }
  sections.push(cur);
  const sec = (re) => sections.find((s) => re.test(s.head));
  // строки таблиц раздела без шапки и разделителя; ** снимаются
  const rows = (s) => (s ? s.lines : []).filter((l) => /^\s*\|/.test(l) && !/^\s*\|[\s:|-]+\|\s*$/.test(l))
    .map((l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.replace(/\*\*/g, "").trim())).slice(1);
  const isTotal = (r) => /итого/i.test(r[0]);

  const title = sections.find((s) => /^Расходы с/.test(s.head));
  const since = title ? (title.head.match(/\d{2}\.\d{2}\.\d{4}/) || [null])[0] : null;
  const year = since ? Number(since.slice(6)) : new Date().getFullYear();
  const sinceMonth = since ? Number(since.slice(3, 5)) : 1;
  const fin = { source, since };

  const fact = sec(/^Факт на/);
  if (fact) {
    const r = rows(fact);
    fin.asOf = (fact.head.match(/\d{2}\.\d{2}/) || [null])[0];
    fin.accounts = r.filter((x) => !isTotal(x)).map((x) => ({ name: x[0], amount: parseNum(x[1]) }));
    const t = r.find(isTotal);
    fin.total = t ? parseNum(t[1]) : fin.accounts.reduce((s, a) => s + (a.amount || 0), 0);
  }
  const spend = sec(/^Траты/);
  if (spend) {
    fin.spendTotal = parseNum(spend.head);
    fin.categories = rows(spend).map((x) => ({ name: x[0], sum: parseNum(x[1]), ops: parseNum(x[2]) })).filter((c) => c.sum != null);
  }
  const fixed = sec(/^Постоянные расходы/);
  if (fixed) {
    const r = rows(fixed);
    fin.fixed = r.filter((x) => !isTotal(x)).map((x) => ({ name: x[0].replace(/\s*\(.*\)\s*$/, ""), amount: parseNum(x[1]) }));
    const t = r.find(isTotal);
    fin.fixedTotal = t ? parseNum(t[1]) : fin.fixed.reduce((s, a) => s + (a.amount || 0), 0);
  }
  const oneoff = sec(/^Разовые/);
  if (oneoff) {
    fin.oneoff = rows(oneoff).map((x) => {
      const d = x[0].match(/^(\d{2})\.(\d{2})$/);
      const mm = d ? Number(d[2]) : 0;
      return { when: x[0], what: x[1], amount: parseNum(x[2]),
        date: d ? (mm < sinceMonth ? year + 1 : year) + "-" + d[2] + "-" + d[1] : null };
    });
  }
  const months = sec(/^По месяцам/);
  if (months) {
    fin.months = rows(months).map((x) => ({ name: x[0].toLowerCase(), out: parseNum(x[1]), left: parseNum(x[2]) }))
      .filter((m) => MONTHS_NOM.includes(m.name) && m.out != null);
    const start = months.lines.find((l) => /^Старт/.test(l.trim()));
    fin.start = start ? parseNum(start.replace(/^.*?—/, "")) : fin.total;
  }
  return fin;
}

// Остаток по месяцам при «perMonth в месяц на всё» плюс разовые из плана. Разовые = «уходит» − самый малый
// месяц плана: в заметке октябрь = 60 000 + 75 000 + 5 000 + 2 500, а май — одни 60 000.
function runway(fin, perMonth) {
  if (!fin || !fin.months || !fin.months.length) return null;
  const base = Math.min(...fin.months.map((m) => m.out));
  let left = fin.start != null ? fin.start : fin.total;
  const rows = fin.months.map((m) => {
    const out = perMonth + (m.out - base);
    const before = left;
    left -= out;
    return { name: m.name, out, before, left };
  });
  const bad = rows.findIndex((r) => r.left < 0);
  let until = "на весь план";
  if (bad === 0) until = "меньше месяца";
  else if (bad > 0) {
    const r = rows[bad], frac = r.before / r.out;
    const gen = MONTHS_GEN[MONTHS_NOM.indexOf(r.name)];
    until = "до " + (frac < 0.34 ? "начала " : frac < 0.67 ? "середины " : "конца ") + gen;
  }
  return { base, rows, until, end: rows[rows.length - 1].left };
}

// ---------- Дашборд: Home.md — ```lifeos-dashboard```, finance/Обзор.md — ```lifeos-finance``` ----------
// Отрисовка — чистая функция: данные → DOM, действия — через act. Она не знает про app и vault, поэтому её же
// грузит прототип projects/life-os/prototype.html с выдуманными данными: он проверяет настоящий код, а не макет.
const SVGNS = "http://www.w3.org/2000/svg";

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  setAttrs(el, attrs);
  for (const c of kids.flat(3)) if (c != null && c !== false) el.append(c.nodeType ? c : String(c));
  return el;
}

function sv(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  setAttrs(el, attrs);
  for (const c of kids.flat(3)) if (c != null && c !== false) el.append(c.nodeType ? c : String(c));
  return el;
}

function setAttrs(el, attrs) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.setAttribute("class", v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
}

const isoDay = (d) => d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
const pad2 = (n) => String(n).padStart(2, "0");
const rub = (n) => n == null ? "—" : Math.round(n).toLocaleString("ru-RU").replace(/ /g, " ");
const kRub = (n) => n == null ? "—" : Math.abs(n) >= 10000 ? Math.round(n / 1000).toLocaleString("ru-RU") + " тыс." : rub(n);
const shortDate = (iso) => Number(iso.slice(8)) + " " + MONTHS_GEN[Number(iso.slice(5, 7)) - 1].slice(0, 3);
const plural = (n, one, few, many) => {
  const a = Math.abs(n) % 100, b = a % 10;
  return a > 10 && a < 20 ? many : b === 1 ? one : b > 1 && b < 5 ? few : many;
};

function card(title, opts, ...body) {
  const o = opts || {};
  return h("section", { class: "lod-card" + (o.wide ? " lod-wide" : "") },
    h("header", { class: "lod-card-head" },
      o.titleLink ? h("a", { class: "lod-kicker lod-kicker-link", href: "#", onclick: (e) => { e.preventDefault(); o.act.open(o.titleLink); } }, title)
        : h("span", { class: "lod-kicker" }, title),
      o.link ? h("a", { class: "lod-more", href: "#", onclick: (e) => { e.preventDefault(); o.act.open(o.link); } }, o.linkText || "подробнее →") : null,
      o.extra || null),
    ...body);
}

// Столбики: vals — числа, подписи под первым и последним; highlight — индекс, отмеченный акцентом.
function barChart(vals, opts) {
  const o = Object.assign({ w: 300, h: 64, gap: 3, highlight: vals.length - 1 }, opts);
  const max = Math.max(1, ...vals.map((v) => Math.abs(v)));
  const hasNeg = vals.some((v) => v < 0);
  const zero = hasNeg ? o.h * (Math.max(...vals, 0) / (Math.max(...vals, 0) - Math.min(...vals, 0) || 1)) : o.h;
  const bw = (o.w - o.gap * (vals.length - 1)) / vals.length;
  const scale = hasNeg ? o.h / ((Math.max(...vals, 0) - Math.min(...vals, 0)) || 1) : o.h / max;
  return sv("svg", { class: "lod-chart", viewBox: "0 0 " + o.w + " " + o.h, preserveAspectRatio: "none", role: "img",
      "aria-label": o.label || "" },
    vals.map((v, i) => {
      const hh = Math.max(v === 0 ? 1 : 2, Math.abs(v) * scale);
      const y = v >= 0 ? zero - hh : zero;
      return sv("rect", { x: i * (bw + o.gap), y, width: bw, height: hh, rx: 1.5,
        class: v < 0 ? "lod-neg" : i === o.highlight ? "lod-hi" : "lod-bar" },
        sv("title", {}, (o.titles ? o.titles[i] + ": " : "") + (o.fmt ? o.fmt(v) : v)));
    }),
    hasNeg ? sv("line", { x1: 0, x2: o.w, y1: zero, y2: zero, class: "lod-axis" }) : null);
}

function toggle(on, onChange, label) {
  const b = h("button", { class: "lod-switch", role: "switch", "aria-checked": on ? "true" : "false", "aria-label": label || "" },
    h("span", { class: "lod-knob" }));
  b.addEventListener("click", async (e) => {
    e.preventDefault();
    const next = b.getAttribute("aria-checked") !== "true";
    b.setAttribute("aria-checked", String(next));
    try { await onChange(next); } catch (err) { b.setAttribute("aria-checked", String(!next)); }
  });
  return b;
}

// Ползунок — свой, не input[type=range]: тема Obsidian стилизует тот по-своему и дважды сдвинула бегунок с дорожки.
// Дорожка, заливка и бегунок — обычные блоки; палец и мышь — pointer-события, клавиатура — стрелки, Home/End.
function slider(o) {
  const out = h("output", { class: "lod-num" }, o.fmt(o.value));
  const fill = h("span", { class: "lod-track-fill" });
  const knob = h("span", { class: "lod-thumb" });
  const track = h("span", { class: "lod-track", role: "slider", tabindex: "0", "aria-label": o.label,
    "aria-valuemin": o.min, "aria-valuemax": o.max }, h("span", { class: "lod-track-line" }), fill, knob);
  let v = o.value;
  const place = (x) => {
    const p = (x - o.min) / (o.max - o.min) * 100;
    knob.style.left = p + "%";
    fill.style.width = p + "%";
    track.setAttribute("aria-valuenow", x);
    track.setAttribute("aria-valuetext", o.fmt(x));
  };
  const set = (x) => {
    x = Math.min(o.max, Math.max(o.min, Math.round((x - o.min) / o.step) * o.step + o.min));
    place(x);
    if (x === v) return;
    v = x;
    out.textContent = o.fmt(x);
    o.onInput(x);
  };
  const at = (clientX) => { const r = track.getBoundingClientRect(); return o.min + (clientX - r.left) / r.width * (o.max - o.min); };
  track.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    e.stopPropagation();          // жест не должен уйти в свайп боковой панели Obsidian на телефоне
    track.focus();
    track.classList.add("is-drag");
    try { track.setPointerCapture(e.pointerId); } catch (err) { /* нет захвата — тянется и так */ }
    set(at(e.clientX));
    const move = (ev) => set(at(ev.clientX));
    const up = () => {
      track.classList.remove("is-drag");
      track.removeEventListener("pointermove", move);
      track.removeEventListener("pointerup", up);
      track.removeEventListener("pointercancel", up);
    };
    track.addEventListener("pointermove", move);
    track.addEventListener("pointerup", up);
    track.addEventListener("pointercancel", up);
  });
  track.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
    if (d) set(v + d * o.step);
    else if (e.key === "Home") set(o.min);
    else if (e.key === "End") set(o.max);
    else return;
    e.preventDefault();
  });
  place(v);
  return h("div", { class: "lod-slider" }, h("span", { class: "lod-slider-top" }, h("span", { class: "lod-sub" }, o.label), out), track);
}

// «↻ обновить» — забрать свежий снимок: kind "server" (одна кнопка в «Сервере», «Сайте» и «Приложениях») или
// "deepseek" (баланс). Кнопка без обводки и фона: в покое — сколько прошло с обновления и ↻ справа («5 мин ↻»), пока
// идёт — только спиннер (этап — в подсказке), готово — снова покой со свежим временем; ошибка — красной строкой на месте
// кнопки, нажатие повторяет (Автор, 13.11). Действие зовётся с progress(text) и при неудаче
// бросает. Состояние хранится по виду, а не в кнопке: пульт перерисовывается посреди обновления, и новая кнопка
// берёт его отсюда; все кнопки одного вида показывают одно.
const REFRESH = { server: { state: "idle" }, deepseek: { state: "idle" } };
const refreshButtons = new Set();
function since(ts) {                                     // сколько прошло — коротко, без «назад»: «5 мин», «2 ч», «3 дн»
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "<1 мин";
  if (s < 3600) return Math.floor(s / 60) + " мин";
  if (s < 86400) return Math.floor(s / 3600) + " ч";
  return Math.floor(s / 86400) + " дн";
}
function paintRefresh(b) {
  const s = REFRESH[b.lodKind];
  const busy = s.state === "busy";
  b.disabled = busy;
  b.className = "lod-refresh" + (s.state === "idle" || s.state === "done" ? "" : " is-" + s.state);
  const icon = h("span", { class: "lod-refresh-i", "aria-hidden": "true" }, "↻");
  b.replaceChildren(...(busy ? [h("span", { class: "lod-spin", "aria-hidden": "true" })]
    : s.state === "error" ? [h("span", { class: "lod-refresh-t" }, s.text), icon]
    : [...(b.lodAt ? [h("span", { class: "lod-refresh-t" }, since(b.lodAt))] : []), icon]));
  const when = b.lodAt ? "обновлено " + ago(b.lodAt) : "";
  b.title = busy ? s.full || s.text : s.state === "error" ? s.full + " — нажмите, чтобы повторить" : (when ? when + " · " : "") + "обновить";
  b.setAttribute("aria-label", busy ? s.text || "обновляю…" : s.state === "error" ? s.text : (when ? when + ", " : "") + "обновить");
  b.setAttribute("aria-busy", String(busy));
}
let refreshTick = 0;                                     // раз в минуту — перерисовать возраст на кнопках в покое
function tickRefresh() {
  if (refreshTick) return;
  refreshTick = setInterval(() => {
    for (const b of [...refreshButtons]) {
      if (!b.isConnected) { if (Date.now() - b.lodBorn > 2000) refreshButtons.delete(b); continue; }
      if (REFRESH[b.lodKind].state === "idle") paintRefresh(b);
    }
    if (!refreshButtons.size) { clearInterval(refreshTick); refreshTick = 0; }
  }, 60000);
}
function setRefresh(kind, state, text = "") {
  const short = text.length > 48 ? text.slice(0, 47) + "…" : text;
  REFRESH[kind] = { state, text: short, full: text };
  for (const b of [...refreshButtons]) {
    if (!b.isConnected && Date.now() - b.lodBorn > 2000) { refreshButtons.delete(b); continue; }   // ушла с экрана
    if (b.lodKind === kind) paintRefresh(b);
  }
}
// at — когда собраны данные карточки (секунды): кнопка в покое показывает их возраст вместо слова (Автор, 05.11)
function refreshButton(act, kind = "server", at = 0) {
  const run = kind === "deepseek" ? act.refreshDeepseek : act.refreshServer;
  const b = h("button", { class: "lod-refresh", type: "button", onclick: async () => {
    if (REFRESH[kind].state === "busy") return;
    setRefresh(kind, "busy", kind === "deepseek" ? "запрашиваю DeepSeek…" : "запрашиваю сервер…");
    try {
      await run((text) => setRefresh(kind, "busy", text));
      // данные уже перерисованы, у новых кнопок свежее время; у тех, что остались на экране, — «только что»
      for (const x of refreshButtons) if (x.lodKind === kind) x.lodAt = Math.max(x.lodAt || 0, Date.now() / 1000);
      setRefresh(kind, "idle");
    } catch (e) { setRefresh(kind, "error", String((e && e.message) || e)); }
  } });
  b.lodKind = kind;
  b.lodAt = at;
  b.lodBorn = Date.now();
  refreshButtons.add(b);
  paintRefresh(b);
  tickRefresh();
  return b;
}

function tabs(items, active, onPick) {
  const wrap = h("div", { class: "lod-tabs", role: "tablist" });
  items.forEach(([key, text]) => {
    const b = h("button", { class: "lod-tab", role: "tab", "aria-selected": key === active ? "true" : "false" }, text);
    b.addEventListener("click", () => {
      wrap.querySelectorAll(".lod-tab").forEach((x) => x.setAttribute("aria-selected", "false"));
      b.setAttribute("aria-selected", "true");
      onPick(key);
    });
    wrap.append(b);
  });
  return wrap;
}

function linkTo(act, path, text, cls) {
  return h("a", { class: cls || "lod-link", href: "#", onclick: (e) => { e.preventDefault(); act.open(path); } }, text);
}

// Текст задачи для показа: без маркеров Tasks и тегов — они уходят в мету строки; `код`, **жирное** и [[ссылки]] —
// просто текстом.
const taskText = (t) => t.text.replace(/`([^`]*)`/g, "$1").replace(/\[\[(?:[^\]|]*\|)?([^\]]*)\]\]/g, "$1")
  .replace(/\*\*([^*]*)\*\*/g, "$1").replace(/[⏫🔼🔽⏬🔺]|📅\s*\d{4}-\d{2}-\d{2}|✅\s*\d{4}-\d{2}-\d{2}|#[\wЀ-ӿ-]+/gu, "").replace(/\s+/g, " ").trim();

function taskRow(t, data, act) {
  const overdue = t.open && t.due && t.due < data.today;
  const meta = [t.time ? h("span", { class: "lod-time" }, t.time + (t.end ? "–" + t.end : "")) : null,
    t.due ? h("span", { class: overdue ? "lod-due lod-late" : "lod-due" }, "срок " + (t.due === data.today ? "сегодня" : shortDate(t.due))) : null,
    ...(t.tags || []).map((g) => h("span", { class: "lod-tag" }, g))];
  const row = h("li", { class: "lod-task" + (t.open ? "" : " is-done") + (t.time ? " has-time" : "") },
    toggle(!t.open, async (on) => { row.classList.toggle("is-done", on); await act.toggleTask(t, on); }, taskText(t)),
    h("div", { class: "lod-task-body" },
      h("a", { class: "lod-task-text", href: "#", onclick: (e) => { e.preventDefault(); act.openTask ? act.openTask(t) : act.open(t.path); } }, taskText(t)),
      h("div", { class: "lod-task-meta" }, meta)));
  return row;
}

// Задачи (решение владельца 10.11): «Сегодня» — только запланированные на сегодня (⏳): со временем — по времени, без —
// по приоритету, выполненные — вниз. Срок 📅 сегодня или прошёл, а на сегодня не запланировано — отдельная вкладка
// «Срок»: оттуда задачу ставят на день в её карточке. Перетаскивания нет.
function tasksCard(data, act) {
  const weekEnd = isoDay(new Date(Date.now() + 7 * 86400e3));
  const all = data.tasks.filter((t) => t.open || t.done);
  const open = all.filter((t) => t.open);
  const when = (t) => t.day || t.due;
  const groups = {
    today: all.filter((t) => t.day === data.today && (t.open || t.done_date === data.today)).sort(dayOrder),
    due: open.filter((t) => t.due && t.due <= data.today && t.day !== data.today),
    week: open.filter((t) => when(t) && when(t) <= weekEnd),
    top: open.filter((t) => !when(t) && t.priority === "high"),
  };
  const list = h("ul", { class: "lod-tasks" });
  // Внутри дня смежные задачи рядом: по первому тегу, потом по приоритету.
  const rank = { high: 0, medium: 1, null: 2, low: 3 };
  const byTag = (a, b) => ((a.tags[0] || "~").localeCompare(b.tags[0] || "~")) || (rank[a.priority] - rank[b.priority]);
  const draw = (key) => {
    const ts = key === "today" ? groups.today
      : groups[key].slice().sort((a, b) => (key === "due" ? (a.due || "9").localeCompare(b.due || "9") || (rank[a.priority] - rank[b.priority])
        : (when(a) || "9").localeCompare(when(b) || "9") || byTag(a, b)));
    if (!ts.length) return list.replaceChildren(h("li", { class: "lod-empty" }, key === "today" ? "На сегодня ничего не запланировано." : "Пусто."));
    if (key === "week") {                       // неделя — по дням: план виден как план, просроченное — сверху одной группой
      const rows = [];
      let last = null;
      for (const t of ts) {
        const g = when(t) < data.today ? "late" : when(t);
        if (g !== last) {
          const d = new Date(when(t) + "T12:00:00");
          rows.push(h("li", { class: "lod-day-head" + (g === "late" ? " lod-late" : g === data.today ? " is-today" : "") },
            g === "late" ? "просрочено" : (g === data.today ? "сегодня · " : "") + WEEKDAYS[d.getDay()] + ", " + d.getDate() + " " + MONTHS_GEN[d.getMonth()]));
          last = g;
        }
        rows.push(taskRow(t, data, act));
      }
      return list.replaceChildren(...rows);
    }
    list.replaceChildren(...ts.slice(0, 12).map((t) => taskRow(t, data, act)));
    if (ts.length > 12) list.append(h("li", { class: "lod-empty" }, "ещё " + (ts.length - 12) + " — ", linkTo(act, "tasks/backlog-view", "весь бэклог")));
  };
  const first = groups.today.length || !groups.due.length ? "today" : "due";
  draw(first);
  const openToday = groups.today.filter((t) => t.open).length;
  return card("Задачи", { link: "tasks/backlog-view", linkText: "бэклог →", act },
    tabs([["today", "Сегодня · " + openToday], ["due", "Срок · " + groups.due.length], ["week", "Неделя · " + groups.week.length],
      ["top", "Главное · " + groups.top.length]], first, draw),
    list);
}

// Календарь — навигация по дням: точка показывает, что в дне есть, клик открывает его дневную заметку (там — всё
// остальное). Списка дня под сеткой нет: он повторял виджет задач.
function calendarCard(data, act) {
  const now = new Date(data.today + "T12:00:00");
  const st = { y: now.getFullYear(), m: now.getMonth() };
  const title = h("span", { class: "lod-cal-title" });
  const grid = h("div", { class: "lod-cal-grid" });
  const info = (iso) => (data.days && data.days[iso]) || {};
  const summary = (x) => {
    const open = (x.due || []).filter((t) => t.open).length, done = (x.done || []).length;
    return [x.journal ? "дневная заметка" : "заметки нет", open ? "задач " + open : null, done ? "сделано " + done : null,
      (x.chats || []).length ? "чатов " + x.chats.length : null,
      ...(x.money || []).map((m) => m.title + " " + rub(m.amount) + " ₽")].filter(Boolean).join(" · ");
  };

  const draw = () => {
    title.textContent = MONTHS_NOM[st.m] + " " + st.y;
    const first = new Date(st.y, st.m, 1);
    const shift = (first.getDay() + 6) % 7;
    const cells = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"].map((w) => h("div", { class: "lod-cal-wd" }, w));
    const days = new Date(st.y, st.m + 1, 0).getDate();
    for (let i = 0; i < shift; i++) cells.push(h("div", { class: "lod-cal-cell is-blank" }));
    for (let d = 1; d <= days; d++) {
      const iso = st.y + "-" + pad2(st.m + 1) + "-" + pad2(d);
      const x = info(iso);
      const dots = [x.journal ? "journal" : null, (x.due || []).some((t) => t.open) ? "task" : (x.due || x.done || []).length ? "task is-done" : null,
        (x.chats || []).length ? "chat" : null, (x.money || []).length ? "money" : null].filter(Boolean);
      cells.push(h("button", { class: "lod-cal-cell" + (iso === data.today ? " is-today" : "") + (iso < data.today ? " is-past" : ""),
          title: summary(x), "aria-label": d + " " + MONTHS_GEN[st.m] + ": " + summary(x), onclick: () => act.openDay(iso) },
        h("span", { class: "lod-cal-n" }, d),
        h("span", { class: "lod-cal-dots" }, dots.map((k) => h("span", { class: "lod-dot lod-d-" + k })))));
    }
    grid.replaceChildren(...cells);
  };
  const step = (n) => { st.m += n; if (st.m < 0) { st.m = 11; st.y--; } if (st.m > 11) { st.m = 0; st.y++; } draw(); };
  const nav = h("span", { class: "lod-cal-nav" },
    h("button", { class: "lod-icon", "aria-label": "предыдущий месяц", onclick: () => step(-1) }, "‹"),
    h("button", { class: "lod-icon", "aria-label": "этот месяц", onclick: () => { st.y = now.getFullYear(); st.m = now.getMonth(); draw(); } }, "•"),
    h("button", { class: "lod-icon", "aria-label": "следующий месяц", onclick: () => step(1) }, "›"));
  draw();
  const body = h("div", { class: "lod-cal-body" }, grid,
    h("div", { class: "lod-legend" }, [["journal", "день"], ["task", "задачи"], ["chat", "чаты"], ["money", "деньги"]]
      .map(([k, t]) => h("span", {}, h("span", { class: "lod-dot lod-d-" + k }), t))));
  // На телефоне календарь свёрнут: заголовок — кнопка «развернуть», месяц и стрелки появляются вместе с сеткой.
  const narrow = typeof window !== "undefined" && window.matchMedia && window.matchMedia("(max-width: 900px)").matches;
  const c = card("Календарь", { extra: h("span", { class: "lod-cal-head" }, title, nav,
    h("button", { class: "lod-icon lod-fold", "aria-label": "свернуть или развернуть календарь" }, "⌄")) }, body);
  if (narrow) c.classList.add("is-folded");
  const fold = () => c.classList.toggle("is-folded");
  c.querySelector(".lod-fold").addEventListener("click", fold);
  c.querySelector(".lod-card-head .lod-kicker").addEventListener("click", fold);
  return c;
}

function runwayBlock(fin, act, compact) {
  const r0 = runway(fin, 0);
  if (!r0) return h("div", { class: "lod-empty" }, "В заметке нет плана по месяцам.");
  const chartBox = h("div", { class: "lod-chart-box" });
  const untilEl = h("div", { class: "lod-big-sub" });
  const labels = h("div", { class: "lod-chart-labels" });
  const draw = (per) => {
    const r = runway(fin, per);
    chartBox.replaceChildren(barChart(r.rows.map((x) => x.left), { h: compact ? 56 : 90, highlight: -1,
      titles: r.rows.map((x) => x.name), fmt: (v) => rub(v) + " ₽ на конец месяца", label: "остаток по месяцам" }));
    untilEl.replaceChildren(h("span", {}, "денег хватит "), h("b", { class: r.end < 0 ? "lod-late" : "" }, r.until),
      h("span", { class: "lod-sub" }, r.end < 0 ? " · к концу плана −" + kRub(-r.end) : " · к концу плана " + kRub(r.end)));
  };
  labels.append(...[fin.months[0], fin.months[fin.months.length - 1]].map((m) => h("span", {}, m.name.slice(0, 3))));
  const base = r0.base;
  draw(base);
  return h("div", { class: "lod-runway" }, untilEl, chartBox, labels,
    slider({ label: "в месяц на всё, без разовых", min: 30000, max: 150000, step: 2500, value: base,
      fmt: (v) => kRub(v) + (v === base ? " · как в плане" : ""), onInput: draw }));
}

function financeCard(data, act) {
  const fin = data.finance;
  if (!fin) return card("Деньги", {}, h("div", { class: "lod-empty" }, "Нет заметки с деньгами."));
  return card("Деньги", { link: (data.cfg || CFG).financeView || fin.source, act },
    h("div", { class: "lod-big" }, h("span", { class: "lod-num" }, rub(fin.total)), h("span", { class: "lod-unit" }, "₽")),
    h("div", { class: "lod-sub" }, "всё, что есть, на " + (fin.asOf || "—")
      + (fin.fixedTotal ? " · постоянные " + kRub(fin.fixedTotal) + " в месяц" : "")),
    runwayBlock(fin, act, true));
}

function activityCard(data, act) {
  const st = data.server;
  const head = { titleLink: "server/Сервер", act, extra: headExtra(st && st.collected, act) };
  if (!st) return card("Приложения", head, h("div", { class: "lod-empty" }, "Данных с сервера ещё нет — нажмите «обновить»."));
  // Одна строка на приложение (apps в lifeos.yaml): главные цифры его первых рядов за 7 дней со стрелкой к прошлой
  // неделе и линия первого ряда за 14 дней. Тап — страница приложения (server/<заметка>), там всё остальное.
  const apps = appRows(st, data.cfg).filter(({ data: d }) => d);
  if (!apps.length) return card("Приложения", head, h("div", { class: "lod-empty" }, "Приложения не названы: apps и app_<имя> в lifeos.yaml."));
  const arrow = (w) => w.prev7 == null || w.d7 === w.prev7 ? null
    : h("span", { class: "lod-delta" + (w.d7 > w.prev7 ? "" : " is-down") }, w.d7 > w.prev7 ? "↑" : "↓");
  return card("Приложения", head,
    h("div", { class: "lod-apps" }, apps.map(({ app, rows }) => {
      const note = SERVER_DIR + "/" + app.note;
      const go = (e) => { e.preventDefault(); act.open(note); };
      return h("a", { class: "lod-app", href: "#", onclick: go },
        h("span", { class: "lod-app-name" }, app.title),
        h("span", { class: "lod-app-nums" }, rows.length ? rows.slice(0, 2).map((r) => h("span", { class: "lod-app-num" },
          h("span", { class: "lod-num" }, r.w.d7 ?? "—"), arrow(r.w), h("span", { class: "lod-sub" }, " " + r.label)))
          : h("span", { class: "lod-sub" }, "нет рядов")),
        rows.length && rows[0].days.length ? sparkLine(rows[0].days.slice(-14)) : h("span"));
    })),
    h("div", { class: "lod-sub lod-note" }, "за 7 дней · стрелка — к прошлой неделе · линия — 14 дней"));
}

// Короткая линия ряда по дням — без подписей, высота от минимума до максимума ряда.
function sparkLine(vals) {
  const w = 90, hh = 22, max = Math.max(...vals), min = Math.min(...vals), span = max - min || 1;
  const pts = vals.map((v, i) => (vals.length > 1 ? i * w / (vals.length - 1) : w).toFixed(1) + "," + (hh - 2 - (v - min) / span * (hh - 4)).toFixed(1));
  return sv("svg", { class: "lod-spark", viewBox: "0 0 " + w + " " + hh, preserveAspectRatio: "none", role: "img", "aria-label": "по дням" },
    sv("polyline", { points: pts.join(" "), fill: "none", "stroke-width": "1.6", "vector-effect": "non-scaling-stroke" }));
}

function dayLabelsIso(n, today) {
  const t = new Date(today + "T12:00:00");
  return Array.from({ length: n }, (_, i) => isoDay(new Date(t.getTime() - (n - 1 - i) * 86400e3)));
}

// Сайт на пульте — только главные цифры за период (сегодня / вчера / неделя / месяц) и два графика; всё остальное —
// в server/Сайт.md (заголовок виджета). Сравнение — с таким же периодом до него.
const SITE_PERIODS = [["today", "Сегодня"], ["yesterday", "Вчера"], ["week", "Неделя"], ["month", "Месяц"]];


// Период по дням: from — сколько дней назад кончается, n — длина. Сутки — по фактической дате (Вебмастер их
// дополнит позже), неделя и месяц — поиск со сдвигом на его задержку, иначе конец всегда выглядит провалом.
function sitePeriod(site, todayIso, period) {
  const byDay = {};
  for (const d of site.days || []) byDay[d.d] = d;
  const t = new Date(todayIso + "T12:00:00");
  const day = (back) => isoDay(new Date(t.getTime() - back * 86400e3));
  const [from, n] = { today: [0, 1], yesterday: [1, 1], week: [0, 7], month: [0, 30] }[period];
  const lag = n > 1 ? WEBMASTER_LAG : 0;
  const sum = (key, f) => { let x = 0; for (let i = f; i < f + n; i++) x += (byDay[day(i)] || {})[key] || 0; return x; };
  const avg = (key, f) => {
    let x = 0, c = 0;
    for (let i = f; i < f + n; i++) { const v = (byDay[day(i)] || {})[key]; if (v) { x += v; c++; } }
    return c ? x / c : null;
  };
  const range = (f) => n === 1 ? shortDate(day(f)) : shortDate(day(f + n - 1)) + " – " + shortDate(day(f));
  // Прошлый период, которого нет в данных, — не ноль, а «сравнить не с чем»: стрелки не будет. Начало — своё у
  // каждой метрики: счётчик Метрики стоит с 5 сентября, а Вебмастер отдаёт честные нули и раньше.
  const first = (key) => { const d = (site.days || []).find((x) => x[key] != null); return d ? d.d : null; };
  const pair = (fn, key, f) => {
    const since = first(key);
    return [fn(key, f), since != null && day(f + 2 * n - 1) >= since ? fn(key, f + n) : null];
  };
  return {
    visits: pair(sum, "visits", from),
    organic: pair(sum, "organic", from),
    shows: pair(sum, "shows", from + lag),
    clicks: pair(sum, "clicks", from + lag),
    position: pair(avg, "position", from + lag),
    visitsRange: range(from), searchRange: range(from + lag),
  };
}

// возраст данных — на самой кнопке «↻ 7 мин назад»
function headExtra(ts, act, kind) {
  return h("span", { class: "lod-head-extra" }, refreshButton(act, kind, ts));
}

function siteCard(data, act) {
  const site = data.server && data.server.site;
  const head = { titleLink: "server/Сайт", act, extra: headExtra(site && site.fetched, act) };
  const links = h("div", { class: "lod-chips" }, (data.cfg || CFG).siteLinks.map(([t, u]) =>
    h("a", { class: "lod-chip is-ext", href: "#", onclick: (e) => { e.preventDefault(); act.open(u); } }, t)));
  if (!site) return card("Сайт", head, h("div", { class: "lod-empty" }, "Данных с Яндекса ещё нет — нажмите «обновить»."), links);
  const w = siteWindows(site, data.today);
  const delta = ([cur, prev], lowerBetter, digits) => {
    if (prev == null || cur == null) return null;
    const c = digits ? +cur.toFixed(digits) : cur, p = digits ? +prev.toFixed(digits) : prev;
    if (c === p) return null;
    const up = c > p, good = lowerBetter ? !up : up;
    return h("span", { class: "lod-delta" + (good ? "" : " is-down") }, (up ? "↑ " : "↓ ") + +Math.abs(c - p).toFixed(digits || 0));
  };
  const stat = (label, value, d) => h("div", { class: "lod-stat" }, h("span", { class: "lod-stat-val lod-num" }, value, d),
    h("span", { class: "lod-sub" }, label));
  const stats = h("div", { class: "lod-stats" });
  const note = h("div", { class: "lod-sub lod-note" });
  const draw = (period) => {
    const x = sitePeriod(site, data.today, period);
    stats.replaceChildren(
      stat("визиты", x.visits[0], delta(x.visits)),
      stat("из поиска", x.organic[0], delta(x.organic)),
      stat("показы", x.shows[0], delta(x.shows)),
      stat("клики", x.clicks[0], delta(x.clicks)),
      stat("позиция", x.position[0] == null ? "—" : x.position[0].toFixed(1), delta(x.position, true, 1)));
    note.textContent = "визиты — " + x.visitsRange + " · поиск — " + x.searchRange
      + (period === "week" || period === "month" ? " (Вебмастер отстаёт на " + WEBMASTER_LAG + " дня)" : " (Вебмастер дополнит позже)")
      + " · стрелка — к такому же периоду до него";
  };
  draw("week");
  return card("Сайт", head,
    tabs(SITE_PERIODS.map(([k, t]) => [k, t]), "week", draw),
    stats,
    h("div", { class: "lod-series" },
      h("div", { class: "lod-serie" }, h("div", { class: "lod-serie-top" }, h("span", {}, "визиты по дням"), h("span", { class: "lod-sub" }, "14 дн.")),
        barChart(w.visitsDays(14), { h: 34, titles: dayLabelsIso(14, data.today).map(shortDate) })),
      h("div", { class: "lod-serie" }, h("div", { class: "lod-serie-top" }, h("span", {}, "показы в поиске"), h("span", { class: "lod-sub" }, "по " + shortDate(w.searchTo))),
        barChart(w.showsDays(14), { h: 34 }))),
    note,
    links);
}

// Баланс DeepSeek — ответ /user/balance по ключу этого устройства, только по кнопке. Валют может быть несколько
// (USD и CNY): крупно первая, остальные строкой ниже.
const CURRENCY = { USD: "$", CNY: "¥" };
function deepseekCard(data, act) {
  const ds = data.deepseek;
  const head = { act, extra: headExtra(ds && ds.at, act, "deepseek") };
  if (!data.deepseekKey) return card("DeepSeek", { act }, h("div", { class: "lod-empty" }, "Не задан ключ DeepSeek в настройках «Обсерватории»."));
  if (!ds || !ds.infos || !ds.infos.length) return card("DeepSeek", head, h("div", { class: "lod-empty" }, "Ещё не обновлялся — нажмите «обновить»."));
  const money = (i, v) => (CURRENCY[i.currency] || i.currency + " ") + Number(v).toFixed(2);
  const [first, ...rest] = ds.infos;
  return card("DeepSeek", head,
    h("div", { class: "lod-big" }, h("span", { class: "lod-unit" }, CURRENCY[first.currency] || first.currency),
      h("span", { class: "lod-num" }, Number(first.total_balance).toFixed(2))),
    h("div", { class: "lod-sub" }, "пополнено " + money(first, first.topped_up_balance) + " · бонус " + money(first, first.granted_balance)
      + rest.map((i) => " · ещё " + money(i, i.total_balance)).join("")),
    ds.available ? null : h("div", { class: "lod-status is-bad" }, h("span", { class: "lod-status-dot" }), "денег не хватает на запросы"));
}

// Жизненные показатели (health в ответе статистики: сервис сам проверяет свой сервер и соседние машины). Статус —
// ok, warn, bad; off — выключено или спит, не тревога.
const HEALTH_WORD = { ok: "всё работает", warn: "внимание", bad: "сломано" };
// Общие группы — здесь; свои машины установки (другие серверы, машины клиентов) подписывает сам сервис: group_title.
const HEALTH_GROUPS = [["server", "Сервер"], ["units", "Службы"], ["certs", "Сертификаты"], ["data", "Данные"], ["mac", "Мак"]];
const healthSummary = (hl) => hl.problems
  ? hl.problems + " " + plural(hl.problems, "проблема", "проблемы", "проблем") : HEALTH_WORD[hl.status] || hl.status;

// Тап по виджету — страница жизненных показателей (server_page) в оболочке, в Obsidian — заметка о машине.
function openSystem(act, cfg) {
  if (cfg.serverPage && act.openPage) act.openPage(cfg.serverPage);
  else act.open(SERVER_DIR + "/Машина");
}

function serverCard(data, act) {
  const st = data.server, cfg = data.cfg || CFG;
  const refresh = refreshButton(act, "server", st && st.collected);
  if (!st) return card("Сервер", { titleLink: "server/Машина", act, extra: refresh }, h("div", { class: "lod-empty" }, "Ещё не обновлялся."));
  const hl = st.health;
  if (hl && hl.items) {   // сервис отдаёт жизненные показатели: виджет — только цвет, статус и счётчик; подробности — по тапу
    const go = (e) => { e.preventDefault(); openSystem(act, cfg); };
    const c = card("Сервер", { extra: refresh },
      h("a", { class: "lod-status lod-health is-" + hl.status, href: "#", onclick: go },
        h("span", { class: "lod-status-dot" }), h("span", {}, healthSummary(hl)),
        h("span", { class: "lod-sub lod-health-at" }, "проверено " + ago(hl.at)), h("span", { class: "lod-more" }, "→")));
    return c;
  }
  const units = Object.entries(st.units || {});
  const bad = units.filter(([n, u]) => u.state !== "active" && !cfg.quietUnits.includes(n));
  const certMin = Math.min(...Object.values(st.certs || {}).filter((v) => typeof v === "number"));
  const al = serverAlerts(st);
  const h1 = st.host;
  const meter = (label, part, whole) => h("div", { class: "lod-meter" },
    h("span", { class: "lod-sub" }, label), h("span", { class: "lod-meter-bar" }, h("span", { style: "width:" + pct(part, whole) + "%",
      class: pct(part, whole) > 85 ? "lod-neg" : "" })), h("span", { class: "lod-num" }, pct(part, whole) + "%"));
  return card("Сервер", { titleLink: "server/Машина", act, extra: refresh },
    h("div", { class: "lod-status" + (al.length ? " is-bad" : "") }, h("span", { class: "lod-status-dot" }),
      al.length ? al.length + " " + plural(al.length, "тревога", "тревоги", "тревог") : "всё работает"),
    al.length ? h("ul", { class: "lod-alerts" }, al.slice(0, 4).map((a) => h("li", {}, a))) : null,
    h1 ? h("div", { class: "lod-meters" }, meter("память", h1.mem_total - h1.mem_avail, h1.mem_total),
      meter("диск", h1.disk_total - h1.disk_free, h1.disk_total)) : null,
    h("div", { class: "lod-units" }, units.map(([n, u]) => h("span", { class: "lod-unit-dot" + (u.state === "active" ? "" : cfg.quietUnits.includes(n) ? " is-quiet" : " is-bad"), title: n + ": " + u.state }))),
    h("div", { class: "lod-sub" }, (units.length - bad.length) + " из " + units.length + " сервисов · сертификаты ещё " + (isFinite(certMin) ? certMin + " дн." : "—")),
    h("div", { class: "lod-chips" }, cfg.apps.map((a) => [SERVER_DIR + "/" + a.note, a.title])
      .concat(st.site || cfg.siteHost ? [[SERVER_DIR + "/Сайт", "Сайт"]] : [], [[SERVER_DIR + "/Машина", "Машина"]])
      .map(([p, t]) => linkTo(act, p, t, "lod-chip"))));
}

// Страница жизненных показателей (view: system): проблемы сверху, затем каждая группа — точка, что, состояние, с какого
// времени. Данные те же, что у виджета «Сервер»: в оболочке их приносит её опрос сервиса — свежие и без Мака.
function systemCard(data, act) {
  const st = data.server, hl = st && st.health, cfg = data.cfg || CFG;
  const refresh = refreshButton(act, "server", st && st.collected);
  if (!hl || !hl.items) return card("Система", { act, extra: refresh },
    h("div", { class: "lod-empty" }, "Сервис статистики не отдаёт жизненных показателей (health)."));
  const since = (t) => t ? moment.unix(t).format("DD.MM HH:mm") : "—";
  const row = (i) => h("li", { class: "lod-health-row is-" + i.status },
    h("span", { class: "lod-status-dot" }), h("span", { class: "lod-health-title" }, i.title),
    h("span", { class: "lod-sub" }, i.text + (i.status !== "ok" ? " · с " + since(i.since) : "")));
  const problems = hl.items.filter((i) => i.status === "warn" || i.status === "bad");
  const known = new Set(HEALTH_GROUPS.map(([g]) => g));
  const groups = HEALTH_GROUPS.concat([...new Set(hl.items.map((i) => i.group))].filter((g) => !known.has(g))
    .map((g) => [g, (hl.items.find((i) => i.group === g && i.group_title) || {}).group_title || g]));
  return card("Система", { act, extra: refresh },
    h("div", { class: "lod-status lod-health is-" + hl.status }, h("span", { class: "lod-status-dot" }),
      h("span", {}, healthSummary(hl)), h("span", { class: "lod-sub lod-health-at" }, "проверено " + ago(hl.at))),
    problems.length ? h("ul", { class: "lod-health-list lod-health-problems" }, problems.map(row)) : null,
    ...groups.map(([g, title]) => {
      const items = hl.items.filter((i) => i.group === g);
      if (!items.length) return null;
      const bad = items.filter((i) => i.status === "warn" || i.status === "bad").length;
      return h("details", { class: "lod-health-group", open: bad ? true : null },
        h("summary", {}, title, h("span", { class: "lod-sub" }, " · " + (bad ? bad + " из " + items.length + " с проблемой" : items.length + " в порядке"))),
        h("ul", { class: "lod-health-list" }, items.map(row)));
    }),
    h("div", { class: "lod-chips" }, [[SERVER_DIR + "/Машина", "Машина подробно"]].concat(cfg.apps.map((a) => [SERVER_DIR + "/" + a.note, a.title]))
      .map(([p, t]) => linkTo(act, p, t, "lod-chip"))));
}

function renderDashboard(el, data, act) {
  const d = new Date(data.today + "T12:00:00");
  const btn = (text, fn, cls) => h("button", { class: "lod-btn" + (cls ? " " + cls : ""), onclick: fn }, text);
  el.replaceChildren(h("div", { class: "lifeos-dash" },
    h("header", { class: "lod-head" },
      h("div", {},
        h("div", { class: "lod-kicker" }, "Обсерватория · " + WEEKDAYS[d.getDay()]),
        h("h1", { class: "lod-title" }, d.getDate() + " " + MONTHS_GEN[d.getMonth()])),
      h("div", { class: "lod-actions" },
        btn("Сегодня", () => act.openToday(), "lod-btn-main"),
        btn("Новый чат", () => act.newChat()),
        btn("Новая заметка", () => act.newNote()))),
    // Три колонки: сервер, сайт и DeepSeek / календарь и задачи / приложения и деньги. На узком экране — одна под другой.
    h("div", { class: "lod-cols" },
      // виджет сайта — только тому, у кого сайт есть: site_host в lifeos.yaml или данные о сайте в ответе статистики
      h("div", { class: "lod-col" }, serverCard(data, act),
        (data.cfg || CFG).siteHost || (data.server && data.server.site) ? siteCard(data, act) : null, deepseekCard(data, act)),
      h("div", { class: "lod-col" }, calendarCard(data, act), tasksCard(data, act)),
      h("div", { class: "lod-col" }, activityCard(data, act), financeCard(data, act)))));
}

function renderFinance(el, fin, act) {
  if (!fin) return el.replaceChildren(h("div", { class: "lifeos-dash" }, h("div", { class: "lod-empty" }, "Нет заметки с деньгами.")));
  const maxCat = Math.max(1, ...(fin.categories || []).map((c) => c.sum));
  const today = isoDay(new Date());
  el.replaceChildren(h("div", { class: "lifeos-dash lod-finance" },
    h("div", { class: "lod-grid" },
      card("Сейчас", { link: fin.source, linkText: "заметка →", act },
        h("div", { class: "lod-big" }, h("span", { class: "lod-num" }, rub(fin.total)), h("span", { class: "lod-unit" }, "₽")),
        h("div", { class: "lod-sub" }, "всё, что есть, на " + (fin.asOf || "—")),
        h("ul", { class: "lod-list" }, (fin.accounts || []).map((a) => h("li", {}, h("span", {}, a.name),
          h("span", { class: "lod-num" }, rub(a.amount)))))),
      card("Хватит ли", { wide: true }, runwayBlock(fin, act, false),
        h("div", { class: "lod-sub lod-note" }, "Остаток = старт − (в месяц + разовые из плана). Разовые — всё, что в плане сверх самого "
          + "скромного месяца. Ползунок меняет только вид: заметка не трогается.")),
      fin.categories ? card("Траты с " + (fin.since || "—").slice(0, 5), { wide: true },
        h("div", { class: "lod-sub" }, "по картам: " + rub(fin.spendTotal) + " ₽"),
        h("ul", { class: "lod-cats" }, fin.categories.map((c) => h("li", {},
          h("span", { class: "lod-cat-name" }, c.name),
          h("span", { class: "lod-cat-bar" }, h("span", { style: "width:" + Math.max(1, c.sum / maxCat * 100) + "%" })),
          h("span", { class: "lod-num" }, rub(c.sum)))))) : null,
      fin.fixed ? card("Постоянные в месяц", {},
        h("ul", { class: "lod-list" }, fin.fixed.map((a) => h("li", {}, h("span", {}, a.name), h("span", { class: "lod-num" }, rub(a.amount)))),
          h("li", { class: "is-total" }, h("span", {}, "итого"), h("span", { class: "lod-num" }, rub(fin.fixedTotal))))) : null,
      fin.oneoff ? card("Разовые", {},
        h("ul", { class: "lod-list" }, fin.oneoff.map((o) => h("li", { class: o.date && o.date < today ? "is-past" : "" },
          h("span", {}, h("span", { class: "lod-sub" }, o.when + " · "), o.what), h("span", { class: "lod-num" }, rub(o.amount)))))) : null)));
}

// Выдуманные данные пульта — для витрины: заметка с ```lifeos-dashboard``` и словом demo внутри и
// projects/life-os/showcase.html рисуют ими тот же пульт. Ни сумм, ни клиентов, ни настоящих цифр — всё придумано.
function demoData() {
  const now = new Date(); now.setHours(12, 0, 0, 0);
  const day = (n) => isoDay(new Date(now.getTime() + n * 86400e3));
  const T = (text, due, tags, o) => Object.assign({ text, due, day: null, time: null, done: false, priority: null, tags, path: "tasks/backlog", file: "x", line: 0 }, o || {}, { open: !(o && o.done) });
  const tasks = [
    T("Разобрать заметки недели: что стало решением", day(0), ["lifeos"], { priority: "high", day: day(0), time: "10:00" }),
    T("Дописать пост про наблюдаемую систему", day(0), ["threads"]),
    T("Проверить пульт на телефоне", day(0), ["lifeos"], { done: true, doneDate: day(0), done_date: day(0), day: day(0) }),
    T("Прогнать тьютора на новом уроке", day(1), ["tutor"]),
    T("Собрать сценарий второй главы игры", day(1), ["choice"]),
    T("Поправить страницу лаборатории", day(2), ["lab"], { priority: "medium" }),
    T("Оффер на странице: цена и как получить", day(2), ["lab"]),
    T("Publish an article about browser forms", day(4), ["site"]),
    T("Посмотреть Вебмастер по порогам", day(6), ["site"]),
    T("Выбрать шрифт для обложки книги", null, ["personal"], { priority: "high" }),
  ];
  const days = {};
  const at = (d) => (days[d] = days[d] || {});
  for (const n of [-13, -12, -10, -9, -8, -6, -5, -3, -2, -1, 0]) at(day(n)).journal = "journal/" + day(n);
  for (const t of tasks) { { const w = t.day || t.due; if (w) (at(w).due = at(w).due || []).push(t); } if (t.doneDate) (at(t.doneDate).done = at(t.doneDate).done || []).push(t); }
  for (const n of [-9, -6, -2, 0]) at(day(n)).chats = ["chat/" + day(n) + " Разговор — мак"];
  at(day(9)).money = [{ title: "Оплата сервера", amount: 700, path: "finance/Обзор" }];

  const wave = (n, base, amp, seed) => Array.from({ length: n }, (_, i) => Math.max(0, Math.round(base + amp * Math.sin((i + seed) / 1.7) + ((i * 7 + seed) % 5) - 2)));
  const siteDays = Array.from({ length: 65 }, (_, i) => {
    const d = day(i - 64), k = i / 64;
    const visits = Math.round(4 + 10 * k + 3 * Math.sin(i / 2.3) + (i % 4));
    const shows = i > 60 ? null : Math.round(6 + 26 * k + 5 * Math.sin(i / 3.1) + (i % 3));
    return { d, visits, users: visits - (i % 3 ? 1 : 0), organic: Math.round(visits * (0.25 + 0.2 * k)),
      shows: shows == null ? undefined : shows, clicks: shows == null ? undefined : Math.round(shows * 0.07 + (i % 5 === 0 ? 1 : 0)),
      position: shows ? 11 - 4.5 * k + (i % 4) * 0.3 : undefined };
  });
  const sum = (a) => a.reduce((x, y) => x + y, 0);
  const hk = wave(14, 9, 5, 2), ac = wave(14, 3, 1.5, 1), pl = wave(14, 6, 4, 4), as = wave(14, 2, 2, 3);
  const data = {
    today: day(0), tasks, days,
    finance: {
      source: "finance/Обзор", since: "01.09.2026", asOf: day(-1).slice(8) + "." + day(-1).slice(5, 7), total: 452000,
      accounts: [{ name: "Карта", amount: 208000 }, { name: "Накопления", amount: 244000 }], fixedTotal: 21000,
      spendTotal: 58000, categories: [], fixed: [], oneoff: [], start: 452000,
      months: ["октябрь", "ноябрь", "декабрь", "январь", "февраль", "март", "апрель", "май"]
        .map((name, i) => ({ name, out: [52000, 48000, 55000, 48000, 48000, 48000, 48000, 46000][i] })),
    },
    deepseekKey: true,
    deepseek: { at: Math.floor(Date.now() / 1000) - 20 * 60, available: true,
      infos: [{ currency: "USD", total_balance: "4.37", granted_balance: "0.00", topped_up_balance: "4.37" }] },
    server: {
      collected: Math.floor(Date.now() / 1000) - 7 * 60, errors: {},
      host: { name: "demo", cpus: 2, uptime_s: 41 * 86400, load: [0.12, 0.08, 0.05], mem_total: 4e9, mem_avail: 2.6e9, disk_total: 40e9, disk_free: 27e9, swap_total: 0, swap_free: 0 },
      units: Object.fromEntries(["api", "worker", "game", "game-staging", "assistant", "stats", "nginx", "postgresql"].map((n) => [n, { state: "active", sub: "running" }])),
      certs: { "example.ru": 64, "app.example.ru": 64 },
      shop: { users: 24, orders: { d1: hk[13], d7: sum(hk.slice(7)), prev7: sum(hk.slice(0, 7)), d30: 290 }, buyers: { d1: ac[13], d7: 5, prev7: 4, d30: 9 },
        days: hk.map((v, i) => ({ d: day(i - 13), orders: v, buyers: ac[i] })) },
      game: { players: { d1: pl[13], d7: sum(pl.slice(7)), prev7: sum(pl.slice(0, 7)), d30: 120, days: pl } },
      helper: { d1: as[13], d7: sum(as.slice(7)), prev7: sum(as.slice(0, 7)), d30: 31, days: as },
      site: { fetched: Math.floor(Date.now() / 1000) - 7 * 60, errors: {}, days: siteDays, queries: [], sources: [], pages: [] },
    },
    cfg: dashConfig(parseYamlFlat([
      "finance_view: finance/Обзор",
      "site_host: example.ru",
      "site_links: [Вебмастер = https://webmaster.yandex.ru, Метрика = https://metrika.yandex.ru]",
      "apps: [shop, game, helper]",
      "app_shop: [Магазин, Магазин, shop.example.ru, заказы = orders / days.orders, покупатели = buyers / days.buyers]",
      "app_game: [Игра, Игра, game.example.ru, партии = players]",
      "app_helper: [Помощник, Помощник, help.example.ru, вопросы = .]",
    ].join("\n"))),
  };
  return data;
}

// Строка задачи в формате Tasks — тот же разбор, что vault/tasklines.py (примеры обоих — vault/tasklines_cases.json):
// «- [ ] 10:30 - 11:00 текст #тег ⏫ 🆔 a1b2c3 ⛔ x9y8z7 🛫 … ⏳ 2026-11-10 📅 2026-11-12 ✅ …». Время — в начале текста,
// день, к которому оно относится, — ⏳; 📅 — срок «до». text — без полей, теги остаются в нём.
const TL_PRIO = { "⏫": "high", "🔺": "high", "🔼": "medium", "🔽": "low", "⏬": "low" };
const TL_DATES = { "🛫": "start", "⏳": "day", "📅": "due", "✅": "done_date", "❌": "cancelled_date", "➕": "created" };
const TL_HHMM = (h, m) => (+h < 24 && +m < 60 ? String(+h).padStart(2, "0") + ":" + m : null);
function parseTaskLine(l) {
  const m = String(l).match(/^(\s*)[-*] \[(.)\] ?(.*)$/);
  if (!m) return null;
  const t = { indent: m[1], status: m[2], done: m[2] === "x" || m[2] === "X", cancelled: m[2] === "-", open: m[2] === " ",
    time: null, end: null, start: null, day: null, due: null, done_date: null, cancelled_date: null, created: null,
    priority: null, id: null, deps: [], tags: [], text: "" };
  let rest = m[3].replace(/\s*(🛫|⏳|📅|✅|❌|➕)️?\s*(\d{4}-\d{2}-\d{2})/gu, (_, sign, d) => { t[TL_DATES[sign]] = d; return ""; });
  rest = rest.replace(/\s*🆔️?\s*([a-z0-9_-]+)/u, (_, id) => { t.id = id; return ""; });
  rest = rest.replace(/\s*⛔️?\s*([a-z0-9_-]+(?:\s*,\s*[a-z0-9_-]+)*)/u, (_, d) => { t.deps = d.split(",").map((x) => x.trim()).filter(Boolean); return ""; });
  const p = rest.match(/[⏫🔺🔼🔽⏬]/u);
  if (p) { t.priority = TL_PRIO[p[0]]; rest = rest.replace(/\s*[⏫🔺🔼🔽⏬]️?/gu, ""); }
  rest = rest.replace(/\s+/g, " ").trim();
  const tm = rest.match(/^(\d{1,2}):(\d{2})(?:\s*[-–—]\s*(\d{1,2}):(\d{2}))?(?=\s|$)\s*/);
  if (tm) {
    const a = TL_HHMM(tm[1], tm[2]), b = tm[3] ? TL_HHMM(tm[3], tm[4]) : null;
    if (a && (b || !tm[3])) { t.time = a; t.end = b; rest = rest.slice(tm[0].length); }
  }
  t.text = rest;
  t.tags = [...rest.matchAll(/(?:^|\s)#([\w/Ѐ-ӿ-]+)/gu)].map((x) => x[1]);
  t.doneDate = t.done_date;                       // прежнее имя — его читают календарь и витрина
  return t;
}

// Порядок списка дня (как day_key в tasklines.py): открытые раньше выполненных; со временем — по времени и выше задач
// без времени; без времени — по приоритету. Сортировка устойчивая: равные остаются как стояли.
const TL_RANK = { high: 0, medium: 1, low: 3 };
const dayOrder = (a, b) => (+!a.open - +!b.open) || (+!a.time - +!b.time) || (a.time || "").localeCompare(b.time || "")
  || ((TL_RANK[a.priority] ?? 2) - (TL_RANK[b.priority] ?? 2));

// Отметить / вернуть — как делает сам Tasks: [x] и «✅ дата» в конце; обратно — без даты.
function toggledTaskLine(line, on, today) {
  if (on) {
    const l = line.replace(/^(\s*[-*] )\[ \]/, "$1[x]");
    return /✅\s*\d{4}-\d{2}-\d{2}/u.test(l) ? l : l.replace(/\s*$/, "") + " ✅ " + today;
  }
  return line.replace(/^(\s*[-*] )\[.\]/, "$1[ ]").replace(/\s*✅\s*\d{4}-\d{2}-\d{2}/u, "");
}

// Ссылка на новую заметку в дневной — в раздел «📔 Для записей»: после записей, но перед пустой заготовкой «- [ ]»
// из шаблона (она остаётся последней — в неё пишут). Нет раздела — он создаётся в начале. Уже есть ссылка — ничего.
const DAILY_SECTION = /^#{1,6}\s+(?:📔\s*)?Для записей\s*$/u;

// target — текст ссылки без скобок: кратчайший однозначный путь (generateMarkdownLink), для уникального имени — имя.
function insertDailyLink(text, file, target) {
  const name = file.basename, full = file.path.replace(/\.md$/, "");
  target = target || name;
  const has = (t) => text.includes("[[" + t + "]]") || text.includes("[[" + t + "|");
  if (has(target) || has(full)) return text;
  const link = "- [[" + target + "]]";
  const lines = text.split("\n");
  const head = lines.findIndex((l) => DAILY_SECTION.test(l.trim()));
  if (head < 0) return "## 📔 Для записей\n\n" + link + "\n\n" + text;
  let end = lines.findIndex((l, k) => k > head && /^#{1,6}\s/.test(l));
  if (end < 0) end = lines.length;
  let at = end;
  while (at > head + 1 && !lines[at - 1].trim()) at--;                      // до пустых строк в конце раздела
  if (at > head + 1 && /^\s*[-*] \[ \]\s*$/.test(lines[at - 1])) at--;      // и до пустой заготовки задачи
  if (at === head + 1) { lines.splice(at, 0, "", link); return lines.join("\n"); }   // раздел пуст
  lines.splice(at, 0, link);
  return lines.join("\n");
}

// Откуда пульт не берёт задачи: архив, производное, чаты (там ответы моделей), чужое, движок.
const DASH_SKIP = /^(archive|server|system|chat|references|observatory|lifeos|templates)\//;
module.exports = class LifeOSChat extends Plugin {
  async onload() {
    this.settings = Object.assign({}, DEFAULTS, await this.loadData());
    await this.loadConfig();
    this.busy = new Set();
    if (Platform.isMobile && this.registerObsidianProtocolHandler) {
      this.registerObsidianProtocolHandler("lifeos-pair", params => new PairModal(this, params).open());
    }

    this.addCommand({
      id: "send",           // id прежний: горячая клавиша и кнопка на мобильной панели остаются
      name: "Спросить Claude",
      icon: "sparkles",
      hotkeys: [{ modifiers: ["Mod", "Shift"], key: "Enter" }],
      callback: () => this.send(),
    });
    this.addCommand({
      id: "new-chat",
      name: "Новый чат",
      icon: "message-square-plus",
      callback: () => this.newChat(),
    });
    this.addCommand({
      id: "tasks-from-answer",
      name: "Задачи из ответа в список",
      icon: "list-checks",
      callback: () => this.tasksFromAnswer(),
    });
    this.addCommand({
      id: "place-from-answer",
      name: "Разложить из ответа",
      icon: "folder-input",
      callback: () => this.placeFromAnswer(),
    });
    this.addCommand({
      id: "sync",
      name: "Синк с Маком",
      icon: "refresh-cw",
      callback: () => this.sync(),
    });
    this.addCommand({
      id: "server-refresh",
      name: "Обновить сервер",
      icon: "server",
      callback: () => this.refreshServer(),
    });
    // ```lifeos-server``` в заметке — кнопка обновления: в Home.md и в каждой заметке server/.
    this.registerMarkdownCodeBlockProcessor("lifeos-server", (src, el) => {
      const b = el.createEl("button", { text: SERVER_BUTTON });
      b.addEventListener("click", async () => {
        b.disabled = true;
        b.setText("Обновляю…");
        try { await this.refreshServer(); } finally { b.disabled = false; b.setText(SERVER_BUTTON); }
      });
    });
    // Пульт (Home.md) и обзор денег (finance/Обзор.md). Живые блоки помнятся, чтобы перерисовать их, когда
    // поменялись задачи, деньги или снимок сервера.
    this.dashboards = new Set();
    this.registerMarkdownCodeBlockProcessor("lifeos-dashboard", (src, el) => this.mountDash(el, src.trim() === "demo" ? "demo" : "dashboard"));
    this.registerMarkdownCodeBlockProcessor("lifeos-finance", (src, el) => this.mountDash(el, "finance"));
    let timer = null;
    const onChange = (f) => {
      if (!f || !f.path || !this.dashboards.size || Date.now() < (this.quietUntil || 0)) return;
      if (DASH_SKIP.test(f.path) && !f.path.startsWith(SERVER_DIR + "/")) return;
      clearTimeout(timer);
      timer = setTimeout(() => this.redrawDashboards(), 800);
    };
    this.registerEvent(this.app.vault.on("modify", onChange));
    this.registerEvent(this.app.vault.on("create", onChange));
    this.registerEvent(this.app.vault.on("delete", onChange));
    this.registerEvent(this.app.metadataCache.on("resolved", () => { if (this.waitingCache) { this.waitingCache = false; this.redrawDashboards(); } }));
    // Новая заметка → ссылка в дневной. Только после загрузки хранилища: до неё «create» приходит на каждый файл.
    // Секунда задержки — чтобы «Без названия» успело получить имя, а синк — поднять флаг syncing.
    this.app.workspace.onLayoutReady(() => this.registerEvent(this.app.vault.on("create", (f) => {
      if (!this.dailyLinkable(f)) return;
      setTimeout(async () => {
        const cur = this.app.vault.getAbstractFileByPath(f.path) || f;
        if (!this.dailyLinkable(cur) || await this.cameBySync(cur)) return;
        this.linkToDaily(cur).catch((e) => console.error("Обсерватория: ссылка в дневную заметку", e));
      }, 1000);
    })));
    this.addRibbonIcon("message-square-plus", "Обсерватория: новый чат", () => this.newChat());
    this.addRibbonIcon("refresh-cw", "Обсерватория: синк с Маком", () => this.sync());
    // Пункт в контекстном меню редактора: правый клик на Маке, долгое нажатие на телефоне.
    this.registerEvent(this.app.workspace.on("editor-menu", (menu, editor) => {
      const view = this.app.workspace.getActiveViewOfType(MarkdownView);
      const chat = !!(view && view.file && this.isChat(view.file));
      const selected = !!editor.getSelection().trim();
      if (!chat && !selected && !threadAt(editor)) return;   // вне чата спрашивать не о чем
      menu.addItem((item) => item
        .setTitle(chat ? "Отправить в чат" : selected ? "Спросить Claude о выделенном" : "Продолжить ветку")
        .setIcon("sparkles")
        .onClick(() => this.send()));
    }));
    this.addSettingTab(new SettingsTab(this.app, this));
  }

  async request(method, path, body) {
    if (this.settings.pairedOrigin) {
      if (!(path.startsWith("/sync/") || path === "/check")) throw Error("This device is paired for sync only");
      return pairedRequest(this.settings.pairedOrigin, path, method, body, this.settings.token);
    }
    if (!this.settings.token) throw new Error("не задан токен в настройках «Обсерватории»");
    const r = await requestUrl({
      url: this.endpoint() + path,
      method,
      headers: { Authorization: "Bearer " + this.settings.token },
      contentType: "application/json",
      body: body ? JSON.stringify(body) : undefined,
      throw: false,
    });
    let data = {};
    try { data = r.json; } catch (e) { /* не JSON */ }
    if (r.status >= 400) throw new Error((data && data.error) || "сервер ответил " + r.status);
    return data;
  }

  // Правка файла: через редактор, если заметка открыта (курсор и ввод не сбиваются), иначе через vault.
  async rewrite(file, fn) {
    const leaf = this.app.workspace.getLeavesOfType("markdown")
      .find((l) => l.view instanceof MarkdownView && l.view.file && l.view.file.path === file.path);
    if (!leaf) return this.app.vault.process(file, fn);
    const ed = leaf.view.editor;
    const old = ed.getValue();
    const next = fn(old);
    if (next === old) return;
    let a = 0;
    while (a < old.length && a < next.length && old[a] === next[a]) a++;
    let b = 0;
    while (b < old.length - a && b < next.length - a
      && old[old.length - 1 - b] === next[next.length - 1 - b]) b++;
    ed.replaceRange(next.slice(a, next.length - b), ed.offsetToPos(a), ed.offsetToPos(old.length - b));
  }

  // Заменить блок ответа, помеченный STREAM_MARK, новым. Что редактор успел в нём поправить — не важно: блок
  // заменяется целиком. `after` — что сделать с текстом под блоком (по умолчанию оставить как есть).
  async replaceBlock(file, next, after = (rest) => rest) {
    await this.rewrite(file, (data) => {
      const b = markedBlock(data);
      if (!b) throw new Error("блок ответа пропал из заметки");
      return data.slice(0, b.from) + next + after(data.slice(b.to));
    });
  }

  isChat(file) {
    const fm = frontmatterOf(this.app, file);
    return fm.type === "chat" || fm.chat === true;   // chat: true — метка первых чатов 26.09
  }

  // Имя носит устройство: чат пишет одно устройство, синк не сталкивает правки.
  async newChat() {
    const folder = (this.settings.folder || DEFAULTS.folder).replace(/\/+$/, "");
    if (!this.app.vault.getAbstractFileByPath(folder)) await this.app.vault.createFolder(folder);
    const base = folder + "/" + moment().format("YYYY-MM-DD HH-mm") + " — " + deviceName(this.settings);
    let path = base + ".md";
    for (let n = 2; this.app.vault.getAbstractFileByPath(path); n++) path = base + " " + n + ".md";
    const file = await this.app.vault.create(path, "---\ntype: chat\n---\n\n");
    const leaf = this.app.workspace.getLeaf(false);
    await leaf.openFile(file);
    const view = leaf.view;
    if (view instanceof MarkdownView) {
      view.editor.setCursor(view.editor.lastLine(), 0);
      view.editor.focus();
    }
  }

  // «2026-09-26 00-20 — телефон» → «2026-09-26 Шаблоны для выделенного — телефон». Устройство остаётся в имени:
  // у чата один писатель. renameFile, а не vault.rename: ссылки на чат обновятся.
  async retitle(file, title) {
    if (!DEFAULT_CHAT_NAME.test(file.basename)) return;
    const device = file.basename.split(" — ").slice(1).join(" — ").replace(/ \d+$/, "");
    const dir = file.parent && file.parent.path !== "/" ? file.parent.path + "/" : "";
    const base = dir + file.basename.slice(0, 10) + " " + title + " — " + device;
    let path = base + ".md";
    for (let n = 2; this.app.vault.getAbstractFileByPath(path); n++) path = base + " " + n + ".md";
    try {
      await this.app.fileManager.renameFile(file, path);
    } catch (e) {
      new Notice("Обсерватория: не удалось переименовать чат — " + e.message, 6000);
    }
  }

  isPrivate(file) {
    const cache = this.app.metadataCache.getFileCache(file);
    return !!cache && (getAllTags(cache) || []).includes(CFG.privateTag);
  }

  // Закрыто от модели по ключу: папки из model_deny в lifeos.yaml.
  isDenied(path) {
    return CFG.modelDeny.some((d) => path === d || path.startsWith(d + "/"));
  }

  async send() {
    const view = this.app.workspace.getActiveViewOfType(MarkdownView);
    const file = view && view.file;
    if (!file) return new Notice("Откройте заметку");
    if (this.isPrivate(file)) return new Notice("У заметки тег " + CFG.privateTag + " — к модели она не уходит");
    if (this.settings.provider === "deepseek" && this.isDenied(file.path))
      return new Notice("Эта папка закрыта от DeepSeek (model_deny в lifeos.yaml) — заметка к нему не уходит");
    if (this.busy.has(file.path)) return new Notice("Ответ ещё идёт");
    const ed = view.editor;
    const note = ed.getValue();
    const chat = this.isChat(file);
    let selection = chat ? "" : ed.getSelection().trim();
    if (chat && !hasText(note)) return new Notice("Чат пустой — напишите сообщение");
    // Чат: ответ в конец. Иначе ответ на выделенное встаёт сразу под ним — под строкой, где выделение кончается;
    // без выделения, но с курсором в абзаце прямо под ответом модели — продолжение ветки: вопрос тот абзац.
    let insertAt = null;
    let unglueAt = null;   // абзац вплотную к callout'у Obsidian рисует внутри него — отделить пустой строкой
    if (chat) {
      // ничего: в конец
    } else if (selection) {
      const to = ed.getCursor("to");
      insertAt = ed.posToOffset({ line: to.line, ch: ed.getLine(to.line).length });
    } else {
      const t = threadAt(ed);
      if (t) {
        selection = t.text;
        insertAt = ed.posToOffset({ line: t.to, ch: ed.getLine(t.to).length });
        if (t.glued) unglueAt = ed.posToOffset({ line: t.from, ch: 0 });
      } else {
        return new Notice("Выделите вопрос — или начните чат: команда «Новый чат»");
      }
    }

    const ds = this.settings.provider === "deepseek";
    if (ds && !this.settings.deepseekKey) return new Notice("Не задан ключ DeepSeek в настройках «Обсерватории»");

    this.busy.add(file.path);
    let written = null;
    let text = "";
    const model = ds ? "DeepSeek" : this.settings.model || DEFAULTS.model;
    // Пустая строка после callout'а обязательна: строка вплотную к нему Markdown считает продолжением цитаты.
    const blankAfter = (rest) => (rest.trim() ? rest : "\n\n");   // ниже уже пишут — не трогаем
    try {
      // DeepSeek отвечает прямо отсюда, без Мака; Claude — через сервер на Маке.
      const { job, session } = ds ? {} : await this.request("POST", "/ask", { note, path: file.path, selection });
      // Новая сессия (первый вопрос или прежняя пропала на Маке) — запомнить её в заметке, до ответа.
      if (chat && session && frontmatterOf(this.app, file).session !== session) {
        await this.app.fileManager.processFrontMatter(file, (fm) => { fm.session = session; });
      }
      written = callout("…", model, true);
      await this.rewrite(file, (data) => {
        // Метка, оставшаяся от ответа, оборванного вместе с Obsidian, увела бы поиск блока в чужой ответ.
        if (data.includes(STREAM_MARK)) {
          const marksBefore = (at) => data.slice(0, at).split(STREAM_MARK).length - 1;   // сдвиг позиции
          if (insertAt !== null) insertAt -= marksBefore(insertAt);
          if (unglueAt !== null) unglueAt -= marksBefore(unglueAt);
          data = data.split(STREAM_MARK).join("");
        }
        if (unglueAt !== null && unglueAt <= data.length) {
          data = data.slice(0, unglueAt) + "\n" + data.slice(unglueAt);
          if (insertAt !== null) insertAt += 1;
          unglueAt = null;
        }
        if (insertAt === null || insertAt > data.length) return data.replace(/\s*$/, "") + "\n\n" + written + "\n";
        return data.slice(0, insertAt) + "\n\n" + written + "\n\n" + data.slice(insertAt).replace(/^\n+/, "");
      });

      let title = null;
      let error = null;
      let pos = 0; // длина на стороне сервера, в символах Python — не путать с длиной JS-строки
      let failures = 0;
      if (ds) {
        text = await this.deepseekAnswer(file, note, chat, selection, async (status) => {
          const next = callout("… " + status, model, true);
          await this.replaceBlock(file, next);
          written = next;
        });
      }
      for (; !ds;) {
        await sleep(POLL_MS);
        let s;
        try {
          s = await this.request("GET", "/job/" + job + "?from=" + pos);
          failures = 0;
        } catch (e) {
          if (++failures >= MAX_POLL_FAILURES) throw e;
          continue;
        }
        text += s.text;
        pos = s.length;
        if (s.title) title = s.title;
        if (s.done && s.error) error = s.error;
        const next = callout(text || "…", model, true);
        if (next !== written) {
          await this.replaceBlock(file, next);
          written = next;
        }
        if (s.done) break;
      }
      // Последняя запись — весь ответ точным текстом с сервера и без метки.
      const tail = error ? "\n>\n> *(ответ оборвался: " + error + ")*" : "";
      await this.replaceBlock(file, callout(text || "…", model, false) + tail, blankAfter);
      if (chat && title) await this.retitle(file, title);
    } catch (e) {
      if (written) {
        const next = callout(text || "…", model, false) + "\n>\n> *(ответ оборвался: " + e.message + ")*";
        try { await this.replaceBlock(file, next, blankAfter); } catch (e2) { /* блока уже нет */ }
      }
      new Notice("Обсерватория: " + e.message, 8000);
    } finally {
      this.busy.delete(file.path);
    }
  }

  // Статистика сервера — прямо с сервера по своему токену; Мак не участвует.
  // progress(text) — из карточки пульта: ход показывает кнопка, ошибка бросается ей; без него (команда, кнопка в
  // заметке) — всплывающие сообщения, как раньше.
  async refreshServer(progress) {
    const card = typeof progress === "function";
    const refuse = (text) => { if (card) throw new Error(text); return new Notice("Обсерватория: " + text); };
    if (this.refreshingServer) return refuse("сервер уже обновляется");
    if (!this.settings.statsToken) return refuse("не задан токен статистики в настройках «Обсерватории»");
    await this.loadConfig();
    if (!this.statsUrl()) return refuse("не задан адрес статистики — stats_url в lifeos.yaml");
    this.refreshingServer = true;
    const notice = card ? null : new Notice("Обсерватория: сервер…", 0);
    try {
      const r = await requestUrl({
        // fresh=1 — это нажатие «обновить»: сервер заново спросит и Яндекс про сайт (не чаще раза в минуту)
        url: this.statsUrl() + "/stats?fresh=1",
        method: "GET",
        headers: { Authorization: "Bearer " + this.settings.statsToken },
        throw: false,
      });
      if (r.status >= 400) throw new Error(r.status === 401 ? "токен не подошёл" : "ответ " + r.status);
      const st = r.json;
      if (card) progress("записываю заметки…");
      for (const [name, text] of Object.entries(serverNotes(st))) await this.writeNote(SERVER_DIR + "/" + name + ".md", text);
      // снимок целиком — для пульта: заметки для чтения, JSON для графиков
      await this.app.vault.adapter.write(SERVER_DIR + "/snapshot.json", JSON.stringify(st));
      this.redrawDashboards();
      if (card) return;
      const al = serverAlerts(st).length;
      notice.hide();
      new Notice("Обсерватория: сервер обновлён" + (al ? " — проверить: " + al : ""), al ? 8000 : 3000);
    } catch (e) {
      if (card) throw new Error("сервер не ответил — " + e.message);
      notice.hide();
      new Notice("Обсерватория: сервер не ответил — " + e.message, 8000);
    } finally {
      this.refreshingServer = false;
    }
  }

  // Баланс DeepSeek — прямо с API по ключу этого устройства; ответ хранится в настройках, их пульт и рисует.
  async refreshDeepseekBalance(progress) {
    const card = typeof progress === "function";   // из карточки: ошибка — кнопке, а не всплывающим
    if (!this.settings.deepseekKey) {
      if (card) throw new Error("не задан ключ DeepSeek в настройках «Обсерватории»");
      return new Notice("Не задан ключ DeepSeek в настройках «Обсерватории»");
    }
    try {
      const r = await requestUrl({ url: "https://api.deepseek.com/user/balance", method: "GET", throw: false,
        headers: { Authorization: "Bearer " + this.settings.deepseekKey } });
      if (r.status >= 400) throw new Error(r.status === 401 ? "ключ не подошёл" : "ответ " + r.status);
      const j = r.json;
      this.settings.deepseekBalance = { at: Math.floor(Date.now() / 1000), available: !!j.is_available, infos: j.balance_infos || [] };
      await this.saveData(this.settings);
      this.redrawDashboards();
    } catch (e) {
      if (card) throw new Error("баланс не получен — " + e.message);
      new Notice("Обсерватория: баланс DeepSeek не получен — " + e.message, 8000);
    }
  }

  // ---------- пульт ----------

  mountDash(el, kind) {
    const entry = { el, kind };
    this.dashboards.add(entry);
    el.addClass ? el.addClass("lifeos-dash-host") : null;
    this.drawDash(entry);
  }

  redrawDashboards() {
    for (const e of [...this.dashboards]) {
      if (!e.el.isConnected) { this.dashboards.delete(e); continue; }
      this.drawDash(e);
    }
  }

  async drawDash(entry) {
    try {
      if (!this.app.metadataCache.resolved) this.waitingCache = true;   // задачи дочитаются, когда кэш соберётся
      if (entry.kind === "demo") {   // витрина: выдуманные данные, действия ничего не трогают
        const noop = () => {};
        return renderDashboard(entry.el, demoData(), { open: noop, openToday: noop, openDay: noop, newChat: noop, newNote: noop,
          refreshServer: async () => {}, refreshDeepseek: async () => {}, toggleTask: async (t, on) => { t.done = on; } });
      }
      await this.loadConfig();
      const data = await this.collectDash();
      if (entry.kind === "finance") renderFinance(entry.el, data.finance, this.dashAct());
      else renderDashboard(entry.el, data, this.dashAct());
    } catch (e) {
      entry.el.replaceChildren(document.createTextNode("Обсерватория: пульт не собрался — " + e.message));
    }
  }

  // lifeos.yaml в корне хранилища — настройки, общие для всех устройств. Читается при запуске и перед каждым
  // пультом и обновлением: правка файла действует без перезагрузки. Нет файла — работают поля настроек плагина.
  async loadConfig() {
    let text = "";
    try { text = await this.app.vault.adapter.read("lifeos.yaml"); } catch (e) { /* хранилище без конфига */ }
    return setConfig(text);
  }
  endpoint() { return (CFG.serverUrl || this.settings.endpoint || "").replace(/\/+$/, ""); }
  statsUrl() { return (CFG.statsUrl || this.settings.statsUrl || "").replace(/\/+$/, ""); }
  financeNote() { return CFG.financeNote || this.settings.financeNote || ""; }

  async readJson(path) {
    try { return JSON.parse(await this.app.vault.adapter.read(path)); } catch (e) { return null; }
  }

  async collectDash() {
    const { vault, metadataCache } = this.app;
    const today = isoDay(new Date());
    const tasks = [];
    for (const f of vault.getMarkdownFiles()) {
      if (DASH_SKIP.test(f.path)) continue;
      const c = metadataCache.getFileCache(f);
      if (!c || !c.listItems || !c.listItems.some((li) => li.task !== undefined)) continue;
      (await vault.cachedRead(f)).split("\n").forEach((line, i) => {
        const t = parseTaskLine(line);
        // пустая заготовка «- [ ]» из шаблона дневной заметки — не задача
        if (t && taskText(t)) tasks.push(Object.assign(t, { path: f.path.replace(/\.md$/, ""), file: f.path, line: i, raw: line }));
      });
    }

    const days = {};
    const at = (d) => (days[d] = days[d] || {});
    for (const t of tasks) {
      { const w = t.day || t.due; if (w) (at(w).due = at(w).due || []).push(t); }
      if (t.doneDate) (at(t.doneDate).done = at(t.doneDate).done || []).push(t);
    }
    const chatDir = (this.settings.folder || DEFAULTS.folder).replace(/\/+$/, "") + "/";
    for (const f of vault.getMarkdownFiles()) {
      const m = f.basename.match(/^(\d{4}-\d{2}-\d{2})/);
      if (!m) continue;
      if (f.path.startsWith("journal/")) at(m[1]).journal = f.path.replace(/\.md$/, "");
      else if (f.path.startsWith(chatDir)) (at(m[1]).chats = at(m[1]).chats || []).push(f.path.replace(/\.md$/, ""));
    }

    let finance = null;
    const ff = this.financeNote() ? vault.getAbstractFileByPath(this.financeNote()) : null;
    if (ff) {
      finance = parseFinance(await vault.cachedRead(ff), ff.path.replace(/\.md$/, ""));
      for (const o of finance.oneoff || []) if (o.date) (at(o.date).money = at(o.date).money || []).push({ title: o.what, amount: o.amount, path: CFG.financeView || finance.source });
    }
    return { today, tasks, days, finance, server: await this.readJson(SERVER_DIR + "/snapshot.json"),
      deepseek: this.settings.deepseekBalance, deepseekKey: !!this.settings.deepseekKey };
  }

  dashAct() {
    const app = this.app;
    return {
      open: (p) => /^https?:/.test(p) ? window.open(p) : app.workspace.openLinkText(p, "", false),
      openToday: () => this.openDay(isoDay(new Date())),
      openDay: (iso) => this.openDay(iso),
      newChat: () => this.newChat(),
      // как штатная «Новая заметка»: папка из настроек (inbox), курсор в заголовке; к дню её привяжет событие create
      newNote: () => app.commands.executeCommandById("file-explorer:new-file"),
      refreshServer: (progress) => this.refreshServer(progress),
      refreshDeepseek: (progress) => this.refreshDeepseekBalance(progress),
      toggleTask: async (t, on) => {
        const f = app.vault.getAbstractFileByPath(t.file);
        if (!f) throw new Error("нет файла " + t.file);
        this.quietUntil = Date.now() + 2000;   // своя правка не должна перерисовать пульт под пальцем
        await app.vault.process(f, (text) => {
          const lines = text.split("\n");
          let i = lines[t.line] === t.raw ? t.line : lines.indexOf(t.raw);
          if (i < 0) throw new Error("задача уже изменилась в файле");
          lines[i] = toggledTaskLine(lines[i], on, isoDay(new Date()));
          t.raw = lines[i];
          t.line = i;
          return lines.join("\n");
        });
        t.done = on;
      },
    };
  }

  // ---------- дневная заметка — хаб дня ----------

  // Папка и шаблон — из настроек ежедневных заметок Obsidian (.obsidian/daily-notes.json), как у их команды.
  async dailyConfig() {
    const c = (await this.readJson(this.app.vault.configDir + "/daily-notes.json")) || {};
    return { folder: (c.folder || "journal").replace(/\/+$/, ""), template: c.template || "" };
  }

  // Дневная заметка дня iso; create — создать по шаблону, если её нет. -> TFile или null.
  async dailyNote(iso, create) {
    const { folder, template } = await this.dailyConfig();
    const path = folder + "/" + iso + ".md";
    const have = this.app.vault.getAbstractFileByPath(path);
    if (have || !create) return have || null;
    const tf = template && this.app.vault.getAbstractFileByPath(template.replace(/\.md$/, "") + ".md");
    const text = tf ? (await this.app.vault.cachedRead(tf)).replace(/\{\{\s*(date|title)\s*\}\}/g, iso) : "";
    if (!this.app.vault.getAbstractFileByPath(folder)) await this.app.vault.createFolder(folder);
    return this.app.vault.create(path, text);
  }

  // Открыть день: есть заметка — открыть; нет — создать для сегодня и будущего, а в прошлом не плодить пустых.
  async openDay(iso) {
    const today = isoDay(new Date());
    const f = await this.dailyNote(iso, iso >= today);
    if (!f) return new Notice("Заметки за " + shortDate(iso) + " нет");
    await this.app.workspace.getLeaf(false).openFile(f);
  }

  // Новая заметка → ссылка в дневной заметке, в разделе «📔 Для записей» (insertDailyLink). Ссылка кратчайшая:
  // переименование («Без названия» → имя, чат после первого ответа) обновит её само — alwaysUpdateLinks включён.
  async linkToDaily(file) {
    const daily = await this.dailyNote(isoDay(new Date()), true);
    if (!daily || daily.path === file.path) return;
    // Штатная ссылка Obsidian: кратчайшая однозначная («[[Идея]]», но «[[projects/x/README]]» — README много).
    const md = this.app.fileManager.generateMarkdownLink(file, daily.path);
    const m = md.match(/^!?\[\[([^\]|#]+)/);
    await this.app.vault.process(daily, (text) => insertDailyLink(text, file, m ? m[1] : file.basename));
  }

  // Какие новые файлы привязывать к дню: заметки, созданные здесь и сейчас, — не журнал, не служебное, не синк.
  // Синк на телефоне — this.syncing и syncWritten; на Маке файлы с телефона пишет сервер LifeOS прямо на диск,
  // Obsidian видит их как новые — их отмечает syncsrv.py в sync-incoming.json папки состояния хранилища.
  dailyLinkable(f) {
    if (!f || f.extension !== "md" || this.syncing || (this.syncWritten && this.syncWritten.has(f.path))) return false;
    if (/^(journal|tasks|server|system|archive|templates|observatory|lifeos|references)\//.test(f.path)) return false;
    return !/\(конфликт|Журнал действий/.test(f.basename);
  }

  async cameBySync(f) {
    const seen = (await this.readJson("observatory/state/sync-incoming.json")) || (await this.readJson(".lifeos/state/sync-incoming.json"))
      || (await this.readJson("lifeos/state/sync-incoming.json"));
    return !!(seen && seen[f.path] && Date.now() / 1000 - seen[f.path] < 600);
  }

  // Заметку целиком, и только если текст поменялся: встраивание в Home.md не перерисовывается зря.
  async writeNote(path, text) {
    const vault = this.app.vault;
    const f = vault.getAbstractFileByPath(path);
    if (f) {
      if ((await vault.read(f)) !== text) await vault.modify(f, text);
      return;
    }
    const dir = path.split("/").slice(0, -1).join("/");
    if (dir && !vault.getAbstractFileByPath(dir)) await vault.createFolder(dir);
    await vault.create(path, text);
  }

  // Синк с Маком по кнопке. Мак — хаб, на нём синкать нечего.
  async sync() {
    if (!Platform.isMobile) return new Notice("На Маке синкать нечего: он сам хаб. Кнопка — для телефона.");
    if (this.syncing) return new Notice("Синк уже идёт");
    this.syncing = true;
    const notice = new Notice("Обсерватория: синк…", 0);
    try {
      const vault = this.app.vault;
      const ensureFolder = async (dir) => {
        let cur = "";
        for (const part of dir.split("/").filter(Boolean)) {
          cur = cur ? cur + "/" + part : part;
          if (!vault.getAbstractFileByPath(cur)) await vault.createFolder(cur);
        }
      };
      const local = {
        list: async (skip) => {
          const out = {};
          for (const f of vault.getFiles()) if (syncable(f.path, skip)) out[f.path] = await sha1(await vault.readBinary(f));
          return out;
        },
        createCopy: async (p, b64) => {
          await vault.createBinary(p, base64ToArrayBuffer(b64));
        },
        read: async (p) => arrayBufferToBase64(await vault.readBinary(vault.getAbstractFileByPath(p))),
        write: async (p, b64) => {
          (this.syncWritten = this.syncWritten || new Set()).add(p);   // пришло с Мака — к дню здесь не привязывать
          const buf = base64ToArrayBuffer(b64);
          const f = vault.getAbstractFileByPath(p);
          if (f) return vault.modifyBinary(f, buf);
          await ensureFolder(p.split("/").slice(0, -1).join("/"));
          await vault.createBinary(p, buf);
        },
        trash: async (p) => { const f = vault.getAbstractFileByPath(p); if (f) await vault.trash(f, false); },
      };
      const remote = {
        list: () => this.request("GET", "/sync/list"),
        get: (p) => this.request("GET", "/sync/file?path=" + encodeURIComponent(p)),
        put: (p, base, data) => this.request("POST", "/sync/put", { path: p, base, data }),
        del: (p, base) => this.request("POST", "/sync/delete", { path: p, base }),
      };
      const { base, summary: s, plugin } = await syncRun({ remote, local, base: this.settings.syncBase || {},
        device: deviceName(this.settings), date: moment().format("DD.MM") });
      this.settings.syncBase = base;
      await this.saveData(this.settings);

      // Плагин обновляет сам себя: файлы с Мака, если отличаются. Настройки (data.json) — свои у устройства.
      let updated = 0;
      const dir = this.manifest.dir;
      for (const [f, hash] of Object.entries(plugin)) {
        const path = dir + "/" + f;
        const mine = (await vault.adapter.exists(path)) ? await sha1(await vault.adapter.readBinary(path)) : null;
        if (mine === hash) continue;
        const got = await this.request("GET", "/sync/file?path=" + encodeURIComponent(".obsidian/plugins/lifeos-chat/" + f));
        await vault.adapter.writeBinary(path, base64ToArrayBuffer(got.data));
        updated++;
      }

      const parts = ["↓ " + s.down.length, "↑ " + s.up.length];
      if (s.delLocal.length || s.delRemote.length) parts.push("в корзину: здесь " + s.delLocal.length + ", на Маке " + s.delRemote.length);
      if (s.conflicts.length) parts.push("конфликтов " + s.conflicts.length + " — рядом копии «(конфликт…)»");
      const lines = ["Обсерватория: синк — " + parts.join(" · ")]
        .concat(s.kept, s.errors.map((e) => "не вышло — " + e));
      if (updated) lines.push("Плагин обновлён — перезапустите Obsidian.");
      notice.hide();
      new Notice(lines.join("\n"), s.errors.length || s.conflicts.length || updated ? 15000 : 5000);
      const logLines = s.conflicts.map((c) => "синк: конфликт → [[" + c.replace(/\.md$/, "") + "]]")
        .concat(s.kept.map((k) => "синк: " + k), s.errors.map((e) => "синк: не вышло — " + e));
      if (logLines.length) await this.journal(logLines);
    } catch (e) {
      notice.hide();
      new Notice("Обсерватория: синк не вышел — " + e.message, 10000);
    } finally {
      this.syncing = false;
    }
  }

  // Ответ DeepSeek целиком: текст, «Куда положить» из предложений и строка расхода токенов.
  async deepseekAnswer(file, note, chat, selection, onStatus) {
    const api = this.vaultApi(file);
    if (!await api.current(file, note)) throw new Error("This note is unavailable to the model");
    note = stripAi(note);
    if (selection && !note.includes(selection)) selection = "";
    const system = dsSystem(CFG.owner) + "\n\n" + await api.map();
    const user = dsUserMessage({ date: moment().format("YYYY-MM-DD"), path: file.path, chat, selection, note });
    const post = async (url, key, body) => {
      const r = await requestUrl({ url, method: "POST", contentType: "application/json", throw: false,
        headers: { Authorization: "Bearer " + key }, body: JSON.stringify(body) });
      let data = {};
      try { data = r.json; } catch (e) { /* не JSON */ }
      if (r.status >= 400) throw new Error("DeepSeek " + r.status + ": " + ((data.error && data.error.message) || r.text || "").slice(0, 200));
      return data;
    };
    const { text, proposals, usage } = await dsRun({ api, post, key: this.settings.deepseekKey,
      model: this.settings.deepseekModel || DEFAULTS.deepseekModel, system, user,
      onStatus: (name, args) => onStatus((DS_STATUS[name] || name) + (args.query ? ": " + args.query : args.note ? ": " + args.note : "")) });
    const place = dsRender(proposals, await api.categoryHeadings(), api.resolve);
    return [text || "…", place, dsUsageLine(usage)].filter(Boolean).join("\n\n");
  }

  // Every model read uses the same policy, including current/editor text and stale map rows.
  vaultApi(current) {
    const app = this.app;
    const safePath = (p) => typeof p === "string" && !!p && !/[\\\x00-\x1f`]|^[A-Za-z]:|^\//.test(p)
      && p.split("/").every((x) => x && x !== ".." && (p === "." || !/^[._]/.test(x)));
    const under = (p, d) => d === "." || p === d || p.startsWith(d.replace(/\/+$/, "") + "/");
    const deny = [...CFG.privatePaths, ...CFG.modelDeny, "archive"];
    const pathVisible = (p) => safePath(p) && deny.every(safePath) && !deny.some((d) => under(p, d));
    const mapPath = safePath(CFG.mapNote) ? CFG.mapNote : null;
    const isMap = (f) => f && f.path === mapPath;
    const baseVisible = (f) => f && f.extension === "md" && pathVisible(f.path) && !isMap(f) && f.path !== MAP_NOTE;
    const tagged = (text) => {
      const tag = CFG.privateTag.slice(1).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const block = /^tags:[ \t]*(?:#.*)?\r?\n((?:(?:[ \t]*-[ \t]+[^\n]*|[ \t]*(?:#.*)?)\r?\n)+)/gm;
      const item = new RegExp("^[ \\t]*-[ \\t]+[\\x22\\x27#]*" + tag + "(?=[\\x22\\x27\\s,\\]]|$)", "m");
      for (const m of (text + "\n").matchAll(block)) if (item.test(m[1])) return true;
      return new RegExp("(^|\\s)#" + tag + "(?![\\p{L}\\p{N}_-])|^tags:.*(?<![\\p{L}\\p{N}_-])" + tag + "(?![\\p{L}\\p{N}_-])", "mu").test(text);
    };
    const byModel = (text) => /^---\n[\s\S]*?\n---(?:\n|$)/.test(text.slice(0, 4000))
      && /^author:[ \t]*["']?model["']?[ \t]*$/m.test(text.slice(0, text.indexOf("\n---", 4)));
    let names, rules;
    const cache = new Map(), safeResolved = new Set();
    const lookup = (ref, source = current, navigation = false) => {
      let r;
      try { r = decodeURIComponent(String(ref || "").replace(/^\[\[|\]\]$/g, "").split("|")[0].split("#")[0].trim().replace(/^<|>$/g, "")); }
      catch (_) { return null; }
      if (!r) return source;
      if (/^https?:\/\//.test(r)) return false;
      if (!pathVisible(r) || /^[A-Za-z][A-Za-z0-9+.-]*:/.test(r)) return null;
      const parent = source.path.split("/").slice(0, -1).join("/");
      const direct = app.vault.getAbstractFileByPath(r) || app.vault.getAbstractFileByPath(r + ".md")
        || (parent && (app.vault.getAbstractFileByPath(parent + "/" + r) || app.vault.getAbstractFileByPath(parent + "/" + r + ".md")));
      if (direct) return direct;
      // Match the portable map resolver; ambiguous basenames need an explicit path.
      if (!names) {
        names = new Map();
        for (const f of app.vault.getMarkdownFiles()) names.set(f.basename, names.has(f.basename) ? null : f);
      }
      const key = r.replace(/\.md$/, "");
      if (names.has(key)) return names.get(key);
      // A link to a future note is navigation. A missing source or embed is unverifiable.
      return navigation ? false : null;
    };
    // Desktop adapters can expose aliases; check both the logical and canonical paths.
    const canonical = (f) => {
      const adapter = app.vault.adapter;
      if (!adapter || !adapter.getBasePath) return f.path;
      try {
        const fs = require("fs"), path = require("path");
        const root = fs.realpathSync(adapter.getBasePath());
        const rel = path.relative(root, fs.realpathSync(path.join(root, f.path)));
        return rel !== ".." && !rel.startsWith(".." + path.sep) && !path.isAbsolute(rel) ? rel.split(path.sep).join("/") : null;
      } catch (_) { return null; }
    };
    const contained = (f) => canonical(f) !== null;
    const policyPath = (f) => {
      const actual = canonical(f);
      if (actual === null || !pathVisible(actual)) return false;
      return !deny.some((d) => {
        const target = canonical({path: d});
        return target !== null && under(actual, target);
      });
    };
    const bans = async () => {
      // Same local Read bans as the core. Unsafe state configuration closes this channel.
      if (!CFG.statePath || /(^|\/)(?:\.\.)(?:\/|$)|^\/|^[A-Za-z]:|\\/.test(CFG.statePath)) return null;
      const path = CFG.statePath + "/chat-settings.json";
      const { adapter } = app.vault;
      try {
        // Hidden state directories can exist on disk without a file in Obsidian's index.
        const f = app.vault.getAbstractFileByPath(path);
        if (!f && (!adapter?.exists || !await adapter.exists(path))) return [];
        if (!contained({path})) return null;
        const raw = f ? await app.vault.cachedRead(f) : await adapter.read(path);
        const settings = JSON.parse(raw);
        if (!settings || typeof settings !== "object" || Array.isArray(settings)) return null;
        const permissions = settings.permissions;
        if (permissions === undefined) return [];
        if (!permissions || typeof permissions !== "object" || Array.isArray(permissions)) return null;
        return permissions.deny === undefined ? [] : permissions.deny;
      } catch (_) { return null; }
    };
    const locallyBanned = async (f) => {
      if (rules === undefined) rules = await bans();
      if (!Array.isArray(rules)) return true;
      return rules.some((r) => {
        const m = String(r).match(/^Read\((.+)\)$/);
        if (!m) return false;
        let p = m[1];
        if (p.startsWith("//")) {
          const adapter = app.vault.adapter;
          if (!adapter || !adapter.getBasePath) {
            // A synced absolute ban has no mobile root. Match possible relative suffixes conservatively.
            if (!p.endsWith("/**")) return p.endsWith("/" + f.path);
            const folder = p.slice(0, -3), parts = f.path.split("/");
            return parts.slice(0, -1).some((_, i) => folder.endsWith("/" + parts.slice(0, i + 1).join("/")));
          }
          const root = adapter.getBasePath().replace(/\\/g, "/").replace(/\/$/, "");
          p = p.slice(1);
          if (!p.startsWith(root + "/")) return false;
          p = p.slice(root.length + 1);
        } else p = p.replace(/^\/+/, "");
        const actual = canonical(f);
        return p.endsWith("/**") ? under(f.path, p.slice(0, -3)) || (actual !== null && under(actual, p.slice(0, -3))) : f.path === p || actual === p;
      });
    };
    // Cache one snapshot per round. Finish the reverse closure before trusting any member of a cycle.
    const textOf = async (root, editor) => {
      if (!root) return null;
      if (cache.has(root.path)) return cache.get(root.path);
      const pending = [root], parents = new Map(), blocked = [];
      while (pending.length) {
        const f = pending.pop();
        if (cache.has(f.path)) continue;
        cache.set(f.path, null);
        const block = () => { blocked.push(f.path); };
        if (!baseVisible(f) || !policyPath(f) || this.isPrivate(f) || await locallyBanned(f)) {
          block(); continue;
        }
        let raw;
        try { raw = await app.vault.cachedRead(f); } catch (_) { block(); continue; }
        const variants = f === root && editor !== undefined && raw !== editor ? [raw, editor] : [raw];
        if (variants.some(t => tagged(t) || byModel(t.replace(/\r\n/g, "\n")) || /^# Vault map\r?\n/.test(t))) {
          block(); continue;
        }
        cache.set(f.path, stripAi(raw));
        const links = /!?\[\[([^\]]+)\]\]|!?\[[^\]\n]*\]\(([^)\n]+)\)/g;
        for (const body of variants) {
          const text = stripAi(body);
          for (const m of text.matchAll(links)) {
            const explicit = m[0].startsWith("!") || /(?:^|\s)(source|from|источник|из)\s*[:=—-]?\s*$/i.test(text.slice(Math.max(0, m.index-64), m.index));
            const t = lookup(m[1] || m[2], f, !explicit);
            if (t === false) continue;
            if (t && /^(png|jpe?g|gif|webp|svg|avif)$/i.test(t.extension) && policyPath(t) && !await locallyBanned(t)) continue;
            if (!t || cache.get(t.path) === null) { block(); break; }
            if (!parents.has(t.path)) parents.set(t.path, new Set());
            parents.get(t.path).add(f.path);
            if (!cache.has(t.path)) pending.push(t);
          }
        }
      }
      while (blocked.length) {
        const path = blocked.pop();
        cache.set(path, null);
        for (const parent of parents.get(path) || []) {
          if (cache.get(parent) !== null) { cache.set(parent, null); blocked.push(parent); }
        }
      }
      return cache.get(root.path);
    };
    const heading = (f, text) => ((text.split("\n").slice(0, 40).find((s) => s.startsWith("# ")) || "# " + f.basename).slice(2).trim()).replace(/`/g, "");
    const resolve = async (ref) => {
      const f = lookup(ref);
      if (!f || f === false || await textOf(f) === null) return null;
      safeResolved.add(f.path);
      return f;
    };
    const map = async () => {
      const f = mapPath && app.vault.getAbstractFileByPath(mapPath);
      if (!f || !policyPath(f) || !pathVisible(f.path) || await locallyBanned(f)) return "# Vault map\n\n(Map unavailable; use search and list.)";
      let raw;
      try { raw = await app.vault.cachedRead(f); } catch (_) { return "# Vault map\n\n(Map unavailable; use search and list.)"; }
      if (this.isPrivate(f) || tagged(raw) || byModel(raw)) return "# Vault map\n\n(Map unavailable; use search and list.)";
      const rows = new Map();
      // Never forward cached titles or arbitrary map prose. Revalidate each destination now.
      for (const line of raw.split("\n")) {
        const m = line.match(/^- `([^`]+)` — .*$/);
        if (!m || !safePath(m[1]) || !CFG.mapSources.some((r) => safePath(r) && (r === "." || under(m[1], canonical({path: r}) || r)))) continue;
        const target = app.vault.getAbstractFileByPath(m[1]);
        const text = target && await textOf(target);
        if (text !== null && text !== undefined) rows.set(target.path, heading(target, text));
      }
      return "# Vault map\n\n" + [...rows].sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0).map(([p, h]) => "- `" + p + "` — " + h + "\n").join("");
    };
    return {
      beginRound() { cache.clear(); names = rules = undefined; },
      current: async (f, text) => await textOf(f, text) !== null,
      map,
      resolve: (ref) => { const f = lookup(ref); return f && safeResolved.has(f.path) ? f.path : null; },
      async search(query) {
        const words = query.toLowerCase().split(/[\s,.;]+/).filter((w) => w.length > 2);
        if (!words.length) return [];
        const scored = [];
        for (const f of app.vault.getMarkdownFiles()) {
          const raw = await textOf(f);
          if (raw === null) continue;
          const text = raw.toLowerCase(), name = f.path.toLowerCase();
          let s = 0;
          for (const w of words) s += (name.includes(w) ? 3 : 0) + (text.includes(w) ? 1 : 0);
          if (s) scored.push({ s, path: f.path, first: firstLine(raw) });
        }
        return scored.sort((a, b) => b.s - a.s).slice(0, 8).map(({ path, first }) => ({ path, first }));
      },
      async read(ref, section) {
        const f = lookup(ref);
        let text = isMap(f) ? await map() : f && f !== false ? await textOf(f) : null;
        if (text === null) return "Note unavailable";
        safeResolved.add(f.path);
        if (section) text = sectionOf(text, section) || "Section unavailable";
        return { path: f.path, text: text.length > DS_READ_CAP ? text.slice(0, DS_READ_CAP) + "\n…" : text };
      },
      async links(ref) {
        const f = await resolve(ref);
        if (!f) return "Note unavailable";
        const cache = app.metadataCache.getFileCache(f) || {};
        const out = [], back = [];
        for (const l of [...(cache.links || []), ...(cache.embeds || [])]) {
          const t = lookup(l.link, f);
          if (t && await textOf(t) !== null) out.push(t.path);
        }
        for (const [src, to] of Object.entries(app.metadataCache.resolvedLinks || {})) {
          const t = app.vault.getAbstractFileByPath(src);
          if (to[f.path] && t && await textOf(t) !== null) back.push(t.path);
        }
        const uniq = (xs) => [...new Set(xs)].slice(0, 20);
        return { path: f.path, links: uniq(out), backlinks: uniq(back) };
      },
      async list(folder) {
        folder = folder.replace(/\/+$/, "");
        if (!pathVisible(folder)) return "Folder unavailable";
        const d = app.vault.getAbstractFileByPath(folder);
        if (!d || !d.children || !policyPath(d) || await locallyBanned(d)) return "Folder unavailable";
        const out = [];
        for (const c of d.children) {
          if (c.children ? pathVisible(c.path) && policyPath(c) && !await locallyBanned(c) : await textOf(c) !== null) out.push(c.path + (c.children ? "/" : ""));
        }
        return out.slice(0, 50);
      },
      async categoryHeadings() {
        const b = app.vault.getAbstractFileByPath("tasks/backlog.md"), out = {};
        const text = b && await textOf(b);
        if (text) for (const m of text.matchAll(/^## (.+?) — `#([\w-]+)`/gm)) out[m[2]] = m[1];
        return out;
      },
    };
  }

  // Модель файлы не пишет: задачи из ответа переносит этот плагин, по команде владельца.
  async tasksFromAnswer() {
    const view = this.app.workspace.getActiveViewOfType(MarkdownView);
    const file = view && view.file;
    if (!file) return new Notice("Откройте заметку");
    const tasks = answerTasks(view.editor.getValue());
    if (!tasks.length) return new Notice("В последнем ответе нет строк «- [ ] …»");
    const path = "tasks/Задачи — " + deviceName(this.settings) + ".md";
    let target = this.app.vault.getAbstractFileByPath(path);
    if (!target) target = await this.app.vault.create(path, "# Задачи\n\n");
    let added = 0;
    await this.app.vault.process(target, (data) => {
      const lines = [];
      for (const t of tasks) {
        // Ссылка на чат — перед полями Tasks: 📅 и прочие эмодзи должны стоять в конце строки.
        const m = t.match(/^(.*?)(\s*[📅⏳🛫🔁⏫🔼🔽].*)?$/u);
        const text = m[1].trim();
        if (data.includes("- [ ] " + text)) continue;
        lines.push("- [ ] " + text + " [[" + file.basename + "|чат]]" + (m[2] || ""));
      }
      added = lines.length;
      if (!lines.length) return data;
      const body = data.replace(/\s*$/, "");
      const sep = /(^|\n)\s*- \[.\] [^\n]*$/.test(body) ? "\n" : "\n\n"; // к списку — вплотную, к абзацу — через строку
      return body + sep + lines.join("\n") + "\n";
    });
    new Notice(added ? "Обсерватория: задач добавлено " + added + " → " + path : "Обсерватория: эти задачи уже в списке");
  }

  // «Куда положить»: модель предлагает, владелец отмечает, что принимает как своё, плагин раскладывает. Заметка остаётся
  // на месте: в цель встаёт текст со ссылкой на неё, в заметку — ссылка на цель.
  async placeFromAnswer() {
    const view = this.app.workspace.getActiveViewOfType(MarkdownView);
    const file = view && view.file;
    if (!file) return new Notice("Откройте заметку");
    if (this.busy.has(file.path)) return new Notice("Ответ ещё идёт");
    const items = placeItems(view.editor.getValue(), view.editor.getCursor().line)
      .filter((it) => it.action !== "имя" || DEFAULT_NOTE_NAME.test(file.basename));
    if (!items.length) return new Notice("В ответе нет раздела «Куда положить»");
    new PlaceModal(this.app, file, items, (chosen) => this.place(file, chosen)).open();
  }

  async place(file, items) {
    const link = (f) => "[[" + f.path.replace(/\.md$/, "") + "|" + f.basename + "]]";
    const done = [];
    const failed = [];
    const log = [];      // журнал действий: что разложено — потом разбирается на Маке
    const source = link(file);
    for (const it of items.filter((x) => x.action === "новый" || x.action === "дописать")) {
      try {
        if (!PLACE_TARGET.test(it.target) || it.target.includes("..") || /\/_[^/]*$/.test(it.target)) {
          throw new Error("сюда класть нельзя");
        }
        if (!it.text.trim()) throw new Error("пустой черновик");
        let target = this.app.vault.getAbstractFileByPath(it.target);
        if (it.action === "новый") {
          if (target) throw new Error("файл уже есть");
          const dir = it.target.split("/").slice(0, -1).join("/");
          if (!this.app.vault.getAbstractFileByPath(dir)) await this.app.vault.createFolder(dir);
          target = await this.app.vault.create(it.target, it.text.replace(/\s*$/, "") + "\n\nИсточник: " + source + "\n");
        } else {
          if (!target) throw new Error("файла нет");
          const lines = it.text.split("\n").filter((l) => l.trim());
          // Задачи — ссылка перед полями Tasks (📅, ⏫ должны стоять в конце); строка — ссылка в конце; абзац — отдельной строкой.
          const text = lines.every((l) => /^\s*- \[.\] /.test(l)) ? lines.map((l) => withSource(l, source)).join("\n")
            : it.text.includes("\n") ? it.text + "\n\n*из " + source + "*" : it.text + " (" + source + ")";
          await this.app.vault.process(target, (data) => {
            if (lines.every((l) => data.includes(l.trim()))) throw new Error("этот текст там уже есть");
            return insertInto(data, it.section, text);
          });
        }
        done.push(target);
        log.push(it.action + " " + it.target + (it.section ? " § " + it.section : ""));
      } catch (e) {
        failed.push(it.target + ": " + e.message);
      }
    }
    if (done.length) {
      await this.rewrite(file, (data) => {
        const add = done.map((t) => "→ " + link(t)).filter((l) => !data.includes(l));
        return add.length ? data.replace(/\s*$/, "") + "\n\n" + add.join("\n") + "\n" : data;
      });
    }
    // Перенос — после записи: ссылки на источник уже стоят, renameFile их обновит.
    let moved = 0;
    for (const it of items.filter((x) => x.action === "переместить")) {
      try {
        if (!MOVE_SOURCES.test(it.source) || !PLACE_TARGET.test(it.target) || it.target.includes("..")) {
          throw new Error("так перекладывать нельзя");
        }
        const src = this.app.vault.getAbstractFileByPath(it.source);
        if (!src) throw new Error("заметки нет");
        if (this.app.vault.getAbstractFileByPath(it.target)) throw new Error("там уже есть файл с таким именем");
        const dir = it.target.split("/").slice(0, -1).join("/");
        if (!this.app.vault.getAbstractFileByPath(dir)) await this.app.vault.createFolder(dir);
        await this.app.fileManager.renameFile(src, it.target);   // ссылки на заметку обновятся
        moved++;
        log.push("переместить " + it.source + " → " + it.target);
      } catch (e) {
        failed.push(it.source + ": " + e.message);
      }
    }
    const rename = items.find((x) => x.action === "имя");
    if (rename) {
      const title = rename.title.replace(/[\\/:*?"<>|#^[\]]/g, " ").replace(/\s+/g, " ").trim();
      const dir = file.parent && file.parent.path !== "/" ? file.parent.path + "/" : "";
      if (title && !this.app.vault.getAbstractFileByPath(dir + title + ".md")) {
        const was = file.path;
        await this.app.fileManager.renameFile(file, dir + title + ".md");   // ссылки на заметку обновятся
        log.push("имя " + was + " → " + file.path);
      } else {
        failed.push("имя «" + title + "»: такая заметка уже есть");
      }
    }
    if (log.length) await this.journal(log.map((l) => l + " · из " + link(file)));
    const msg = ["Обсерватория: разложено " + done.length + (moved ? ", перенесено " + moved : "") + (rename ? " + имя" : "")]
      .concat(failed.map((f) => "не вышло — " + f)).join("\n");
    new Notice(msg, failed.length ? 10000 : 4000);
  }

  // Журнал действий — по устройству, один писатель на файл. Разбирается на Маке вместе с Claude.
  async journal(lines) {
    const folder = (this.settings.folder || DEFAULTS.folder).replace(/\/+$/, "");
    const path = folder + "/Журнал действий — " + deviceName(this.settings) + ".md";
    if (!this.app.vault.getAbstractFileByPath(folder)) await this.app.vault.createFolder(folder);
    let f = this.app.vault.getAbstractFileByPath(path);
    if (!f) f = await this.app.vault.create(path, "# Журнал действий\n\nЧто разложено из ответов модели. Разбирается на Маке.\n");
    const stamp = moment().format("YYYY-MM-DD HH:mm");
    await this.app.vault.process(f, (d) => d.replace(/\s*$/, "") + "\n" + lines.map((l) => "- " + stamp + " · " + l).join("\n") + "\n");
  }
};

// Список предложений с переключателями. По умолчанию ничего не отмечено: отметка значит «принимаю как своё».
// The QR carries a short-lived invitation. A device token stays on this device.
async function pairedRequest(origin, path, method, data, token) {
  const url = new URL(origin);
  if (url.protocol !== "https:" || url.origin !== origin || !path.startsWith("/")) throw Error("Invalid origin");
  const response = await fetch(origin + path, {
    method, redirect: "error", cache: "no-store", credentials: "omit",
    headers: {"Content-Type":"application/json", ...(token ? {Authorization:"Bearer " + token} : {})},
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!response.ok) throw Error("Sync request failed: HTTP " + response.status);
  return response.json();
}

class PairModal extends Modal {
  constructor(plugin, params) {
    super(plugin.app);
    this.plugin = plugin;
    this.params = params;
  }
  onOpen() {
    const {origin, invite} = this.params;
    const plugin = this.plugin;
    const box = this.contentEl;
    let host;
    try { host = new URL(origin); } catch { return this.close(); }
    if (host.protocol !== "https:" || host.origin !== origin || !/^[\w-]{43}$/.test(invite)) return this.close();
    box.createEl("h3", {text:"Connect this vault for sync?"});
    box.createEl("p", {text:plugin.app.vault.getName() + " → " + host.origin});
    box.createEl("p", {text:"Compare the address with your computer. Only continue if you requested this invitation. Sync can replace files and update plugin code."});
    if (plugin.settings.token || Object.keys(plugin.settings.syncBase || {}).length) {
      box.createEl("p", {text:"Already configured. Disconnect the old server first."});
      return;
    }
    new Setting(box).addButton(b => b.setButtonText("Request access").onClick(async () => {
      b.setDisabled(true);
      try {
        const grant = await pairedRequest(origin, "/pair", "POST", {invite});
        if (!/^device-[\w-]{43}$/.test(grant.token) || !/^[0-9]{8}$/.test(grant.code)) throw Error();
        box.createEl("p", {text:"Enter this code on your computer: " + grant.code});
        new Setting(box).addButton(button => button.setButtonText("Finish after approval").onClick(async () => {
          try {
            const check = await pairedRequest(origin, "/check", "GET", null, grant.token);
            if (!check.ok || plugin.settings.token) throw Error();
            const updated = {...plugin.settings, pairedOrigin:origin, token:grant.token};
            await plugin.saveData(updated);
            plugin.settings = updated;
            new Notice("Device connected. Start sync manually.");
            this.close();
          } catch { new Notice("Check the approval on your computer and try again."); }
        }));
      } catch { new Notice("Pairing failed. Check HTTPS and request a new invitation."); }
    }));
  }
  onClose() { this.contentEl.empty(); }
}

class PlaceModal extends Modal {
  constructor(app, file, items, onApply) {
    super(app);
    this.items = items;
    this.onApply = onApply;
    this.chosen = new Set();
  }

  onOpen() {
    const { contentEl } = this;
    contentEl.createEl("h3", { text: "Куда положить" });
    this.items.forEach((it, i) => {
      const where = it.action === "имя" ? "«" + it.title + "»"
        : it.action === "переместить" ? it.source + " → " + it.target
        : (it.action === "новый" ? "новый " : "") + it.target + (it.section ? " § " + it.section : "");
      new Setting(contentEl)
        .setName(it.kind + " → " + where)
        .setDesc(it.why)
        .addToggle((t) => t.setValue(false).onChange((v) => { v ? this.chosen.add(i) : this.chosen.delete(i); }));
    });
    new Setting(contentEl).addButton((b) => b.setButtonText("Разложить отмеченное").setCta().onClick(() => {
      const chosen = this.items.filter((_, i) => this.chosen.has(i));
      this.close();
      if (chosen.length) this.onApply(chosen);
    }));
  }

  onClose() {
    this.contentEl.empty();
  }
}

class SettingsTab extends PluginSettingTab {
  constructor(app, plugin) {
    super(app, plugin);
    this.plugin = plugin;
  }

  display() {
    const { containerEl } = this;
    const s = this.plugin.settings;
    const save = () => this.plugin.saveData(s);
    containerEl.empty();
    if (s.pairedOrigin) {
      new Setting(containerEl).setName("Paired for sync").setDesc(s.pairedOrigin)
        .addButton(b => b.setButtonText("Disconnect").onClick(async () => {
          if (this.plugin.syncing || !window.confirm("Remove local pairing and sync history? Revoke access on your computer too.")) return;
          delete s.pairedOrigin;
          s.token = "";
          s.syncBase = {};
          await save();
          this.display();
        }));
    } else {
      new Setting(containerEl)
        .setName("Адрес сервера")
        .setDesc("Запасное поле: общий адрес для всех устройств — server_url в lifeos.yaml, он главнее. Печатает lifeos/server/install.sh.")
        .addText((t) => t.setPlaceholder(CFG.serverUrl || "").setValue(s.endpoint).onChange((v) => { s.endpoint = v.trim(); save(); }));
      new Setting(containerEl)
        .setName("Токен")
        .setDesc("Из ~/.config/lifeos/token на Маке.")
        .addText((t) => { t.inputEl.type = "password"; t.setValue(s.token).onChange((v) => { s.token = v.trim(); save(); }); });
    }
    new Setting(containerEl)
      .setName("Имя устройства")
      .setDesc("Входит в имя чата и списка задач («tasks/Задачи — <имя>.md»). Пусто — «" + (Platform.isMobile ? "телефон" : "мак") + "».")
      .addText((t) => t.setValue(s.device).onChange((v) => { s.device = v.trim(); save(); }));
    new Setting(containerEl)
      .setName("Папка чатов")
      .setDesc("Куда «Новый чат» кладёт заметки. Вне git и вне анализа — chat/ в .gitignore.")
      .addText((t) => t.setValue(s.folder).onChange((v) => { s.folder = v.trim() || DEFAULTS.folder; save(); }));
    new Setting(containerEl)
      .setName("Подпись модели")
      .setDesc("Заголовок ответа: > [!ai] <подпись>. Тип ai не меняется — по нему анализ вырезает ответы.")
      .addText((t) => t.setValue(s.model).onChange((v) => { s.model = v.trim() || DEFAULTS.model; save(); }));
    new Setting(containerEl)
      .setName("Модель")
      .setDesc("Claude — через сервер на Маке (дома, Мак не спит). DeepSeek — прямо с устройства: Мак не нужен, для простого — задачи, найти, разложить.")
      .addDropdown((d) => d.addOption("claude", "Claude (Мак)").addOption("deepseek", "DeepSeek")
        .setValue(s.provider || "claude").onChange((v) => { s.provider = v; save(); }));
    new Setting(containerEl)
      .setName("Ключ DeepSeek")
      .setDesc("Отдельный ключ Обсерватории с platform.deepseek.com. Хранится только в настройках этого устройства.")
      .addText((t) => { t.inputEl.type = "password"; t.setValue(s.deepseekKey || "").onChange((v) => { s.deepseekKey = v.trim(); save(); }); });
    new Setting(containerEl)
      .setName("Статистика сервера")
      .setDesc("Запасное поле: общий адрес — stats_url в lifeos.yaml, он главнее. Ходит туда само устройство — Мак не нужен.")
      .addText((t) => t.setPlaceholder(CFG.statsUrl || "").setValue(s.statsUrl || "").onChange((v) => { s.statsUrl = v.trim(); save(); }));
    new Setting(containerEl)
      .setName("Токен статистики")
      .setDesc("Печатает lifeos/stats-server/deploy.sh --pervyy; на Маке — в ~/.config/lifeos/stats-token.")
      .addText((t) => { t.inputEl.type = "password"; t.setValue(s.statsToken || "").onChange((v) => { s.statsToken = v.trim(); save(); }); })
      .addButton((b) => b.setButtonText("Обновить").onClick(() => this.plugin.refreshServer()));
    new Setting(containerEl)
      .setName("Проверить связь")
      .addButton((b) => b.setButtonText("Проверить").onClick(async () => {
        try {
          await this.plugin.request("GET", "/check");
          new Notice("Обсерватория: Мак на связи");
        } catch (e) {
          new Notice("Обсерватория: " + e.message, 8000);
        }
      }));
  }
}
