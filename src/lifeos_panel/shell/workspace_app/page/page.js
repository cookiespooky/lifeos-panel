// Отрисовка страниц оболочки (порт страниц, другой источник, чем оболочка). Данные — по запросу у сервера
// (/api/page, /api/data, /api/vault/*); наружу — только postMessage оболочке: открыть заметку, перейти, действие.
'use strict';
(function () {
  const root = document.getElementById('root');
  const Q = new URLSearchParams(location.search);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const tell = (msg) => parent.postMessage(msg, '*');
  // Новая заметка — редактор оболочки (во входящие, текст пишет человек); страница только просит его открыть.
  // В Obsidian те же карточки открывают новую заметку Obsidian — это act плагина, не этот.
  const newNote = () => tell({ type: 'workspace-new' });

  // Карточки без пустот, как в Pinterest (Автор, 05.11): в .blocks и .alerts строка сетки — 1px, каждая карточка
  // занимает столько строк, какой она высоты, и встаёт вплотную под верхнюю. Порядок — слева направо, как был; wide и
  // дашборд — по-прежнему на всю ширину. Высота меняется (пришли данные, свернули календарь, другая ширина) —
  // место пересчитывается само. Без скрипта остаётся обычная сетка.
  const PACK = '.blocks, .alerts';
  const fit = (it) => {
    const g = it.parentElement;
    if (!g || !g.classList.contains('packed')) return;
    const h = it.getBoundingClientRect().height;
    const gap = parseFloat(getComputedStyle(g).columnGap) || 0;
    it.style.gridRowEnd = 'span ' + Math.max(1, Math.ceil(h ? h + gap : 0));
  };
  const sizes = new ResizeObserver((all) => all.forEach((e) => fit(e.target)));
  const pack = () => root.querySelectorAll(PACK).forEach((g) => {
    g.classList.add('packed');
    for (const it of g.children) if (!it.dataset.packed) { it.dataset.packed = '1'; sizes.observe(it); fit(it); }
  });
  new MutationObserver((recs) => {
    for (const r of recs) for (const n of r.removedNodes) {   // ушедшие карточки больше не отслеживаются
      if (n.nodeType !== 1) continue;
      if (n.dataset.packed) sizes.unobserve(n);
      n.querySelectorAll('[data-packed]').forEach((x) => sizes.unobserve(x));
    }
    pack();
  }).observe(root, { childList: true, subtree: true });

  // Последние данные страницы — копия в памяти браузера (решение владельца 05.11: «Сегодня» открывается сразу со старыми
  // данными и обновляется у него на глазах). Только ответы /api/page и /api/data; стирается при выходе (workspace-forget).
  const MEM = 'workspace.data.';
  const mem = {
    get(url) { try { return JSON.parse(localStorage.getItem(MEM + url)); } catch { return null; } },
    set(url, v) { try { localStorage.setItem(MEM + url, JSON.stringify({ at: Date.now(), v })); } catch { /* полна или запрещена — без копии */ } },
    forget() { try { Object.keys(localStorage).filter((k) => k.startsWith(MEM)).forEach((k) => localStorage.removeItem(k)); } catch { /* нет доступа */ } },
  };
  const KEEP = /^\/api\/(page|data)\?(?!view=task&)/;          // карточка задачи — всегда свежая, без копии
  class Offline extends Error {}                       // связи нет: карточка остаётся на копии, а не на ошибке
  // Keep the frame on its original URL. A first visit can otherwise navigate through
  // a redirect while the service worker takes control and never finish loading on iOS.
  let authorizing;
  function authorize() {
    if (authorizing) return authorizing;
    const channel = new MessageChannel();
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 35000);
    authorizing = new Promise((resolve, reject) => {
      const fail = () => reject(new Error('Не удалось открыть страницу. Повторите попытку.'));
      ctl.signal.addEventListener('abort', fail, {once:true});
      channel.port1.onmessage = async ({data}) => {
        if (!data?.ticket) return fail();
        try {
          const result = await fetch('/auth', {method:'POST', headers:{'X-Workspace':'1'},
            body:data.ticket, cache:'no-store', redirect:'error', signal:ctl.signal});
          if (result.ok) resolve(); else fail();
        } catch { fail(); }
      };
      parent.postMessage({type:'workspace-auth'}, '*', [channel.port2]);
    }).finally(() => {
      clearTimeout(timer);
      channel.port1.close();
      authorizing = null;
    });
    return authorizing;
  }
  const fetchJSON = async (url, retry = true) => {
    let r;
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 15000);
    try {
      r = await fetch(url, { signal: ctl.signal });
      const d = await r.json().catch(() => ({}));
      if (r.status === 401) {
        if (!retry || parent === window) throw new Error('Войдите в панель и откройте страницу заново.');
        clearTimeout(timer);
        await authorize();
        return fetchJSON(url, false);
      }
      if ([502, 503, 504].includes(r.status)) throw new Offline('Мак не отвечает');
      if (!r.ok) throw new Error(d.error || r.statusText);
      if (KEEP.test(url)) mem.set(url, d);
      return d;
    } catch (e) {
      if (e.name === 'AbortError' || e instanceof TypeError) throw new Offline('Мак не отвечает');
      throw e;
    } finally { clearTimeout(timer); }
  };
  // Проход — одна отрисовка страницы: из копии (fresh = false: есть копия — она, нет — сеть) или свежая (только сеть).
  // Данные пульта (view=tasks) — одни на проход: их делят все его карточки.
  const pass = (fresh, cacheOnly = false) => {
    const p = { fresh, cacheOnly, pult: null, at: 0 };
    p.get = (url) => {
      const c = !fresh && KEEP.test(url) && mem.get(url);
      if (c) { p.at = p.at ? Math.min(p.at, c.at) : c.at; return Promise.resolve(c.v); }
      if (cacheOnly) return Promise.reject(new Error('Not cached'));
      return fetchJSON(url);
    };
    return p;
  };

  // полоска над страницей: «данные от 10:21 · обновляю…», без связи — «данные от 10:21»
  function stale(text, retry) {
    let bar = document.getElementById('stale');
    if (!text) return bar?.remove();
    if (!bar) { bar = document.createElement('div'); bar.id = 'stale'; bar.className = 'ws-stale'; bar.setAttribute('role', 'status'); document.body.prepend(bar); }
    bar.innerHTML = esc(text) + (retry ? ' · <button type="button">Повторить</button>' : '');
    bar.querySelector('button')?.addEventListener('click', () => location.reload());
  }
  // дайджест идёт (оболочка шлёт workspace-digest): строка со спиннером над страницей — что он сейчас делает
  let digest = '';
  function drawDigest() {
    let bar = document.getElementById('digest-bar');
    if (!digest) return bar?.remove();
    if (!bar) { bar = document.createElement('div'); bar.id = 'digest-bar'; bar.className = 'ws-digest'; bar.setAttribute('role', 'status'); document.body.prepend(bar); }
    bar.innerHTML = '<span class="ws-spin" aria-hidden="true"></span>Дайджест: ' + esc(digest) + ' — виджеты обновятся сами';
  }

  // Потянуть вниз от верха страницы — свежие данные в те же карточки, как в браузере на телефоне (Автор, 09.11).
  // Знак растёт с пальцем; дотянули до PULL — «отпустите», отпустили — «обновляю…» до конца прохода.
  const PULL = 64;
  let pullY = null, pullD = 0, pulling = false;
  const pullEl = () => {
    let el = document.getElementById('pull');
    if (!el) { el = document.createElement('div'); el.id = 'pull'; el.className = 'ws-pull'; el.setAttribute('aria-hidden', 'true'); document.body.prepend(el); }
    return el;
  };
  const top0 = () => (document.scrollingElement || document.documentElement).scrollTop <= 0;
  addEventListener('touchstart', (e) => {
    pullY = !pulling && e.touches.length === 1 && top0() && !document.querySelector('.task-pop') ? e.touches[0].clientY : null;
    pullD = 0;
  }, { passive: true });
  addEventListener('touchmove', (e) => {
    if (pullY === null) return;
    pullD = Math.max(0, (e.touches[0].clientY - pullY) / 2);
    if (!pullD || !top0()) { pullD = 0; document.getElementById('pull')?.remove(); return; }
    const el = pullEl();
    el.style.height = Math.min(pullD, PULL + 16) + 'px';
    el.classList.toggle('is-ready', pullD >= PULL);
    el.innerHTML = '<span class="ws-arrow">↓</span>' + (pullD >= PULL ? 'отпустите — обновлю' : 'потяните, чтобы обновить');
  }, { passive: true });
  addEventListener('touchend', async () => {
    const go = pullY !== null && pullD >= PULL;
    pullY = null;
    if (!go) return document.getElementById('pull')?.remove();
    pulling = true;
    const el = pullEl();
    el.style.height = PULL + 'px';
    el.innerHTML = '<span class="ws-spin"></span>обновляю…';
    try { await again(); } catch (e) { toast(e.message); } finally { pulling = false; el.remove(); }
  }, { passive: true });

  const hhmm = (t) => {
    const d = new Date(t), today = new Date().toDateString() === d.toDateString();
    return d.toLocaleString('ru-RU', today ? { hour: '2-digit', minute: '2-digit' } : { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  };

  // Связь с пультом — от оболочки (workspace-link): строкой в карточке «Сервер», а не отдельным режимом (Автор, 08.11).
  // Свежие данные не пришли — страница остаётся на копии (behind — её время) и берёт свежие, когда связь вернётся.
  let LINK = { ok: null, at: 0, why: '' }, behind = 0, failed = false;
  const linkRows = new Set();
  function drawLink(el) {
    const on = LINK.ok;
    el.className = 'ws-link' + (on === false ? ' is-bad' : on ? ' is-ok' : '');
    const text = on === false ? 'Пульт: нет связи' + (LINK.at ? ' с ' + hhmm(LINK.at) : '') + ' — ' + LINK.why
      : on ? 'Пульт на связи' : 'Пульт: проверяю связь…';
    el.innerHTML = '<span class="ws-dot" aria-hidden="true"></span><span>' + esc(text) + (behind ? ' · данные страницы от ' + esc(hhmm(behind)) : '') + '</span>';
  }
  const drawLinks = () => { for (const el of linkRows) if (el.isConnected) drawLink(el); else linkRows.delete(el); };
  const baseServerCard = window.serverCard;           // карточка плагина; строка связи — первой под заголовком
  if (typeof baseServerCard === 'function') {
    window.serverCard = (data, a) => {
      const c = baseServerCard(data, a), row = document.createElement('div');
      linkRows.add(row);
      drawLink(row);
      (c.querySelector('.lod-card-head') || c.firstChild)?.after(row);
      return c;
    };
  }

  const toast = (text) => {
    const t = document.getElementById('toast');
    t.textContent = text;
    t.classList.add('is-on');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => t.classList.remove('is-on'), 3500);
  };

  // --- Markdown: заголовки, списки и задачи, цитаты и выноски, код, таблицы, ссылки [[…]] ---
  function inline(s) {
    return esc(s)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
      .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>')
      .replace(/~~([^~]+)~~/g, '<s>$1</s>')
      // ![[папка/files/фото.png]] — путём: картинка прямо в тексте (через «Хранилище», только чтение); остальное — ссылкой
      .replace(/!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]/g, (m, n) => /\//.test(n) && /\.(png|jpe?g|gif|webp)$/i.test(n)
        ? `<a class="wl embed" data-note="${n}"><img src="/api/vault/raw?f=${encodeURIComponent(n.replace(/&amp;/g, '&'))}" alt="${n}" loading="lazy"></a>`
        : `<a class="wl" data-note="${n}">${n.split('/').pop()}</a>`)
      .replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (m, n, a) => `<a class="wl" data-note="${n}">${a || n.split('/').pop()}</a>`)
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  }
  function md(text) {
    const lines = String(text || '').replace(/^---\n[\s\S]*?\n---\n?/, '').replace(/%%[\s\S]*?%%/g, '').split('\n');   // %%…%% — комментарий Obsidian
    const out = [];
    for (let i = 0; i < lines.length;) {
      const l = lines[i];
      if (/^```/.test(l)) {
        const code = [];
        for (i++; i < lines.length && !/^```/.test(lines[i]); i++) code.push(lines[i]);
        out.push('<pre><code>' + esc(code.join('\n')) + '</code></pre>');
        i++;
        continue;
      }
      const h = l.match(/^(#{1,6})\s+(.*)$/);
      if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
      if (/^\s*(---|\*\*\*)\s*$/.test(l)) { out.push('<hr>'); i++; continue; }
      if (/^>/.test(l)) {
        const q = [];
        for (; i < lines.length && /^>/.test(lines[i]); i++) q.push(lines[i].replace(/^>\s?/, ''));
        const call = q[0] && q[0].match(/^\[!(\w+)\][+-]?\s*(.*)$/);
        out.push(call ? `<aside class="callout c-${esc(call[1])}"><div class="callout-title">${inline(call[2] || call[1])}</div>${md(q.slice(1).join('\n'))}</aside>`
          : `<blockquote>${md(q.join('\n'))}</blockquote>`);
        continue;
      }
      if (/^\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
        const row = (r) => r.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'));   // `\|` — черта внутри ячейки ([[путь\|подпись]])
        const head = row(l);
        const body = [];
        for (i += 2; i < lines.length && /^\|.*\|\s*$/.test(lines[i]); i++) body.push(row(lines[i]));
        out.push('<div class="table"><table><thead><tr>' + head.map((c) => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>'
          + body.map((r) => '<tr>' + r.map((c) => `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table></div>');
        continue;
      }
      if (/^\s*([-*]|\d+\.)\s/.test(l)) {
        const items = [];
        for (; i < lines.length && /^\s*([-*]|\d+\.)\s/.test(lines[i]); i++) {
          const m = lines[i].match(/^(\s*)([-*]|\d+\.)\s+(\[( |x|-)\]\s+)?(.*)$/);
          const depth = Math.min(4, Math.floor(m[1].replace(/\t/g, '    ').length / 2));
          items.push(`<li style="margin-left:${depth * 1.2}em"${m[4] ? ` class="task${m[4] !== ' ' ? ' is-done' : ''}"` : ''}>`
            + (m[4] ? `<span class="box">${m[4] === 'x' ? '✓' : m[4] === '-' ? '–' : ''}</span>` : '') + inline(m[5]) + '</li>');
        }
        out.push('<ul>' + items.join('') + '</ul>');
        continue;
      }
      if (!l.trim()) { i++; continue; }
      const para = [];
      for (; i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|>|\s*([-*]|\d+\.)\s|\|)/.test(lines[i]); i++) para.push(lines[i]);
      if (!para.length) { out.push(`<p>${inline(l)}</p>`); i++; continue; }
      out.push('<p>' + para.map(inline).join('<br>') + '</p>');
    }
    return out.join('');
  }

  document.addEventListener('click', (e) => {
    const ed = e.target.closest('[data-edit]');              // править заметку — редактор оболочки, здесь только чтение
    if (ed) return tell({ type: 'workspace-edit', path: ed.dataset.edit });
    if (e.target.closest('[data-new]')) return newNote();
    const a = e.target.closest('[data-note]');
    if (!a) return;
    e.preventDefault();
    tell({ type: 'workspace-open', name: a.dataset.note });
  });

  // --- карточки пульта Obsidian: те же функции плагина, что в Obsidian ---
  const pultLoad = (p) => (p.pult = p.pult || p.get('/api/data?view=tasks'));
  const blocks = [];                                   // {el, b} — карточки страницы: свежие данные приходят в них же
  const PULT = (b) => ['dashboard', ...Object.keys(CARDS)].includes(b.view);
  const waiting = [];                                  // кнопки «обновить», которые ждут ответа оболочки: [действие, finish]
  // Действие делает оболочка; ответ — workspace-done с тем же action и error, если не вышло. Успех — этап
  // «перерисовываю…», пока карточки берут свежие данные (оболочка шлёт workspace-data раньше done); ошибка — броском,
  // её покажет кнопка в карточке.
  function ask(action, progress) {
    tell({ type: 'workspace-action', action });
    return new Promise((resolve, reject) => {
      const t = setTimeout(() => finish({ error: 'Мак не ответил за минуту' }), 60000);
      const finish = async (m) => {
        clearTimeout(t);
        const i = waiting.findIndex((w) => w[1] === finish);
        if (i >= 0) waiting.splice(i, 1);
        if (m && m.error) return reject(new Error(m.error));
        if (progress) progress('перерисовываю…');
        await redrawn;
        resolve();
      };
      waiting.push([action, finish]);
    });
  }
  // Свежие данные — в те же карточки, страница не перезагружается. only = 'pult' — только карточки пульта (после
  // «обновить»: их данные и поменялись), иначе все. Частые просьбы подряд сливаются в одну (150 мс).
  let redrawing = null, redrawn = Promise.resolve(), redrawEnd = null, redrawAll = false;
  function redraw(only) {
    clearTimeout(redrawing);
    if (only !== 'pult') redrawAll = true;
    if (!redrawEnd) redrawn = new Promise((r) => { redrawEnd = r; });   // ждущий «обновить» узнает, когда дорисовано
    redrawing = setTimeout(async () => {
      const end = redrawEnd, all = redrawAll;
      redrawEnd = null;
      redrawAll = false;
      try { await refreshPage(all ? null : PULT); } finally { end(); }
    }, 150);
    return redrawn;
  }
  function build(d) {                                  // данные pult.js → вид, который ждут карточки плагина
    setConfig(d.config);
    const tasks = [];
    for (const r of d.tasks) {
      const t = parseTaskLine(r.raw);
      if (t && taskText(t)) tasks.push(Object.assign(t, { path: r.file.replace(/\.md$/, ''), file: r.file, line: r.line, raw: r.raw }));
    }
    const days = {};
    const at = (iso) => (days[iso] = days[iso] || {});
    for (const t of tasks) {
      { const w = t.day || t.due; if (w) (at(w).due = at(w).due || []).push(t); }
      if (t.doneDate) (at(t.doneDate).done = at(t.doneDate).done || []).push(t);
    }
    const dayOf = (p) => (p.split('/').pop().match(/^(\d{4}-\d{2}-\d{2})/) || [])[1];
    for (const p of d.journal || []) if (dayOf(p)) at(dayOf(p)).journal = p;
    for (const p of d.chats || []) if (dayOf(p)) (at(dayOf(p)).chats = at(dayOf(p)).chats || []).push(p);
    let finance = null;
    if (d.finance) {
      finance = parseFinance(d.finance.text, d.finance.path.replace(/\.md$/, ''));
      for (const o of finance.oneoff || []) if (o.date) (at(o.date).money = at(o.date).money || []).push({ title: o.what, amount: o.amount, path: CFG.financeView || finance.source });
    }
    return { today: d.today, tasks, days, finance, server: liveServer(d.server), deepseek: d.deepseek, deepseekKey: d.deepseekKey };
  }
  // Свежее с сервиса статистики — от оболочки (workspace-stats: её опрос, без Мака): полный ответ новее снимка Мака —
  // берётся он; жизненные показатели — всегда самые свежие из двух.
  let LIVE = { stats: null, health: null };
  function liveServer(snap) {
    let s = snap;
    if (LIVE.stats && (!s || (LIVE.stats.collected || 0) > (s.collected || 0))) s = LIVE.stats;
    const hl = [s && s.health, LIVE.health].filter(Boolean).sort((a, b) => (b.at || 0) - (a.at || 0))[0];
    return s ? Object.assign({}, s, hl ? { health: hl } : {}) : s;
  }
  // --- задача: карточка и правка её строки (решение владельца 10.11). Пишет сервер оболочки (tasks.py): страница
  // просит оболочку, та — сервер; без связи правка ждёт в очереди телефона. Перетаскивания нет.
  let taskRid = 0;
  const taskWait = new Map();
  function taskAsk(op, t, change) {
    return new Promise((ok, bad) => {
      const rid = ++taskRid;
      const timer = setTimeout(() => { taskWait.delete(rid); bad(new Error('Мак не ответил за минуту')); }, 60000);
      taskWait.set(rid, (m) => { clearTimeout(timer); taskWait.delete(rid); if (m.error) bad(new Error(m.error)); else ok(m.result || {}); });
      tell({ type: 'workspace-task', rid, op, task: { file: t.file, line: t.line, raw: t.raw }, change });
    });
  }
  // «Это я» на карточке нового входа — отмечает оболочка (/api/login/mark), ответ — той же странице
  const loginWait = new Map();
  function loginAsk(id) {
    return new Promise((ok, bad) => {
      const rid = ++taskRid;
      const timer = setTimeout(() => { loginWait.delete(rid); bad(new Error('Мак не ответил за минуту')); }, 60000);
      loginWait.set(rid, (m) => { clearTimeout(timer); loginWait.delete(rid); if (m.error) bad(new Error(m.error)); else ok(m.result || {}); });
      tell({ type: 'workspace-login', op: 'mine', id, rid });
    });
  }
  const PRIO = [['high', '⏫ главное'], ['medium', '🔼 повыше'], ['', 'обычный'], ['low', '🔽 потом']];
  const PROP = { who: 'кто', about: 'о чём', deal: 'сделка', kind: 'вид', source: 'источник', basis: 'основание' };
  async function taskCard(t0) {
    document.querySelector('.task-pop')?.remove();
    const pop = document.createElement('div');
    pop.className = 'task-pop';
    pop.innerHTML = '<div class="task-sheet card" role="dialog" aria-modal="true" aria-label="Задача"><div class="ws-loader" role="status">Загрузка…</div></div>';
    document.body.append(pop);
    const sheet = pop.firstChild;
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    const close = () => { pop.remove(); removeEventListener('keydown', onKey); };
    addEventListener('keydown', onKey);
    pop.addEventListener('click', (e) => { if (e.target === pop || e.target.closest('[data-close]') || e.target.closest('[data-note]')) close(); });
    let cur = { file: t0.file, line: t0.line, raw: t0.raw };
    let info;
    try {
      info = await fetchJSON('/api/data?view=task&params=' + encodeURIComponent(JSON.stringify(cur)));
      cur = { file: info.file, line: info.line, raw: info.raw };
    } catch (e) {                                       // без связи — то, что есть в строке; свойства заметки не видны
      info = { file: cur.file, raw: cur.raw, task: parseTaskLine(cur.raw), note: null, can_note: false, today: isoDay(new Date()), off: e.message };
    }
    const say = (text, bad) => { const s = sheet.querySelector('.task-say'); if (s) { s.textContent = text; s.classList.toggle('is-bad', !!bad); } };
    async function save(change) {
      say('сохраняю…');
      try {
        const r = await taskAsk('set', cur, change);
        if (r.queued) {                                 // ждёт связи: показать, как будет
          const t = info.task;
          for (const [k, v] of Object.entries(change)) {
            if (k === 'done') { t.done = !!v; t.open = !v; t.status = v ? 'x' : ' '; }
            else if (k === 'time') { const m = String(v).match(/^(\d{1,2}:\d{2})(?:\s*[-–]\s*(\d{1,2}:\d{2}))?$/); t.time = m ? m[1].padStart(5, '0') : null; t.end = m && m[2] ? m[2].padStart(5, '0') : null; }
            else t[k] = v || null;
          }
          draw();
          return say('без связи — уйдёт, когда Мак ответит');
        }
        cur = { file: r.file, line: r.line, raw: r.raw };
        info.task = parseTaskLine(r.raw);
        draw();
        say('сохранено');
      } catch (e) { draw(); say(e.message, true); }
    }
    function draw() {
      const t = info.task;
      const note = info.note;
      const state = t.open ? 'открыта' : t.cancelled ? 'отменена ' + (t.cancelled_date || '') : 'сделана ' + (t.done_date || '');
      const props = note ? Object.entries(PROP).filter(([k]) => note.props[k]).map(([k, name]) =>
        `<dt>${esc(name)}</dt><dd>${(Array.isArray(note.props[k]) ? note.props[k] : [note.props[k]]).map((v) => inline(String(v))).join(', ')}</dd>`).join('') : '';
      sheet.innerHTML = `<header class="task-head"><label class="task-check"><input type="checkbox" ${t.open ? '' : 'checked'} ${t.cancelled ? 'disabled' : ''} aria-label="сделано"></label>`
        + `<h2>${inline(t.text)}</h2><button type="button" class="task-x" data-close aria-label="закрыть">×</button></header>`
        + `<dl class="task-fields">`
        + `<dt>день</dt><dd><input type="date" name="day" value="${esc(t.day || '')}">${t.day === info.today ? '' : ' <button type="button" data-today>на сегодня</button>'}</dd>`
        + `<dt>время</dt><dd><input name="time" inputmode="numeric" placeholder="10:30 или 10:30-11:00" value="${esc(t.time ? t.time + (t.end ? '-' + t.end : '') : '')}"></dd>`
        + `<dt>срок</dt><dd><input type="date" name="due" value="${esc(t.due || '')}"></dd>`
        + `<dt>приоритет</dt><dd><select name="priority">${PRIO.map(([v, n]) => `<option value="${v}"${(t.priority || '') === v ? ' selected' : ''}>${n}</option>`).join('')}</select></dd>`
        + (t.tags.length ? `<dt>теги</dt><dd>${t.tags.map((g) => '#' + esc(g)).join(' ')}</dd>` : '')
        + `<dt>статус</dt><dd>${esc(state)}</dd>`
        + props
        + `<dt>где</dt><dd><a class="wl" data-note="${esc(info.file)}">${esc(info.file.replace(/\.md$/, ''))}</a></dd></dl>`
        + (note && note.text ? `<div class="md task-note">${md(note.text)}</div>` : '')
        + `<footer class="task-foot">`
        + (info.can_note ? '<button type="button" data-task-make>Создать заметку</button>' : '')
        + (note ? '<button type="button" data-task-edit>Изменить заметку</button>' : '')
        + `<small class="task-say">${esc(info.off ? 'без связи: ' + info.off : '')}</small></footer>`;
      sheet.querySelector('.task-check input').onchange = (e) => save({ done: e.target.checked });
      for (const el of sheet.querySelectorAll('[name]')) el.onchange = () => {
        const v = el.value.trim();
        if (el.name === 'time' && v && !(t.day || sheet.querySelector('[name=day]').value)) return say('время без дня ничего не значит — сначала день', true);
        save({ [el.name]: v });
      };
      const today = sheet.querySelector('[data-today]');
      if (today) today.onclick = () => save({ day: info.today });
      const make = sheet.querySelector('[data-task-make]');
      if (make) make.onclick = async () => {
        say('создаю заметку…');
        try { await taskAsk('note', cur); close(); } catch (e) { say(e.message, true); }
      };
      const edit = sheet.querySelector('[data-task-edit]');
      if (edit) edit.onclick = () => { tell({ type: 'workspace-edit', path: note.path + '.md' }); close(); };
    }
    draw();
  }
  async function toggleTask(t, on) {
    try {
      const r = await taskAsk('set', t, { done: on });
      if (r.queued) toast('без связи: отметка уйдёт, когда Мак ответит');
      else Object.assign(t, { raw: r.raw, line: r.line });
    } catch (e) { toast(e.message); redraw('pult'); }
  }

  const act = (d) => ({
    open: (p) => /^https?:/.test(p) ? window.open(p, '_blank', 'noopener') : tell({ type: 'workspace-open', name: String(p).split('|')[0] }),
    openToday: () => tell({ type: 'workspace-open', name: d.dailyFolder + '/' + isoDay(new Date()) }),
    openDay: (iso) => tell({ type: 'workspace-open', name: d.dailyFolder + '/' + iso }),
    newChat: () => tell({ type: 'workspace-go', tab: 'chat' }),
    openPage: (id) => tell({ type: 'workspace-go', tab: String(id) }),      // страница оболочки (server_page)
    newNote,
    refreshServer: (progress) => ask('refresh-server', progress),
    refreshDeepseek: (progress) => ask('refresh-deepseek', progress),
    toggleTask,
    openTask: (t) => taskCard(t),
  });
  const CARDS = { server: 'serverCard', site: 'siteCard', deepseek: 'deepseekCard', calendar: 'calendarCard',
    tasks: 'tasksCard', apps: 'activityCard', money: 'financeCard', system: 'systemCard' };

  function problems(list, where) {
    if (!list || !list.length) return;
    const box = document.createElement('details');
    box.className = 'problems';
    box.innerHTML = `<summary>Проверка заметок: ${list.length} ${list.length === 1 ? 'замечание' : list.length < 5 ? 'замечания' : 'замечаний'}</summary><ul>`
      + list.map((p) => `<li><a class="wl" data-note="${esc(p.where.split(':')[0])}">${esc(p.where)}</a> — ${esc(p.what)}</li>`).join('') + '</ul>';
    where.prepend(box);
  }

  // --- представления ---
  const shared = {
    async pult(el, b, p) {
      const d = await pultLoad(p);
      const data = build(d);
      if (!shared.pult.checked) { shared.pult.checked = true; problems(d.problems, root); }
      if (b.view === 'dashboard') return renderDashboard(el, data, act(d));
      const wrap = document.createElement('div');       // стили плагина действуют внутри .lifeos-dash, как у всего пульта
      wrap.className = 'lifeos-dash';
      wrap.append(window[CARDS[b.view]](data, act(d)));
      el.replaceChildren(wrap);
    },
    async notes(el, b, p) {
      const d = await p.get('/api/data?view=notes&params=' + encodeURIComponent(JSON.stringify(b)));
      const head = b.title ? `<h3>${esc(b.title)}</h3>` : '';
      el.innerHTML = `<div class="card">${head}<ul class="notes">` + (d.notes.length ? d.notes.map((n) =>
        `<li><a class="wl" data-note="${esc(n.path)}">${esc(n.title)}</a><small>${esc(n.updated || '')}</small></li>`).join('') : '<li class="ws-empty">пусто</li>')
        + `</ul>${d.total > d.notes.length ? `<p class="ws-empty">ещё ${d.total - d.notes.length}</p>` : ''}</div>`;
      problems(d.problems, el);
    },
    // новый вход извне: нет неотмеченных — карточки нет вовсе; «Это я» и переход отмечает оболочка, страница лишь просит
    async logins(el, b, p) {
      const d = await p.get('/api/data?view=logins&params=' + encodeURIComponent(JSON.stringify(b)));
      el.hidden = !d.logins.length;
      if (!d.logins.length) return el.replaceChildren();
      el.innerHTML = `<div class="card alert t-critical login-new"><h3>Новый вход${d.total > 1 ? ` <small>${d.total}</small>` : ''}</h3><ul class="notes">`
        + d.logins.map((x) => `<li data-login="${esc(x.id)}"><a class="wl" data-open-login="${esc(x.id)}">${esc(x.what)}</a>`
          + `<span class="row"><button type="button" data-mine="${esc(x.id)}">Это я</button>`
          + `<button type="button" data-open-login="${esc(x.id)}">Подробнее</button></span></li>`).join('')
        + (d.total > d.logins.length ? `<li class="ws-empty">и ещё ${d.total - d.logins.length}</li>` : '') + '</ul></div>';
      el.onclick = async (e) => {
        const go = e.target.closest('[data-open-login]'), mine = e.target.closest('[data-mine]');
        if (go) { e.preventDefault(); return tell({ type: 'workspace-login', op: 'open', id: go.dataset.openLogin }); }
        if (!mine) return;
        mine.disabled = true;
        try {
          await loginAsk(mine.dataset.mine);
          mine.closest('li').remove();
          if (!el.querySelector('li[data-login]')) { el.hidden = true; el.replaceChildren(); }
        } catch (err) { toast(err.message); mine.disabled = false; }
      };
    },
    async note(el, b, p) {
      const d = await p.get('/api/data?view=note&params=' + encodeURIComponent(JSON.stringify(b)));
      el.innerHTML = `<div class="card md">${md(d.text)}</div>`;
    },
    // дело компании из `lifeos model`: цифры и тревоги, доска сделок или сводная заметка
    async model(el, b, p) {
      const d = await p.get('/api/data?view=model&params=' + encodeURIComponent(JSON.stringify(b)));
      const link = (id, text) => `<a class="wl" data-note="${esc(id)}">${esc(text)}</a>`;
      if (d.kind === 'md') el.innerHTML = `<div class="card md">${md(d.text)}</div>`;
      else if (d.show === 'board') {
        const cols = (d.stages || []).map((st) => {
          const ds = (d.deals || []).filter((x) => x.stage === st);
          const card = (x) => {
            const marks = [x.forgot && 'забыта', x.late && `просрочено ${x.late}`, x.questions && `вопросов ${x.questions}`,
              x.rules && `регламент ${x.rules}`].filter(Boolean);
            return `<li class="${marks.length ? 'is-flag' : ''}">${link(x.id, x.title)}`
              + `<small>${esc([x.client, x.owner, x.text, x.open ? x.idle + ' дн.' : ''].filter(Boolean).join(' · '))}</small>`
              + (marks.length ? `<span class="marks">${esc(marks.join(' · '))}</span>` : '') + '</li>';
          };
          const done = st === d.won || st === d.lost;
          return `<div class="col${done ? ' is-closed' : ''}"><h3>${esc(st)} <small>${ds.length}</small></h3>`
            + `<ul>${ds.map(card).join('') || '<li class="ws-empty">пусто</li>'}</ul></div>`;
        });
        el.innerHTML = `<div class="board">${cols.join('')}</div>`;
      } else {
        const k = d.kpi || {};
        const rub = (v) => (v || 0).toLocaleString('ru-RU', { maximumFractionDigits: 0 }) + ' ₽';
        // «в работе» — по счетам и строкам, а где их нет — по КП (с пометкой); «выставлены счета» — их неоплаченный
        // остаток (Пример 28.11: «не нам должны, а мы выставили счета»)
        const tiles = [['открытых сделок', k.open],
          [k.pipeline_offer ? `в работе (${rub(k.pipeline_offer)} по КП)` : 'в работе', rub(k.pipeline)],
          ['выставлены счета, не оплачено', rub(k.receivable)],
          ['из них просрочено', rub(k.receivable_late)], ['мы должны', (k.payable || []).map((p) => p.text).join(', ') || 'нет'],
          [`выставлено за ${k.year || ''}` + (k.goal ? ` из ${rub(k.goal)}` : ''), rub(k.invoiced)]];
        const live = (d.alerts || []).filter((a) => a.items && a.items.length);
        const quiet = (d.alerts || []).filter((a) => !a.items || !a.items.length).map((a) => a.title);
        const alert = (a) => `<div class="card alert t-${esc(a.tone)}"><h3>${esc(a.title)} <small>${a.items.length}</small></h3>`
          + (a.hint ? `<p class="ws-empty">${esc(a.hint)}</p>` : '') + '<ul class="notes">' + a.items.map((x) =>
            `<li><span>${link(x.id, x.title)}${x.deal && x.deal !== x.id ? ' · ' + link(x.deal, x.deal.split('/').pop()) : ''}</span><small>${esc(x.meta || '')}</small></li>`).join('') + '</ul></div>';
        // задача со строкой открывается карточкой (правка дня, времени, галочки), без строки — заметкой
        const when = (t) => [t.day ? (t.day === d.today ? 'сегодня' : t.day) + (t.time ? ' ' + t.time : '') : '', t.due ? 'срок ' + t.due : ''].filter(Boolean).join(' · ');
        const tasks = (d.tasks || []).length ? `<div class="card alert"><h3>Задачи и вопросы <small>${d.tasks.length}</small></h3><ul class="notes">`
          + d.tasks.map((t, i) => `<li><span>${esc(t.who || '')} · ${esc(t.kind)} · ${t.line ? `<a class="wl" data-task="${i}">${esc(t.title)}</a>` : link(t.id, t.title)}${t.about ? ' · ' + link(t.about, t.about_title) : ''}</span>`
            + `<small class="${t.over ? 'is-late' : ''}">${esc(when(t))}</small></li>`).join('') + '</ul></div>' : '';
        el.innerHTML = `<p class="ws-empty">на ${esc(d.today)}</p><div class="tiles">`
          + tiles.map(([t, v]) => `<div class="tile"><small>${esc(t)}</small><b>${esc(v ?? '—')}</b></div>`).join('') + '</div>'
          + `<div class="alerts">${live.map(alert).join('')}${tasks}</div>`
          + (quiet.length ? `<p class="ws-empty">Ничего: ${esc(quiet.join(' · '))}</p>` : '');
      }
      el.onclick = (e) => {
        const a = e.target.closest('[data-task]');
        const t = a && (d.tasks || [])[+a.dataset.task];
        if (t) { e.preventDefault(); taskCard({ file: t.id + '.md', line: null, raw: t.line }); }
      };
      problems(d.problems, el);
    },
  };
  const loaded = {};
  const loadView = (name) => (loaded[name] = loaded[name] || new Promise((ok, bad) => {
    const s = document.createElement('script');
    s.src = '/views/' + encodeURIComponent(name) + '.js';
    s.onload = ok;
    s.onerror = () => {
      delete loaded[name];
      s.remove();
      bad(new Error('нет ' + name + '.js'));
    };
    document.head.append(s);
  }));
  window.lifeosViews = window.lifeosViews || {};

  // Карточка рисуется, когда пришли её данные; до того на месте остаётся прежнее. «…» — только если показать нечего
  // (первое открытие, копии нет) и данные не пришли за 150 мс. Свежий проход ставит у карточки спиннер (is-loading);
  // без связи она остаётся на копии и бросает Offline — страница скажет «данные от …».
  async function block(el, b, p) {
    el.className = 'block v-' + b.view;
    el.setAttribute('aria-busy', 'true');
    const dots = setTimeout(() => {
      if (!el.childElementCount && b.view !== 'logins') el.innerHTML = '<div class="ws-loader" role="status">Загрузка…</div>';
    }, 120);
    // у карточки со своей кнопкой «обновить» грузится кнопка (hold) — второй спиннер в углу лишний (19.11)
    if (p.fresh && el.childElementCount && !el.querySelector('.lod-refresh')) el.classList.add('is-loading');
    try {
      if (PULT(b)) return await shared.pult(el, b, p);
      if (shared[b.view]) return await shared[b.view](el, b, p);
      await loadView(b.view);
      const data = await p.get('/api/data?view=' + encodeURIComponent(b.view) + '&params=' + encodeURIComponent(JSON.stringify(b)));
      const draw = window.lifeosViews[b.view];
      if (typeof draw !== 'function') throw new Error(`${b.view}.js не задал lifeosViews['${b.view}']`);
      const box = document.createElement('div');       // своё представление рисует в чистое — и только потом на место
      box.className = 'view';
      await draw(box, data, b, { md, esc, open: (n) => tell({ type: 'workspace-open', name: n }), newNote, toast, ask });
      el.replaceChildren(...box.childNodes);
      problems(data.problems, el);
    } catch (e) {
      // A speculative draw cannot diagnose a live view. Only show errors from the actual request.
      if (p.cacheOnly) return;
      if (e instanceof Offline && el.childElementCount && !el.querySelector('.ws-empty:only-child,.ws-loader')) throw e;
      el.innerHTML = `<div class="card block-error"><b>${esc(b.view)}</b>: ${esc(e.message)}</div>`;
      if (e instanceof Offline) throw e;
    } finally {
      clearTimeout(dots);
      el.removeAttribute('aria-busy');
      el.classList.remove('is-loading');
    }
  }

  // --- три режима ---
  // Страница: заголовок и сегменты (текст и карточки) из /api/page, карточки — каждая сама по себе.
  let shown = null;                                    // сегменты, которые сейчас на экране: поменялись — собрать заново
  function layout(pg) {
    document.title = pg.title;
    root.innerHTML = '';
    blocks.length = 0;
    shared.pult.checked = false;                       // перерисовка — ошибки в заметках показать заново
    if (pg.error) root.insertAdjacentHTML('beforeend', `<div class="problems is-bad">Страница с ошибкой: ${esc(pg.error)}</div>`);
    let grid = null;
    for (const s of pg.segments) {
      if (s.md) { grid = null; root.insertAdjacentHTML('beforeend', `<div class="md">${md(s.md)}</div>`); continue; }
      if (!grid) { grid = document.createElement('div'); grid.className = 'blocks'; root.append(grid); }
      const el = document.createElement('section');
      if (s.block.view === 'dashboard' || s.block.wide) el.style.gridColumn = '1 / -1';
      grid.append(el);
      blocks.push({ el, b: s.block });
    }
    shown = JSON.stringify([pg.title, pg.error, pg.segments]);
  }
  const pageUrl = () => '/api/page?id=' + encodeURIComponent(Q.get('page'));

  // Карточки пульта с кнопкой «обновить» показывают на ней, что их данные грузятся: при открытии, после протягивания,
  // в фоне (Автор, 09.11). Кнопку и её состояние держит плагин (REFRESH, setRefresh в main.js); нажатую человеком
  // кнопку страница не трогает — гасит только то, что зажгла сама.
  function hold(t) {
    if (typeof REFRESH === 'undefined' || typeof setRefresh !== 'function') return;
    for (const k of Object.keys(REFRESH)) {
      const s = REFRESH[k];
      if (t && (s.state === 'idle' || s.ours)) { if (s.text !== t || !s.ours) { setRefresh(k, 'busy', t); REFRESH[k].ours = true; } }
      else if (!t && s.ours) setRefresh(k, 'idle');
    }
  }

  // Один свежий проход по странице: каждая карточка подменяется своим ответом, как только он пришёл. which — какие
  // карточки (по умолчанию все; сначала проверяется, не поменялась ли сама страница). Без связи — копия и «данные от …».
  // Просьба посреди прохода (данные поменялись, пока шёл) — один следующий проход после него, а не потеря и не очередь.
  let refreshing = null, queued = null, queuedAll = false;
  function refreshPage(which) {
    if (refreshing) {
      queuedAll = queuedAll || !which;
      return (queued = queued || refreshing.catch(() => {}).then(() => {
        const all = queuedAll;
        queued = null;
        queuedAll = false;
        return refreshPage(all ? null : PULT);
      }));
    }
    refreshing = onePass(which).finally(() => { refreshing = null; });
    return refreshing;
  }
  function onePass(which) {
    const p = pass(true);
    return (async () => {
      const at = behind || (mem.get(pageUrl()) || {}).at || 0;    // полоска — только при открытии из копии и без связи
      if (blocks.some(({ b }) => PULT(b) && (!which || which(b)))) hold('загружаю…');
      const jobs = [];
      let off = false;
      try {
        if (!which) {
          const pg = await p.get(pageUrl());
          if (JSON.stringify([pg.title, pg.error, pg.segments]) !== shown) {   // страницу поменяли — собрать заново
            layout(pg);
            const q = pass(false, true);                      // новые карточки — сначала из копии, если она есть
            if (at) await Promise.allSettled(blocks.map(({ el, b }) => block(el, b, q)));
          }
        }
        for (const { el, b } of blocks) if (!which || which(b)) jobs.push(block(el, b, p));
        const got = await Promise.allSettled(jobs);
        off = got.some((g) => g.status === 'rejected' && g.reason instanceof Offline);
      } catch (e) {
        if (!(e instanceof Offline)) throw e;
        off = true;
      } finally {
        hold('');
      }
      behind = off ? at || Date.now() : 0;
      stale(off ? `данные от ${hhmm(behind)}` : '');
      drawLinks();
    })();
  }

  // Check the page definition before loading view scripts. An older layout may reference
  // a removed module. On a slow connection keep cached data usable while the request runs.
  let opening = false;
  async function openPage() {
    opening = true;
    const c = mem.get(pageUrl());
    let timer;
    try {
      const current = pass(true);
      const request = current.get(pageUrl());
      if (c) {
        const first = await Promise.race([request, new Promise(resolve => {
          timer = setTimeout(() => resolve(null), 400);
        })]);
        if (!first) await showCopy(c);
      }
      const page = await request;
      if (JSON.stringify([page.title, page.error, page.segments]) !== shown) {
        layout(page);
        if (c) await showCopy(c);
      }
      const results = await Promise.allSettled(blocks.map(({el, b}) => block(el, b, current)));
      const offline = results.some(x => x.reason instanceof Offline);
      behind = offline && c ? c.at : 0;
      stale(behind ? 'Данные от ' + hhmm(behind) : '');
    } catch (error) {
      if (!c || !(error instanceof Offline)) throw error;
      if (!shown) await showCopy(c);
      for (const {el, b} of blocks) {
        if (b.view !== 'logins' && !el.hidden && (!el.childElementCount || el.querySelector('.ws-loader')))
          el.innerHTML = '<p class="ws-empty">Нет сохранённых данных для этого блока.</p>';
      }
      behind = c.at;
      stale('Данные от ' + hhmm(behind), true);
    } finally {
      clearTimeout(timer);
      opening = false;
    }
  }

  async function showCopy(c) {
    if (!shown) layout(c.v);
    const cached = pass(false, true);
    await Promise.allSettled(blocks.map(({el, b}) => block(el, b, cached)));
    if (cached.at) stale('Обновляю данные…');
  }

  async function note(path) {
    const d = await fetchJSON('/api/vault/file?f=' + encodeURIComponent(path));
    document.title = d.name;
    // Свойства как в Obsidian: служебные (d.meta — created, updated, position…) спрятаны, список — пунктами с отступом,
    // вложенное — своими строками ниже; кривая шапка — строками как есть и предупреждением.
    const hide = new Set(d.meta || ['position']);
    const fm = (d.fm || []).filter(([k]) => !hide.has(k));
    const val = (v) => Array.isArray(v) ? (v.length ? '<ul class="fm-list">' + v.map((x) => `<li>${val(x)}</li>`).join('') + '</ul>' : '<span class="fm-none">—</span>')
      : v && typeof v === 'object' ? '<dl class="fm fm-sub">' + Object.entries(v).map(([k, x]) => `<dt>${esc(k)}</dt><dd>${val(x)}</dd>`).join('') + '</dl>'
      : v === null || v === '' ? '<span class="fm-none">—</span>'
      : typeof v === 'boolean' ? (v ? '✓ да' : '✗ нет')
      : inline(String(v));
    // Связи — внизу, с отступом: на что ссылается заметка (свойства и текст) и кто ссылается на неё.
    const strs = (v) => Array.isArray(v) ? v.flatMap(strs) : v && typeof v === 'object' ? Object.values(v).flatMap(strs) : [String(v ?? '')];
    const out = [...new Set([...(d.fm || []).flatMap(([, v]) => strs(v)), String(d.text || '').replace(/`[^`\n]*`/g, '')]
      .flatMap((t) => [...t.matchAll(/\[\[([^\]|#]+)/g)].map((m) => m[1].trim())))];
    const back = d.backlinks || [];
    const links = d.kind === 'md' && (out.length || back.length) ? '<section class="links" aria-label="Связи"><h2>Связи</h2>'
      + (out.length ? '<h3>Ссылается на</h3><ul>' + out.map((n) => `<li>${inline('[[' + n + ']]')}</li>`).join('') + '</ul>' : '')
      + (back.length ? '<h3>Ссылаются сюда</h3><ul>' + back.map((x) => `<li><a class="wl" data-note="${esc(x)}">${esc(x.replace(/\.md$/, ''))}</a></li>`).join('') + '</ul>' : '')
      + '</section>' : '';
    // без пути заметки (хлебных крошек) — он во всплывающей подсказке; видно только когда менялась (Автор, 10.11)
    root.innerHTML = `<p class="path" title="${esc(d.path)}">${esc(d.at)}`
      + (d.kind === 'md' ? ` <button type="button" class="edit" data-edit="${esc(d.path)}">Изменить</button>` : '')
      + (d.kind !== 'md' && d.download ? ` <a class="edit" href="/api/vault/raw?dl=1&f=${encodeURIComponent(d.path)}" download="${esc(d.name)}">Скачать</a>` : '') + '</p>'
      + (d.fm_bad ? '<p class="fm-bad">шапка заметки не читается как YAML — показана строками как есть</p>' : '')
      + (fm.length ? '<dl class="fm">' + fm.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${val(v)}</dd>`).join('') + '</dl>' : '')
      + (d.kind === 'md' ? `<article class="md">${md(d.text)}</article>${links}`
        : d.kind === 'text' ? `<pre><code>${esc(d.text)}</code></pre>`
        : d.kind === 'image' ? `<img class="raw" src="/api/vault/raw?f=${encodeURIComponent(d.path)}" alt="">`
        : d.kind === 'pdf' ? `<embed class="raw" src="/api/vault/raw?f=${encodeURIComponent(d.path)}" type="application/pdf">`
        : `<p class="ws-empty">этот вид файла здесь не показывается${d.download ? ' — «Скачать» вверху' : ''}</p>`);
  }

  // --- «Соцсети» (socialpage.py): обзор сетей, одна сеть, контент-план. Данные — только чтение, с порта страниц;
  // время и сети поста и новый пост пишет оболочка (страница просит её postMessage, как задачи).
  let postRid = 0;
  const postWait = new Map();
  function postAsk(op, extra = {}) {
    return new Promise((ok, bad) => {
      const rid = ++postRid;
      const timer = setTimeout(() => { postWait.delete(rid); bad(new Error('Мак не ответил за минуту')); }, 60000);
      postWait.set(rid, (m) => { clearTimeout(timer); postWait.delete(rid); if (m.error) bad(new Error(m.error)); else ok(m.result || {}); });
      tell({ type: 'workspace-post', rid, op, ...extra });
    });
  }
  const num = (v) => v === null || v === undefined ? '—' : Number(v).toLocaleString('ru-RU');
  const SIGN = { views: '👁', likes: '♥', replies: '↩', reposts: '⟳', saved: '⚑' };
  const statsLine = (st) => Object.entries(st || {}).map(([k, v]) => `<span title="${esc(k)}">${SIGN[k] || esc(k)} ${num(v)}</span>`).join(' ');
  const postLine = (p) => `<li><small>${esc(p.date)}</small> <span class="sp-text">${esc(p.text) || '<i>без текста</i>'}</span>`
    + ` <span class="sp-stats">${statsLine(p.stats)}</span>${p.url ? ` <a href="${esc(p.url)}" target="_blank" rel="noopener">открыть</a>` : ''}</li>`;
  function netCard(n, full) {
    const state = !n.ready ? '<span class="sp-st no">не настроена</span>' : n.publish ? '<span class="sp-st ok">читается и публикуется</span>' : '<span class="sp-st">только читается</span>';
    return `<section class="card sp-net"><header><h3>${esc(n.title)}</h3>${state}</header>`
      + (n.account ? `<p class="sp-acc">${esc(n.account)}</p>` : '')
      + `<dl class="sp-nums"><div><dt>подписчики</dt><dd title="${n.followers == null ? 'сборщик подписчиков пока не читает' : ''}">${num(n.followers)}</dd></div>`
      + `<div><dt>постов</dt><dd>${num(n.count)}</dd></div><div><dt>медиана просмотров</dt><dd>${num(n.median)}</dd></div>`
      + `<div><dt>за 7 дней</dt><dd>${n.week ? num(n.week.posts) + ' · 👁 ' + num(n.week.views) : '—'}</dd></div></dl>`
      + (n.last ? `<h4>Последний пост</h4><ul class="sp-posts">${postLine(n.last)}</ul>` : '')
      + (full && n.top.length ? `<h4>Лучшие по просмотрам</h4><ul class="sp-posts">${n.top.map(postLine).join('')}</ul>` : '')
      + `<p class="ws-empty">${n.fetched ? 'забрано ' + esc(n.fetched) : 'выгрузки ещё не было'} · обновить — <code>lifeos ${n.id.startsWith('threads') ? 'threads fetch' : 'social fetch ' + esc(n.id)}</code></p></section>`;
  }
  const PLAN_TABS = [['approved', 'Одобренные'], ['proposed', 'Предложенные'], ['published', 'Вышедшие']];
  let planTab = 'approved';
  try { planTab = localStorage.getItem('lifeos-plan-tab') || planTab; } catch { /* без памяти — первая вкладка */ }
  function postCard(c, d) {
    const limits = Object.fromEntries(d.posts.nets.map(([k, , lim]) => [k, lim]));
    const title = Object.fromEntries(d.posts.nets.map(([k, t]) => [k, t]));
    const len = (k) => k === 'threads' ? c.longest : c.length;
    const locked = c.done || Object.keys(c.out).length > 0;
    const boxes = d.posts.nets.map(([k, t]) => `<label class="sp-box${c.nets.includes(k) ? ' is-on' : ''}"><input type="checkbox" name="net" value="${esc(k)}" ${c.nets.includes(k) ? 'checked' : ''} ${locked ? 'disabled' : ''}>`
      + `${esc(t)}${c.out[k] ? (c.out[k] === 'unknown' ? ' <b class="no" title="запрос ушёл, ответа нет — lifeos post mark">?</b>' : ` <a href="${esc(c.out[k])}" target="_blank" rel="noopener" title="вышел">✓</a>`) : ''}`
      + (c.nets.includes(k) ? ` <small class="${len(k) > limits[k] ? 'no' : ''}" title="${k === 'threads' ? 'самая длинная часть' : 'весь текст'} / предел сети">${len(k)}/${limits[k]}</small>` : '') + '</label>').join('');
    const when = c.publish ? c.publish.replace(' ', 'T').slice(0, 16) : '';
    return `<article class="card sp-post" data-path="${esc(c.path)}" data-rev="${esc(c.rev)}">`
      + `<header><a class="wl" data-note="${esc(c.path)}">${esc(c.name)}</a>`
      + (c.when ? `<small>${esc(c.when)}</small>` : c.publish ? `<small class="no">${esc(c.publish)}</small>` : '')
      + (c.late ? '<small class="no">время прошло — не выйдет</small>' : '') + '</header>'
      + `<div class="sp-body">${c.text ? esc(c.text).replace(/\n/g, '<br>') + (c.cut ? '…' : '') : '<i class="ws-empty">текста нет</i>'}</div>`
      + (c.parts > 1 ? `<p class="ws-empty">частей: ${c.parts} — в Threads цепочкой, в остальных одним постом</p>` : '')
      + `<div class="sp-nets">${boxes}</div>`
      + (c.problems.length ? `<ul class="sp-probs">${c.problems.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '')
      + (locked ? '' : `<footer><label class="sp-when">время <input type="datetime-local" name="when" value="${esc(when)}"></label>`
        + (c.publish ? '<button type="button" data-unplan>Снять с плана</button>' : '<button type="button" data-plan>Одобрить — в план</button>')
        + `<button type="button" data-edit="${esc(c.path)}">Изменить текст</button><small class="sp-say"></small></footer>`)
      + '</article>';
  }
  async function social(id) {
    const d = await fetchJSON('/api/social');
    const one = d.nets.find((n) => n.id === id);
    document.title = id === 'plan' ? 'Контент-план' : one ? one.title : 'Соцсети';
    if (id !== 'plan') {
      const list = one ? [one] : d.nets;
      const pl = d.posts;
      root.innerHTML = `<h1 class="sp-h">${esc(document.title)}</h1>`
        + (list.length ? `<div class="blocks">${list.map((n) => netCard(n, !!one)).join('')}</div>`
          : '<p class="ws-empty">Ни одна сеть не подключена. Ключи и адреса — Настройки → Интеграции → Соцсети; Threads — <code>lifeos threads check</code>.</p>')
        + (!one ? `<p class="ws-empty">Контент-план: одобренных ${pl.approved.length}, предложенных ${pl.proposed.length}${pl.exists ? '' : ' (папки постов ' + esc(pl.folder) + ' ещё нет)'} · данные от ${esc(d.at)}</p>` : '');
      return;
    }
    const pl = d.posts;
    if (!PLAN_TABS.some(([k]) => k === planTab)) planTab = 'approved';
    root.innerHTML = `<h1 class="sp-h">Контент-план</h1>`
      + `<p class="ws-empty">Посты — заметки папки <code>${esc(pl.folder)}</code>. Одобренный — со временем (<code>publish</code>): выйдет сам, когда придёт время${pl.send ? '' : ' — <b>отправка выключена</b>: <code>post_send: yes</code> в lifeos.yaml'}. `
      + 'Предложенный — черновик без времени: не выйдет, пока его не одобрить.</p>'
      + '<div class="sp-bar"><nav class="sp-tabs" role="tablist">' + PLAN_TABS.map(([k, t]) => `<button type="button" role="tab" data-tab="${k}" class="${k === planTab ? 'is-on' : ''}">${t} <small>${pl[k].length}</small></button>`).join('') + '</nav>'
      + '<button type="button" data-new-post>+ Новый пост</button></div>'
      + `<div class="sp-list">${pl[planTab].map((c) => postCard(c, d)).join('') || '<p class="ws-empty">' + ({ approved: 'В плане ничего нет: одобрите предложенный пост.', proposed: 'Предложенных нет. Новый пост — кнопкой выше или попросите модель в чате.', published: 'Вышедших пока нет.' })[planTab] + '</p>'}</div>`;
    const say = (card, text, bad) => { const el = card.querySelector('.sp-say'); if (el) { el.textContent = text; el.classList.toggle('no', !!bad); } };
    async function change(card, ch) {
      say(card, 'сохраняю…');
      try { await postAsk('set', { path: card.dataset.path, rev: card.dataset.rev, change: ch }); await social('plan'); }
      catch (e) { say(card, e.message, true); }
    }
    root.querySelector('.sp-tabs').onclick = (e) => {
      const b = e.target.closest('[data-tab]');
      if (!b) return;
      planTab = b.dataset.tab;
      try { localStorage.setItem('lifeos-plan-tab', planTab); } catch { /* не помним — не беда */ }
      social('plan');
    };
    root.querySelector('[data-new-post]').onclick = async (e) => {
      e.target.disabled = true;
      try { await postAsk('new'); planTab = 'proposed'; await social('plan'); } catch (err) { toast(err.message); } finally { e.target.disabled = false; }
    };
    root.querySelectorAll('.sp-post').forEach((card) => {
      card.querySelectorAll('[name=net]').forEach((b) => { b.onchange = () => change(card, { networks: [...card.querySelectorAll('[name=net]:checked')].map((x) => x.value) }); });
      const when = card.querySelector('[name=when]');
      const plan = card.querySelector('[data-plan]'), unplan = card.querySelector('[data-unplan]');
      if (when && !plan) when.onchange = () => when.value && change(card, { publish: when.value.replace('T', ' ') });
      if (plan) plan.onclick = () => (when.value ? change(card, { publish: when.value.replace('T', ' ') }) : say(card, 'сначала время: когда выйти', true));
      if (unplan) unplan.onclick = () => change(card, { publish: '' });
    });
  }

  async function tree() {
    const d = await fetchJSON('/api/vault/tree');
    document.title = 'Хранилище';
    const files = (fs) => fs.map((f) => `<li><a class="wl file" data-note="${esc(f.path)}">${esc(f.name.replace(/\.md$/, ''))}</a></li>`).join('');
    const dirs = (ds) => ds.map((x) => `<li><details><summary>${esc(x.name)} <small>${x.count}</small></summary><ul>${dirs(x.dirs)}${files(x.files)}</ul></details></li>`).join('');
    root.innerHTML = '<input class="filter" type="search" placeholder="Найти файл" aria-label="Найти файл">'
      + `<ul class="tree">${dirs(d.dirs)}${files(d.files)}</ul>` + (d.cut ? '<p class="ws-empty">показаны не все файлы</p>' : '');
    root.querySelector('.filter').addEventListener('input', (e) => {
      const q = e.target.value.trim().toLowerCase();
      root.querySelectorAll('.tree li').forEach((li) => {
        const hit = !q || li.textContent.toLowerCase().includes(q);
        li.hidden = !hit;
        const det = li.querySelector(':scope > details');
        if (det) det.open = !!q && hit;
      });
    });
  }

  if (Q.has('forget')) {                               // выход из оболочки: копия данных и кеш вида — забыть
    mem.forget();
    navigator.serviceWorker?.controller?.postMessage({ type: 'workspace-forget' });
    self.caches?.delete('lifeos-pages-v4').catch(() => {});
    return tell({ type: 'workspace-forgot' });
  }
  tell({type:'workspace-ready'});
  if (location.pathname !== '/frame' && 'serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});   // вид — в кеш телефона
  const again = () => (Q.has('page') ? refreshPage() : Q.has('note') ? note(Q.get('note')) : Q.has('vault') ? tree() : Q.has('social') ? social(Q.get('social')) : Promise.resolve());
  const run = Q.has('page') ? openPage() : Q.has('note') ? note(Q.get('note')) : Q.has('vault') ? tree() : Q.has('social') ? social(Q.get('social')) : Promise.reject(new Error('что показать?'));
  run.catch((e) => {
    stale('Страница не загрузилась', true);
    failed = true;                                     // копии нет и связи нет — подождать её и открыть заново
    root.innerHTML = `<div class="card block-error">${esc(/Мак не отвечает/.test(e.message) ? 'Нет связи, а на этом устройстве страница ещё не открывалась — откроется, когда связь вернётся' : e.message)}</div>`;
  });

  // оболочка просит перечитать (после хода модели или действия) — данные по запросу, перечитывается сама страница
  // оболочка сказала, что данные обновились (кнопка «обновить» здесь или в другой вкладке) — перерисовать карточки
  addEventListener('message', (e) => {
    if (e.source !== parent || !e.data) return;
    if (e.data.type === 'workspace-clear-cache') {
      mem.forget();
      navigator.serviceWorker?.controller?.postMessage({ type: 'workspace-forget' });
      self.caches?.delete('lifeos-pages-v4').catch(() => {});
      return tell({ type: 'workspace-cache-cleared' });
    }
    if (e.data.type === 'workspace-reload') location.reload();
    if (e.data.type === 'workspace-theme') window.lifeosTheme?.(e.data.theme);   // тема оболочки — сразу и копией на следующее открытие
    // all — поменялось не только то, что обновляет «обновить» (ход модели, дайджест): перечитать всё, на месте
    if (e.data.type === 'workspace-notes' && blocks.some(({b}) => b.refresh_on_notes === true)) redraw();
    if (e.data.type === 'workspace-data') { if (e.data.all && !Q.has('page')) again().catch(() => {}); else redraw(e.data.all ? null : 'pult'); }
    if (e.data.type === 'workspace-digest') {        // дайджест идёт: строка над страницей; карточки — по разделам
      digest = e.data.on ? e.data.status || 'идёт' : '';
      drawDigest();
    }
    if (e.data.type === 'workspace-link') {
      LINK = { ok: e.data.ok, at: e.data.at || 0, why: e.data.why || '' };
      drawLinks();
      if (LINK.ok && failed) location.reload();
      else if (LINK.ok && behind && !opening && !refreshing && Q.has('page')) refreshPage().catch(() => {});
    }
    if (e.data.type === 'workspace-stats') {        // опрос оболочки: перерисовать карточки, только если что-то поменялось
      const st = e.data.stats || null, hl = e.data.health || null;
      const mark = (x) => x ? [x.status, x.problems, (x.items || []).map((i) => i.id + i.status + i.text).join()].join('|') : '';
      const changed = (st && (st.collected || 0) !== ((LIVE.stats || {}).collected || 0)) || mark(hl) !== mark(LIVE.health);
      LIVE = { stats: st || LIVE.stats, health: hl || LIVE.health };
      // карточки пульта — из копии данных Мака (без сети: Мак может спать) с новым снимком сервера поверх
      if (changed) { const p = pass(false); for (const { el, b } of blocks) if (PULT(b)) block(el, b, p).catch(() => {}); }
    }
    if (e.data.type === 'workspace-task-done') taskWait.get(e.data.rid)?.(e.data);
    if (e.data.type === 'workspace-login-done') loginWait.get(e.data.rid)?.(e.data);
    if (e.data.type === 'workspace-post-done') postWait.get(e.data.rid)?.(e.data);
    if (e.data.type === 'workspace-done')                // ответ своему действию; старая оболочка action не шлёт — всем
      waiting.slice().forEach(([a, f]) => { if (!e.data.action || e.data.action === a) f(e.data); });
  });
})();
