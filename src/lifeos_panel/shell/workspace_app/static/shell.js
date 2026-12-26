// Оболочка: меню слева (сворачивается до иконок; внизу — «Настройки»), вкладки — страницы, заметки, настройки и
// разговоры с моделью (крестик; «Сегодня» — всегда первая). Разговоры (`workspace_chat: tabs`, по умолчанию) — вкладки
// chat:<id>, отвечают параллельно; чат один на всех — показывает разговор активной вкладки, поток остальных копится
// в `bufs`. Прежний вид (`workspace_chat: panel`): чат справа (закреплён; без вкладок — на всё место; свёрнутый —
// иконка справа сверху). Телефон: меню строкой сверху, под ним вкладки, ниже — вкладка или чат. Страницы — iframe
// с порта страниц: другой источник, до чата им не достать.
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const items = $('#items'), chatEl = $('#chat');
const mobile = () => matchMedia('(max-width: 760px)').matches;
let S = null, live = null, sid = null, active = null;

const store = {
  get(k, d) { try { const v = localStorage.getItem('workspace.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('workspace.' + k, JSON.stringify(v)); } catch { /* приватный режим — не помним */ } },
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const when = t => new Date(t * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const ago = (t, now = Date.now() / 1000) => {          // давность в секундах эпохи: «только что», «12 мин назад», «3 ч назад», дальше — дата
  const m = Math.round((now - t) / 60);
  return m < 1 ? 'только что' : m < 60 ? m + ' мин назад' : m < 24 * 60 ? Math.round(m / 60) + ' ч назад' : when(t);
};
const ICON = {
  home: '<svg class="i" viewBox="0 0 24 24"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/></svg>',
  social: '<svg class="i" viewBox="0 0 24 24"><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="m8.2 10.8 7.6-3.6M8.2 13.2l7.6 3.6"/></svg>',
  plan: '<svg class="i" viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>',
  vault: '<svg class="i" viewBox="0 0 24 24"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5z"/></svg>',
  note: '<svg class="i" viewBox="0 0 24 24"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 16h6"/></svg>',
  pen: '<svg class="i" viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/></svg>',
  x: '<svg class="i" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  left: '<svg class="i" viewBox="0 0 24 24"><path d="M15 6l-6 6 6 6"/></svg>',
  right: '<svg class="i" viewBox="0 0 24 24"><path d="M9 6l6 6-6 6"/></svg>',
  chat: '<svg class="i" viewBox="0 0 24 24"><path d="M4 5h16v11H9l-5 4z"/></svg>',
  plus: '<svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
  history: '<svg class="i" viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/></svg>',
  refresh: '<svg class="i" viewBox="0 0 24 24"><path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 4v5h-5"/></svg>',
  more: '<svg class="i" viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/></svg>',
  undo: '<svg class="i" viewBox="0 0 24 24"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>',
  redo: '<svg class="i" viewBox="0 0 24 24"><path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/></svg>',
  clip: '<svg class="i" viewBox="0 0 24 24"><path d="M20.5 11.5 12 20a5 5 0 0 1-7-7l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7L9.7 17.7a1.7 1.7 0 0 1-2.4-2.4L15 7.6"/></svg>',
  send: '<svg class="i" viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
  stop: '<svg class="i" viewBox="0 0 24 24"><rect x="7" y="7" width="10" height="10" rx="1.5"/></svg>',
  burger: '<svg class="i" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  down: '<svg class="i chev" viewBox="0 0 24 24"><path d="M7 10l5 5 5-5"/></svg>',
  copy: '<svg class="i" viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>',
  check: '<svg class="i" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  clock: '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  lock: '<svg class="i" viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="1.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/></svg>',
  gear: '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
};

// Нет связи с пультом: сервер отвечает, что Мак не в сети (502/504), запрос не доходит вовсе или чтение молчит дольше
// wait (туннель после сна ещё не порвался — без предела оболочка висела бы до двух минут). Запись (POST) без предела:
// оборванная на полпути, она могла уже дойти, и повтор создал бы вторую. why — что именно, для карточки «Сервер».
class Offline extends Error {
  constructor(why) { super('нет связи: ' + why); this.why = why; }
}
const READ_WAIT = 25000;   // 12 с не хватало: через VPN на телефоне одно рукопожатие TLS идёт 8–15 с (7.11)
async function api(path, body, wait) {
  let r;
  if (wait === undefined && body === undefined) wait = READ_WAIT;     // запись — только с пределом, названным явно
  const ctl = wait ? new AbortController() : null;
  const timer = ctl && setTimeout(() => ctl.abort(), wait);
  const net = () => ctl?.signal.aborted ? 'ответ не пришёл за ' + Math.round(wait / 1000) + ' с'
    : navigator.onLine === false ? 'нет интернета' : 'сервер не отвечает';
  try {
    r = await fetch(path, body === undefined ? { signal: ctl?.signal } : {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Workspace': '1' }, body: JSON.stringify(body), signal: ctl?.signal,
    });
  } catch { clearTimeout(timer); throw new Offline(net()); }
  if ([502, 503, 504].includes(r.status)) { clearTimeout(timer); throw new Offline('сервер на связи, Мак не отвечает'); }
  const data = await r.json().catch(() => ({}));       // тело — под тем же пределом
  clearTimeout(timer);
  if (ctl?.signal.aborted) throw new Offline(net());
  if (r.status === 401 && data.login) { location.replace('/login'); throw new Error('нужен вход'); }
  if (!r.ok) throw Object.assign(new Error(data.error || r.statusText), { late: !!data.late, repeat: !!data.repeat });
  return data;
}

function toast(text) {
  const t = document.createElement('div');
  t.className = 'toast';
  t.textContent = text;
  document.body.append(t);
  setTimeout(() => t.remove(), 3500);
}

// --- открытое — вкладки: страницы, «Хранилище», заметки. Ключ — page:<id>, vault, note:<путь>; на телефоне ещё chat.
// Редакторы оболочки: new — новая заметка во входящие, edit:<путь> — правка заметки.
// «Сегодня» (страница с icon: home) — всегда первая слева, когда открыта.
let open = store.get('open', ['page:today']);
let notes = store.get('notes', []);            // открытые заметки — в меню после страниц, пока не закрыты
const widths = store.get('widths', {});
const tabsEl = $('#tabs'), stage = $('#stage');
const pagesOrigin = () => S?.pages_origin || store.get('boot', {}).origin;   // извне — свой поддомен страниц, на Маке — соседний порт
const pageOf = key => key.startsWith('page:') && S?.pages.find(p => p.id === key.slice(5));
const homeKey = () => { const h = S.pages.find(p => p.icon === 'home') || S.pages[0]; return h ? 'page:' + h.id : null; };
const isEditor = key => key === 'new' || key.startsWith('edit:');
// разговор вкладкой: chat:<id>. Вид — с Мака (`chat_view`), до ответа — из копии; названия — копией, их нет в состоянии без связи
const tabsView = () => (S?.chat_view || store.get('boot', {}).chat_view || 'tabs') === 'tabs';
const isChat = key => key.startsWith('chat:');
const chatTitles = store.get('chatTitles', {});
const chatTitle = id => (S?.sessions.find(x => x.id === id) || {}).title || chatTitles[id] || 'Новый разговор';
const isBusy = id => (S?.busy || []).includes(id);
// «Соцсети»: social:all — обзор сетей, social:plan — контент-план, social:<сеть> — одна сеть (socialpage.py)
const isSocial = key => key.startsWith('social:');
const socialTitle = key => key === 'social:all' ? 'Соцсети' : key === 'social:plan' ? 'Контент-план'
  : ((S?.social?.nets || []).find(n => n.id === key.slice(7)) || {}).title || key.slice(7);
// вход извне: login:<id> — вкладка оболочки с данными входа, «Это я» и «Это не я» (рисует сама оболочка)
const isLogin = key => key.startsWith('login:');
const titleOf = key => isChat(key) ? chatTitle(key.slice(5)) : isSocial(key) ? socialTitle(key) : isLogin(key) ? 'Вход' : key === 'vault' ? 'Хранилище' : key === 'settings' ? 'Настройки' : key === 'new' ? 'Новая заметка'
  : key.startsWith('note:') || key.startsWith('edit:') ? key.slice(5).split('/').pop().replace(/\.md$/, '')
  : (pageOf(key) || {}).title || key.slice(5);
const subOf = key => isChat(key) ? (isBusy(key.slice(5)) ? 'модель отвечает' : 'разговор с моделью') : isLogin(key) ? 'вход извне: кто, откуда, это вы или нет' : isSocial(key) ? (key === 'social:plan' ? 'одобренные, предложенные, вышедшие' : key === 'social:all' ? 'сети: подписчики, посты, статистика' : 'сеть: посты и статистика') : key === 'new' ? 'во входящие, без разбора' : key.startsWith('edit:') ? 'правка: ' + key.slice(5) : key.startsWith('note:') ? key.slice(5) : key === 'vault' ? 'всё хранилище, только чтение' : key === 'settings' ? 'дайджест, интеграции, сайт, модели, входы' : (pageOf(key) || {}).note || '';
// The old pages worker may stall an embedded navigation on iOS even after a
// successful network response. Keep the offline URL for disconnected devices.
const directFrame = () => location.protocol === 'https:' && navigator.onLine !== false &&
  (/iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1));
const srcOf = key => pagesOrigin() + (directFrame() ? '/frame?' : '/?') + (isSocial(key) ? 'social=' + encodeURIComponent(key.slice(7)) : key === 'vault' ? 'vault' : key.startsWith('note:') ? 'note=' + encodeURIComponent(key.slice(5)) : 'page=' + encodeURIComponent(key.slice(5)));
const badge = title => `<span class="badge">${esc((title || '?')[0].toUpperCase())}</span>`;
const iconOf = key => isChat(key) ? (isBusy(key.slice(5)) ? '<span class="i spark-tab" aria-hidden="true">✻</span>' : ICON.chat) : isSocial(key) ? (key === 'social:plan' ? ICON.plan : key === 'social:all' ? ICON.social : badge(titleOf(key))) : isEditor(key) ? ICON.pen : isLogin(key) ? ICON.lock : key === homeKey() ? ICON.home : key === 'vault' ? ICON.vault : key === 'settings' ? ICON.gear : key.startsWith('note:') ? ICON.note : badge(titleOf(key));
active = store.get('active', null);

function menu() {
  const home = homeKey();
  const extraPages = S.pages.filter(p => p.sidebar !== false && 'page:' + p.id !== home);
  const link = (key, icon, title, extra = '') => `<a href="#" data-key="${esc(key)}" title="${esc(title)}" class="${extra}${open.includes(key) ? ' is-open' : ''}${active === key ? ' is-active' : ''}">${icon}<span>${esc(title)}</span></a>`;
  const broken = key => (pageOf(key) || {}).error ? 'is-broken' : '';
  items.innerHTML = (home ? link(home, ICON.home, titleOf(home), broken(home)) : '')
    + link('vault', ICON.vault, 'Хранилище')
    + link('new', ICON.pen, 'Новая заметка')
    + (S.social?.on ? '<div class="sep">Соцсети</div>' + link('social:all', ICON.social, 'Обзор сетей')
      + link('social:plan', ICON.plan, 'Контент-план')
      + (S.social.nets || []).map(n => link('social:' + n.id, badge(n.title), n.title, 'sub')).join('') : '')
    + (extraPages.length ? '<div class="sep">Страницы</div>' : '')
    + extraPages.map(p => 'page:' + p.id).map(k => link(k, badge(titleOf(k)), titleOf(k), broken(k))).join('')
    + (notes.length ? '<div class="sep">Заметки</div>' : '')
    + notes.map(k => link(k, ICON.note, titleOf(k))).join('')
    + (tabsView() ? '<div class="sep">Разговоры</div>' + link('chat:new', ICON.plus, 'Новый разговор') : '');   // прошлые разговоры — не в меню, а в истории чата (решение 19.11)
  $('#menu-foot').innerHTML = link('settings', ICON.gear, 'Настройки');
}

function openPane(key) {
  if (key === 'chat' || (key === 'chat:new' && !tabsView())) return focusChat();
  if (key === 'chat:new') return newChat();
  if (key.startsWith('note:') && !notes.includes(key)) notes.push(key);
  if (!open.includes(key)) open.push(key);
  activate(key);
  if (isEditor(key)) editors.get(key)?.body.focus();
}

function activate(key) {
  active = key;
  store.set('active', key);
  save();
  if (isChat(key) && key.slice(5) !== sid) return showSession(key.slice(5));
  render();
}

// разговор вкладкой: чат переключается на него, сообщения — с Мака
async function showSession(id) {
  sid = id;
  store.set('sid', sid);
  render();
  renderChat();
  await refresh();
}
// «новый разговор»: пустой открытый — он и есть (оболочка не копит пустых: новый стёр бы его), иначе — новый.
async function newChat() {
  const pending = id => [...outbox].some(x => x.dataset.sid === id);
  const empty = open.filter(isChat).map(k => k.slice(5)).find(id => { const x = S.sessions.find(y => y.id === id); return x && !x.turns && !isBusy(id) && !pending(id); });
  try {
    const id = empty || (await api('/api/new', {})).session.id;
    if (!open.includes('chat:' + id)) open.push('chat:' + id);
    activate('chat:' + id);
    $('#input').focus();
  } catch (err) { toast('новый разговор не открыт: ' + err.message); }
}

function closePane(key, tried = false) {
  const ed = editors.get(key);
  if (ed && !tried && ed.dirty && !ed.stuck) {          // правка ещё ждёт автосохранения — записать, потом закрыть
    clearTimeout(ed.timer);
    return saveEditor(ed, true).finally(() => closePane(ed.key === key ? key : ed.key, true));
  }
  if (ed && ed.dirty && !(ed.path && pendingEdits()[ed.path]) && !confirm(`В «${titleOf(key)}» есть несохранённая правка. Закрыть без неё?`)) return;
  if (key === 'new') store.set('draft', '');              // закрыли новую — черновик не нужен
  const i = open.indexOf(key);
  open = open.filter(k => k !== key);
  if (key.startsWith('note:')) notes = notes.filter(k => k !== key);
  if (active === key) active = open[Math.min(i, open.length - 1)] || (mobile() && !tabsView() ? 'chat' : null);
  store.set('active', active);
  save();
  if (active && isChat(active) && active.slice(5) !== sid) return showSession(active.slice(5));
  render();
}

function save() { store.set('open', open); store.set('notes', notes); }

function render() {
  if (!S) return;                                       // до первого состояния (копии или ответа) рисовать нечего
  $('#boot-wait')?.remove();
  const home = homeKey();
  // копия без связи — списка нет, вкладки на месте; только что созданный — ещё не в списке, но уже на экране
  const known = id => !S.sessions.length || id === sid || S.sessions.some(x => x.id === id);
  open = open.filter(k => k === 'vault' || k === 'settings' || isEditor(k) || isLogin(k) || k.startsWith('note:') || pageOf(k) || (isSocial(k) && S.social?.on)
    || (isChat(k) && tabsView() && known(k.slice(5))));
  if (!tabsView() && isChat(active || '')) active = null;
  if (home && open.includes(home)) open = [home, ...open.filter(k => k !== home)];   // «Сегодня» — всегда первая слева
  if (active !== 'chat' && !open.includes(active)) active = open[open.length - 1] || (mobile() && !tabsView() ? 'chat' : null);
  $('.stage-empty').hidden = !!active;
  tabsEl.innerHTML = open.map(k => `<div class="tab${k === active ? ' is-active' : ''}${isChat(k) && isBusy(k.slice(5)) ? ' is-busy' : ''}" role="tab" aria-selected="${k === active}" data-key="${esc(k)}" title="${esc(subOf(k))}">`
    + `${iconOf(k)}<span class="tab-title">${esc(titleOf(k))}</span>`
    + `<button class="tab-x" type="button" data-close="${esc(k)}" aria-label="Закрыть «${esc(titleOf(k))}»">${ICON.x}</button></div>`).join('')
    + `<button class="tab-new" type="button" data-new aria-label="Новая заметка" title="Новая заметка">${ICON.plus}</button>`   // после всех вкладок (Автор, 10.11)
    + (tabsView() ? `<button class="tab-new" type="button" data-new-chat aria-label="Новый разговор" title="Новый разговор">${ICON.chat}</button>` : '');
  const have = new Map([...stage.querySelectorAll('iframe')].map(f => [f.dataset.key, f]));
  for (const [k, f] of have) if (!open.includes(k)) f.remove();
  for (const k of open) {
    if (have.has(k) || k === 'settings' || isChat(k) || isLogin(k)) continue;   // настройки, чат и вход рисует сама оболочка — до них страницам не достать
    if (isEditor(k)) { if (!editors.has(k)) stage.append(editorFor(k).el); continue; }   // и редактор — тоже
    const f = newFrame(k);
    stage.append(f);
    loadFrame(f, srcOf(k));
  }
  stage.querySelectorAll('iframe').forEach(f => f.classList.toggle('is-active', f.dataset.key === active));
  paneWait();
  for (const [k, ed] of editors) {
    if (!open.includes(k)) { ed.el.remove(); editors.delete(k); continue; }
    ed.el.classList.toggle('is-active', k === active);
    if (k === active) ed.fit();                         // текст мог прийти, пока вкладка была скрыта
  }
  const setEl = $('#settings'), wasHidden = setEl.hidden;
  setEl.hidden = active !== 'settings';
  if (wasHidden && !setEl.hidden) loadSettings();
  const lp = loginPane(), lkey = active && isLogin(active) ? active : '';
  lp.hidden = !lkey;
  if (lkey && lp.dataset.key !== lkey) { lp.dataset.key = lkey; loadLogin(); }
  if (!lkey) lp.dataset.key = '';
  placeChat();
  chatEl.classList.toggle('is-active', tabsView() && isChat(active || ''));
  document.body.classList.toggle('no-tabs', !open.length);
  document.body.classList.toggle('show-chat', !tabsView() && (active === 'chat' || !open.length));
  tabsEl.querySelector('.is-active')?.scrollIntoView({ inline: 'nearest', block: 'nearest' });
  const chatShown = document.body.classList.contains('show-chat') || isChat(active || '');   // телефон: верхняя панель
  $('#top-title').textContent = chatShown ? 'Чат' : active ? titleOf(active) : 'Life OS';
  $('#chat-toggle').innerHTML = chatShown ? ICON.x : ICON.chat;
  $('#chat-toggle').setAttribute('aria-label', chatShown ? 'Закрыть чат' : 'Открыть чат');
  menu();
}

// чат — вкладкой в общем месте или панелью справа: один и тот же элемент, переносится по виду
function placeChat() {
  const tabs = tabsView();
  document.body.classList.toggle('chat-tabs', tabs);
  if (tabs && chatEl.parentNode !== stage) stage.append(chatEl);
  if (!tabs && chatEl.parentNode === stage) $('#chat-open').before(chatEl);
}

tabsEl.addEventListener('click', e => {
  if (tabsEl.dataset.dropped) return delete tabsEl.dataset.dropped;   // это был конец переноса, не выбор вкладки
  if (e.target.closest('[data-new-chat]')) return newChat();
  const x = e.target.closest('[data-close]');
  if (x) return closePane(x.dataset.close);
  if (e.target.closest('[data-new]')) return openPane('new');
  const tab = e.target.closest('.tab');
  if (tab) activate(tab.dataset.key);
});
tabsEl.addEventListener('auxclick', e => {                  // средняя кнопка мыши закрывает, как в браузере
  const tab = e.target.closest('.tab');
  if (tab && e.button === 1) closePane(tab.dataset.key);
});

// Перенос вкладки долгим нажатием (палец или мышь): вкладка поднимается и идёт за указателем, adjacent tabs move aside;
// отпустили — порядок запоминается. Сдвиг до срабатывания — это прокрутка строки, не перенос. «Сегодня» — на месте.
const HOLD_MS = 350;
let hold = null;
tabsEl.addEventListener('pointerdown', e => {
  const tab = e.target.closest('.tab');
  if (!tab || e.button || e.target.closest('[data-close]') || tab.dataset.key === homeKey()) return;
  hold = { tab, id: e.pointerId, x0: e.clientX, y0: e.clientY, on: false };
  hold.timer = setTimeout(() => {
    if (!hold || !tab.isConnected) return (hold = null);
    hold.on = true;
    tab.classList.add('is-drag');
    try { tabsEl.setPointerCapture(hold.id); } catch { /* палец уже отпущен */ }
    navigator.vibrate?.(8);
  }, HOLD_MS);
});
tabsEl.addEventListener('pointermove', e => {
  if (!hold || e.pointerId !== hold.id) return;
  if (!hold.on) { if (Math.hypot(e.clientX - hold.x0, e.clientY - hold.y0) > 8) { clearTimeout(hold.timer); hold = null; } return; }
  if (!hold.tab.isConnected) { hold = null; return; }   // вкладки перерисовались под пальцем — перенос отменён
  const home = homeKey();
  const others = [...tabsEl.querySelectorAll('.tab')].filter(t => t !== hold.tab && t.dataset.key !== home);
  const next = others.find(t => { const r = t.getBoundingClientRect(); return e.clientX < r.left + r.width / 2; });
  if (next) { if (hold.tab.nextElementSibling !== next) tabsEl.insertBefore(hold.tab, next); }
  else { const plus = tabsEl.querySelector('.tab-new'); if (hold.tab.nextElementSibling !== plus) tabsEl.insertBefore(hold.tab, plus); }   // последней, но перед «+»
  const r = tabsEl.getBoundingClientRect();             // у края — строка листается сама
  if (e.clientX < r.left + 28) tabsEl.scrollLeft -= 10; else if (e.clientX > r.right - 28) tabsEl.scrollLeft += 10;
});
function dropTab() {
  if (!hold) return;
  clearTimeout(hold.timer);
  const was = hold;
  hold = null;
  if (!was.on) return;
  was.tab.classList.remove('is-drag');
  tabsEl.dataset.dropped = '1';
  setTimeout(() => delete tabsEl.dataset.dropped, 0);   // click приходит сразу за pointerup — или не приходит вовсе
  if (was.tab.isConnected) { open = [...tabsEl.querySelectorAll('.tab')].map(t => t.dataset.key); save(); }
  render();
}
tabsEl.addEventListener('pointerup', dropTab);
tabsEl.addEventListener('pointercancel', dropTab);
tabsEl.addEventListener('touchmove', e => { if (hold?.on) e.preventDefault(); }, { passive: false });   // iPhone: не листать строку под пальцем
tabsEl.addEventListener('contextmenu', e => { if (hold) e.preventDefault(); });                         // Android: долгое нажатие — не меню

// Рамка открывается сразу по адресу страницы: её вид отдаётся без входа и с копией последних данных (page.js). Вход
// на страницы (cookie) истёк — страница просит билет (workspace-auth): одноразовый билет оболочки меняется на cookie.
function newFrame(k) {
  const f = document.createElement('iframe');
  f.dataset.key = k;
  f.title = titleOf(k);
  f.setAttribute('sandbox', 'allow-scripts allow-forms allow-popups allow-same-origin allow-downloads allow-top-navigation-by-user-activation');
  f.setAttribute('referrerpolicy', 'no-referrer');
  return f;
}
const SLOW_FRAME = READ_WAIT;
function loadFrame(f, src) {
  f.dataset.loaded = '';
  f.dataset.slow = '';
  clearTimeout(f._slow);
  f._slow = setTimeout(() => {
    f.dataset.slow = '1';
    paneWait();
  }, SLOW_FRAME);
  f.onload = () => { if (f.dataset.loaded) return; clearTimeout(f._slow); f.dataset.loaded = '1'; paneWait(); tellLink(f); tellDigest(f); tellTheme(f); tellStats(f); };
  f.src = src;
  paneWait();
}
async function authFrame(f) {
  if (f.dataset.auth === '1') return;                  // один билет на загрузку: второй отказ — уже не про cookie
  f.dataset.auth = '1';
  try {
    const { ticket } = await api('/api/pages-ticket', {}, READ_WAIT);
    const src = new URL(f.src);
    loadFrame(f, pagesOrigin() + '/auth?t=' + encodeURIComponent(ticket) + '&next=' + encodeURIComponent(src.pathname + src.search));
  } catch (err) { f.dataset.slow = '1'; paneWait(err.message); }
}
// «Загружаю…» поверх рамки, пока она пустая; молчит дольше SLOW_FRAME — «Мак не отвечает · Повторить»
function paneWait(why) {
  const f = stage.querySelector('iframe.is-active');
  let w = $('#pane-wait');
  if (!f || f.dataset.loaded === '1') return w?.remove();
  if (!w) { w = document.createElement('div'); w.id = 'pane-wait'; w.setAttribute('role', 'status'); stage.append(w); }
  w.innerHTML = f.dataset.slow === '1'
    ? `<p>${esc(why || (link.ok === false ? 'Нет связи, а на этом устройстве страница ещё не открывалась' : 'Страница не отвечает'))}</p><button type="button">Повторить</button>`
    : `<div class="ws-loader" role="status">Загрузка…</div>`;
  w.querySelector('button')?.addEventListener('click', () => { f.dataset.auth = ''; loadFrame(f, srcOf(f.dataset.key)); });
}

// ширина чата — перетаскиванием края, в пределах; запоминается
function grip(g, el, key, min, max, dir) {
  g.addEventListener('pointerdown', e => {
    e.preventDefault();
    const x0 = e.clientX, w0 = el.getBoundingClientRect().width;
    g.classList.add('is-drag');
    g.setPointerCapture(e.pointerId);
    stage.style.pointerEvents = 'none';
    const move = ev => { el.style.width = Math.max(min, Math.min(max, w0 + dir * (ev.clientX - x0))) + 'px'; };
    const up = () => {
      g.classList.remove('is-drag');
      g.removeEventListener('pointermove', move);
      stage.style.pointerEvents = '';
      widths[key] = Math.round(el.getBoundingClientRect().width);
      store.set('widths', widths);
    };
    g.addEventListener('pointermove', move);
    g.addEventListener('pointerup', up, { once: true });
  });
}

$('#menu').addEventListener('click', e => {
  const a = e.target.closest('a[data-key]');
  if (!a) return;
  e.preventDefault();
  drawer(false);
  openPane(a.dataset.key);
});

// телефон: меню — ящик слева по бургеру; справа — чат, у открытого чата — крестик (назад к вкладке)
function drawer(on) { document.body.classList.toggle('drawer-open', on); }
$('#burger').innerHTML = ICON.burger;
$('#burger').addEventListener('click', () => drawer(!document.body.classList.contains('drawer-open')));
$('#scrim').addEventListener('click', () => drawer(false));
$('#chat-toggle').addEventListener('click', () => {
  if (!document.body.classList.contains('show-chat') && !isChat(active || '')) return focusChat();
  const back = open.filter(k => !isChat(k)).pop() || homeKey();
  if (!back) return;
  if (!open.includes(back)) return openPane(back);
  activate(back);
});

// меню и чат сворачиваются; состояние запоминается
const fold = $('#fold'), chatFold = $('#chat-fold');
function folds() {
  document.body.classList.toggle('menu-folded', store.get('menuFolded', false) && !mobile());
  fold.innerHTML = store.get('menuFolded', false) ? ICON.right : ICON.left;
  const folded = store.get('chatFolded', false) && !mobile();
  chatEl.classList.toggle('is-folded', folded);
  document.body.classList.toggle('chat-folded', folded);
  chatFold.innerHTML = ICON.right;
}
$('#chat-open').innerHTML = ICON.chat;
$('#to-bottom').innerHTML = ICON.down;
$('#to-bottom').addEventListener('click', () => toBottom(true));
$('#log').addEventListener('scroll', drawToBottom, { passive: true });
new ResizeObserver(() => { if (bottomLater && $('#log').clientHeight) toBottom(); else drawToBottom(); }).observe($('#log'));
$('#new').innerHTML = ICON.plus;
$('#sessions-box summary').innerHTML = ICON.history;
$('#digest').innerHTML = ICON.refresh;
$('#attach').innerHTML = ICON.clip;
$('#send').innerHTML = ICON.send;
$('#stop').innerHTML = ICON.stop;
// всплывающие окна чата — по одному: открылось одно, остальные закрываются
document.querySelectorAll('.chat details.pop').forEach(d => d.addEventListener('toggle', () => {
  if (d.open) document.querySelectorAll('.chat details.pop[open]').forEach(o => o !== d && (o.open = false));
}));
document.addEventListener('click', e => {                 // щелчок мимо закрывает всплывающее окно
  document.querySelectorAll('.chat details.pop[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; });
});
fold.addEventListener('click', () => { store.set('menuFolded', !store.get('menuFolded', false)); folds(); });
chatFold.addEventListener('click', () => { store.set('chatFolded', true); folds(); });
$('#chat-open').addEventListener('click', () => { store.set('chatFolded', false); folds(); });
function focusChat() {
  if (tabsView() && S) { if (sid) openPane('chat:' + sid); else newChat(); return $('#input').focus(); }
  store.set('chatFolded', false);
  folds();
  if (mobile()) { active = 'chat'; store.set('active', active); render(); }
  $('#input').focus();
}
chatEl.style.width = (widths.chat || 420) + 'px';
grip($('.grip-left', chatEl), chatEl, 'chat', 320, 760, -1);

// страницы просят оболочку: открыть заметку, перейти, сделать действие — только со своего порта
addEventListener('message', async e => {
  if (e.origin !== pagesOrigin() || !e.data || typeof e.data !== 'object') return;
  if (e.data.type === 'workspace-auth' || e.data.type === 'workspace-ready') {
    const f = [...stage.querySelectorAll('iframe')].find(x => x.contentWindow === e.source);
    if (!f) return;
    if (e.data.type === 'workspace-ready') {
      if (!f.dataset.loaded) f.onload();
      return;
    }
    const port = e.ports[0];
    if (!port) return authFrame(f);  // Older cached page bundles still use a navigation.
    try {
      const {ticket} = await api('/api/pages-ticket', {}, READ_WAIT);
      port.postMessage({ticket});
    } catch {
      port.postMessage({ticket: null});
    } finally { port.close(); }
    return;
  }
  if (!S) return;
  const d = e.data;
  try {
    if (d.type === 'workspace-open' && typeof d.name === 'string') await openNote(d.name);
    if (d.type === 'workspace-edit' && typeof d.path === 'string') openPane('edit:' + d.path);
    if (d.type === 'workspace-go' && typeof d.tab === 'string') openPane(d.tab === 'chat' ? 'chat' : 'page:' + d.tab);
    if (d.type === 'workspace-new') openPane('new');
    if (d.type === 'workspace-login' && typeof d.id === 'string' && /^[0-9a-f]{8}$/.test(d.id)) {
      // карточка «Новый вход»: открыть вкладку входа или «Это я» — отмечает сервер; ответ — той же странице
      if (d.op === 'open') openPane('login:' + d.id);
      if (d.op === 'mine') {
        let result = null, error = '';
        try { result = await api('/api/login/mark', { id: d.id, mine: true }, 30000); dataChanged(true); }
        catch (err) { error = err instanceof Offline ? 'нет связи — отметить вход можно, когда Мак на связи' : err.message; }
        finally { e.source?.postMessage({ type: 'workspace-login-done', rid: d.rid, result, error }, pagesOrigin()); }
      }
    }
    if (d.type === 'workspace-task' && typeof d.op === 'string') {
      // задача с пульта: правка её строки или «создать заметку» — пишет сервер (tasks.py); ответ — той же странице
      let result = null, error = '';
      try { result = await taskOp(d); }
      catch (err) { error = err.message; }
      finally { e.source?.postMessage({ type: 'workspace-task-done', rid: d.rid, result, error }, pagesOrigin()); }
    }
    if (d.type === 'workspace-post' && typeof d.op === 'string') {
      // пост контент-плана: время и сети — пишет сервер (socialpage.py, через edit.save); новый — пустой черновик и его правка
      let result = null, error = '';
      try {
        if (d.op === 'new') { result = await api('/api/post/new', {}); openPane('edit:' + result.path); }
        else if (d.op === 'set') result = await api('/api/post/set', { path: String(d.path || ''), rev: String(d.rev || ''), change: d.change || {} });
        else throw new Error('такого действия с постом нет');
      } catch (err) { error = err instanceof Offline ? 'нет связи — пост правится, когда Мак на связи' : err.message; }
      finally { e.source?.postMessage({ type: 'workspace-post-done', rid: d.rid, result, error }, pagesOrigin()); }
    }
    if (d.type === 'workspace-action' && typeof d.action === 'string') {
      // ход и итог показывает кнопка «обновить» в карточке: успех — «обновлено», ошибка — красной строкой у неё же
      let error = '';
      try { await api('/api/action', { name: d.action }); dataChanged(d.action === 'refresh-metrics'); }
      catch (err) { error = err.message; }
      finally { e.source?.postMessage({ type: 'workspace-done', action: d.action, error }, pagesOrigin()); }
    }
  } catch (err) { toast(err.message); }
});

// данные обновились без смены страниц — вкладки перерисовывают карточки на месте, не перезагружаясь. all — поменяться
// могло всё (ход модели, раздел дайджеста): вкладка перечитывает и саму страницу, и все карточки; без all — карточки пульта.
function dataChanged(all) {
  stage.querySelectorAll('iframe').forEach(f => f.contentWindow?.postMessage({ type: 'workspace-data', all: !!all }, pagesOrigin()));
}

// Дайджест в фоне: пока идёт (сбор и разбор моделью), кнопка «Дайджест» крутится и говорит, что он делает, а вкладки
// показывают строку над страницей; нажатие открывает его разговор, второй дайджест не запускается.
function tellDigest(f) {
  f.contentWindow?.postMessage({ type: 'workspace-digest', on: !!S?.digest, status: S?.digest?.status || '' }, pagesOrigin());
}
function drawDigest() {
  const b = $('#digest'), d = S?.digest;
  b.classList.toggle('is-running', !!d);
  b.title = d ? 'Дайджест идёт: ' + d.status + ' — открыть' : 'Дайджест';
  b.setAttribute('aria-label', b.title);
  b.disabled = !!S && mine() && !d;
  const chip = $('#top-digest');
  if (chip) { chip.hidden = !d; chip.title = b.title; }
  stage.querySelectorAll('iframe').forEach(tellDigest);
}
async function attachDigest(id) {
  if (tabsView()) return openPane('chat:' + id);
  sid = id;
  store.set('sid', sid);
  await refresh();
  if (mobile()) openPane('chat');
}

async function openNote(name) {
  const r = await api('/api/resolve?name=' + encodeURIComponent(name));
  if (!r.path) return toast('заметка не найдена: ' + name);
  openPane('note:' + r.path);
}

// --- заметки с пульта: новая — во входящие, как мысль боту; «Изменить» — текст заметки целиком. Пишет только сервер
// оболочки (workspace_app/edit.py): заметка изменилась с открытия — отказ, правка остаётся в окне.
const editors = new Map();                              // ключ вкладки → редактор
const FM = /^---\n([\s\S]*?)\n---\n(\n*)/;
function editorFor(key) {
  const el = document.createElement('div');
  el.className = 'editor';
  el.dataset.key = key;
  el.innerHTML = '<div class="ed-bar"><span class="ed-dot" aria-hidden="true"></span><span class="ed-state" role="status"></span>'
    + '<button type="button" class="ed-attach" hidden aria-label="Прикрепить файл" title="Прикрепить файл — ляжет рядом с заметкой, в её files/">📎</button>'
    + '<input type="file" class="ed-file" multiple hidden>'
    + '<span class="ed-more-wrap"><button type="button" class="ed-more" hidden aria-label="Ещё" aria-haspopup="menu" aria-expanded="false" title="Ещё">' + ICON.more + '</button>'
    + '<span class="ed-menu" role="menu" hidden><button type="button" class="ed-copy-path" role="menuitem">Скопировать путь</button>'
    + '<button type="button" class="ed-del" role="menuitem">Удалить заметку</button></span></span>'
    + '<button type="button" class="ed-save">Сохранить</button></div>'
    + '<div class="ed-scroll"><section class="ed-fm" hidden aria-label="Свойства"><div class="ed-rows"></div><div class="ed-fm-bar">'
    + '<button type="button" class="ed-add">+ свойство</button><button type="button" class="ed-meta" hidden></button>'
    + '<button type="button" class="ed-raw">как текст</button></div>'
    + '<textarea class="ed-fm-raw" hidden spellcheck="false" aria-label="Свойства заметки текстом (YAML)"></textarea></section>'
    + '<textarea class="ed-body" aria-label="Текст заметки"></textarea></div>'
    + '<div class="ed-keys" role="toolbar" aria-label="Правка"><button type="button" class="ed-undo" aria-label="Отменить" title="Отменить (⌘Z)" disabled>' + ICON.undo + '</button>'
    + '<button type="button" class="ed-redo" aria-label="Вернуть" title="Вернуть (⇧⌘Z)" disabled>' + ICON.redo + '</button></div>';
  const ed = { el, key, path: key === 'new' ? null : key.slice(5), rev: null, gap: '\n', dirty: false, busy: false,
    body: $('.ed-body', el), fm: $('.ed-fm-raw', el), state: $('.ed-state', el), save: $('.ed-save', el) };
  editors.set(key, ed);
  // error — отказ сервера: строка длинная, переносится и красная. Точка: red — не сохранено, wait — ждёт на телефоне,
  // ok — записано на Маке; у пустой новой заметки точки нет. Словами — только то, что требует внимания: отказ, ошибка,
  // ждёт связи (свой tone); обычное «сохранено / не сохранено / черновик» — только точкой и подсказкой на ней (Автор, 10.11).
  const dot = $('.ed-dot', el);
  const mark = (dirty, text, error = false, tone) => {
    ed.dirty = dirty;
    const said = text ?? (dirty ? 'не сохранено' : '');
    ed.state.textContent = error || tone ? said : '';
    dot.title = said;
    el.classList.toggle('is-dirty', dirty); el.classList.toggle('is-error', error);
    dot.dataset.tone = tone || (dirty || error ? 'red' : ed.key === 'new' ? '' : 'ok');
  };
  ed.mark = mark;
  const onInput = () => {
    if (ed.stuck) return;
    if (!ed.replaying) remember(ed);
    if (ed.key === 'new') { store.set('draft', ed.body.value); mark(true, 'черновик'); } else mark(true);
    autosave(ed);
  };
  ed.onInput = onInput;
  // свойства и текст листаются вместе (Автор, 20.11): поле текста — высотой в свой текст, листает .ed-scroll; панель
  // с 📎, состоянием и «Ещё» — над ним и стоит на месте. Высота — по вводу и по смене ширины или показу вкладки.
  // Скрытая вкладка (текст пришёл, пока открыта другая) не меряется — высота пересчитается, когда её покажут.
  let fitW = 0, fitLater = false;
  ed.fit = () => {
    const b = ed.body, sc = $('.ed-scroll', el);
    if (!b.clientWidth) { fitLater = true; return; }
    const top = sc.scrollTop;
    b.style.height = 'auto'; b.style.height = b.scrollHeight + 'px';
    sc.scrollTop = top; fitW = b.clientWidth; fitLater = false;
  };
  ed.body.addEventListener('input', ed.fit);
  ed.body.addEventListener('input', () => { if (mobile()) keepCaret(ed.body); });
  new ResizeObserver(() => { if (ed.body.clientWidth && (fitLater || ed.body.clientWidth !== fitW)) ed.fit(); }).observe(ed.body);
  ed.body.addEventListener('input', () => { if (!propsFromDashes(ed)) onInput(); });
  ed.fm.addEventListener('input', onInput);
  propsUI(ed);
  ed.save.addEventListener('click', () => saveEditor(ed));
  const pick = $('.ed-file', el);
  $('.ed-attach', el).addEventListener('click', () => pick.click());
  pick.addEventListener('change', () => { attachFiles(ed, [...pick.files]); pick.value = ''; });
  ed.body.addEventListener('paste', e => { const fs = [...(e.clipboardData?.files || [])]; if (fs.length && ed.path) { e.preventDefault(); attachFiles(ed, fs); } });
  ed.body.addEventListener('dragover', e => { if (ed.path && e.dataTransfer?.types?.includes('Files')) { e.preventDefault(); el.classList.add('is-drop'); } });
  ed.body.addEventListener('dragleave', () => el.classList.remove('is-drop'));
  ed.body.addEventListener('drop', e => {
    el.classList.remove('is-drop');
    if (!ed.path || !e.dataTransfer?.files?.length) return;
    e.preventDefault();
    attachFiles(ed, [...e.dataTransfer.files]);
  });
  el.addEventListener('keydown', e => {                  // ⌘S / Ctrl+S и ⌘↩ / Ctrl+↩ — сохранить
    if ((e.metaKey || e.ctrlKey) && (e.key === 's' || e.key === 'Enter')) { e.preventDefault(); saveEditor(ed); }
    const z = (e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase();   // ⌘Z / ⇧⌘Z / Ctrl+Y — своя история
    if (z === 'z' || z === 'y' || z === 'я' || z === 'н') { e.preventDefault(); (z === 'y' || z === 'н' || e.shiftKey ? redo : undo)(ed); }
  });
  historyUI(ed);
  const more = $('.ed-more', el), menu = $('.ed-menu', el);
  const shut = () => { menu.hidden = true; more.setAttribute('aria-expanded', 'false'); };
  more.addEventListener('click', e => { e.stopPropagation(); menu.hidden = !menu.hidden; more.setAttribute('aria-expanded', String(!menu.hidden)); });
  document.addEventListener('click', e => { if (!menu.hidden && !e.target.closest('.ed-more-wrap')) shut(); });
  el.addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) { shut(); more.focus(); } });
  $('.ed-copy-path', el).addEventListener('click', async () => {
    shut();
    more.focus();
    const path = ed.path;
    if (!path) return;
    try {
      await navigator.clipboard.writeText(path);
      toast('Путь скопирован');
    } catch {
      window.prompt('Скопируйте путь к заметке', path);
    }
  });
  $('.ed-del', el).addEventListener('click', () => { shut(); deleteNote(ed); });
  if (key === 'new') {
    ed.body.placeholder = 'Мысль как есть — ляжет во входящие, разберёт дайджест';
    ed.body.value = store.get('draft', '');
    ed.fit();
    ed.save.hidden = true;                              // новая тоже сохраняется сама — после паузы в наборе
    el.insertAdjacentHTML('beforeend', '<section class="ed-queue" hidden aria-label="Ждут отправки"><h2>Ждут отправки <small></small></h2><ol></ol></section>');
    if (ed.body.value) { mark(true, 'черновик'); autosave(ed); }
    resetHistory(ed);
    setTimeout(drawQueue);
  } else loadEditor(ed);
  return ed;
}
async function loadEditor(ed) {
  ed.el.setAttribute('aria-busy', 'true');
  ed.el.insertAdjacentHTML('beforeend', '<div class="ws-loader" role="status">Загрузка…</div>');
  ed.body.disabled = ed.save.disabled = true;
  // Есть правка, сохранённая на телефоне без связи, — открывается она, с той версией, от которой её начали: заметка
  // с тех пор менялась — сервер откажет, как любой правке, и текст останется в окне.
  const p = pendingEdits()[ed.path];
  try {
    let d = null;
    try { d = await api('/api/note?path=' + encodeURIComponent(ed.path)); } catch (err) { if (!(err instanceof Offline) || !p) throw err; }
    const text = p ? p.text : d.text;
    const m = text.match(FM);
    ed.fm.value = m ? m[1] : '';
    ed.gap = m ? m[2] : '\n';
    ed.body.value = m ? text.slice(m[0].length) : text;
    ed.fit();
    ed.rev = p ? p.rev : d.rev;
    ed.meta = d?.meta || ed.meta;
    drawProps(ed);
    ed.stuck = false;
    ed.save.hidden = true;                              // заметка сохраняется сама, кнопки нет (⌘S остался)
    $('.ed-fm', ed.el).hidden = false;
    $('.ed-attach', ed.el).hidden = $('.ed-more', ed.el).hidden = false;
    ed.body.disabled = ed.save.disabled = false;
    resetHistory(ed);
    ed.mark(false);
    if (p) { ed.mark(true, 'правка на телефоне — сохранится, когда будет связь', false, 'wait'); if (link.ok !== false) autosave(ed, 0); }
  } catch (err) { ed.mark(false, err.message, false, 'red'); ed.el.classList.add('is-refused'); }
  finally { ed.el.removeAttribute('aria-busy'); ed.el.querySelector('.ws-loader')?.remove(); }
}
// Отмена и возврат правки (Автор, 13.11: «случайно стёр — потерялся текст»). Своя история, а не браузерная: текст меняет
// и сам редактор (ссылка на файл, «---» в свойства, строки свойств), и такие правки браузер не отменяет. Снимок — текст,
// шапка и курсор; набор подряд — один шаг (пауза HIST_MS), большая правка разом (стёрли выделенное, вставили) — свой шаг,
// и текст до неё сохранён отдельно. История живёт, пока открыта вкладка. На телефоне кнопки ↶ ↷ — полосой над
// клавиатурой, как в Obsidian; на компьютере — ⌘Z и ⇧⌘Z (Ctrl+Z, Ctrl+Y).
const HIST_MS = 700, HIST_MAX = 300, HIST_BIG = 12;
const snap = ed => ({ body: ed.body.value, fm: ed.fm.value, s: ed.body.selectionStart, e: ed.body.selectionEnd });
const same = (a, b) => a && b && a.body === b.body && a.fm === b.fm;
function resetHistory(ed) {
  clearTimeout(ed.histTimer);
  ed.hist = [snap(ed)]; ed.histAt = 0; ed.last = snap(ed);
  drawHistory(ed);
}
function pushHistory(ed, x) {
  if (same(ed.hist[ed.histAt], x)) return;
  ed.hist.splice(ed.histAt + 1);
  ed.hist.push(x);
  if (ed.hist.length > HIST_MAX) ed.hist.shift();
  ed.histAt = ed.hist.length - 1;
}
function remember(ed) {
  if (!ed.hist) return;
  const now = snap(ed), was = ed.last;
  const big = Math.abs(now.body.length - was.body.length) + Math.abs(now.fm.length - was.fm.length) >= HIST_BIG;
  clearTimeout(ed.histTimer);
  if (big) { pushHistory(ed, was); pushHistory(ed, now); }
  else { ed.hist.splice(ed.histAt + 1); ed.histTimer = setTimeout(() => { pushHistory(ed, snap(ed)); drawHistory(ed); }, HIST_MS); }
  ed.last = now;
  drawHistory(ed);
}
function settleHistory(ed) {                             // набор ещё не стал шагом — сделать, прежде чем отменять
  if (ed.histTimer) { clearTimeout(ed.histTimer); ed.histTimer = 0; pushHistory(ed, snap(ed)); }
}
function replay(ed, x) {
  ed.replaying = true;
  ed.body.value = x.body;
  ed.fit();
  if (ed.fm.value !== x.fm) { ed.fm.value = x.fm; drawProps(ed); }
  try { ed.body.setSelectionRange(x.s ?? x.body.length, x.e ?? x.s ?? x.body.length); } catch { /* поле скрыто */ }
  ed.last = snap(ed);
  ed.onInput();
  ed.replaying = false;
  drawHistory(ed);
}
function undo(ed) {
  if (!ed.hist || ed.stuck || ed.body.disabled) return;
  settleHistory(ed);
  if (ed.histAt > 0) replay(ed, ed.hist[--ed.histAt]);
}
function redo(ed) {
  if (!ed.hist || ed.stuck || ed.body.disabled || ed.histTimer) return;
  if (ed.histAt < ed.hist.length - 1) replay(ed, ed.hist[++ed.histAt]);
}
// телефон: поле текста заметки — во всю высоту текста, листает его .ed-scroll; Safari, чтобы показать курсор над
// клавиатурой, листает страницу, а её оболочка держит на месте (visualViewport ниже) — и строка с курсором уходит под
// клавиатуру. Курсор ищем зеркалом поля (тот же шрифт и ширина) и долистываем .ed-scroll сами.
function keepCaret(ta) {
  const sc = ta?.closest('.ed-scroll');
  if (!sc || !sc.clientHeight) return;
  const cs = getComputedStyle(ta), m = document.createElement('div'), mark = document.createElement('span');
  for (const k of ['boxSizing', 'width', 'padding', 'border', 'font', 'letterSpacing', 'wordSpacing', 'lineHeight', 'tabSize', 'textIndent'])
    m.style[k] = cs[k];
  Object.assign(m.style, { position: 'absolute', visibility: 'hidden', top: '0', left: '-9999px', whiteSpace: 'pre-wrap', overflowWrap: 'break-word' });
  m.textContent = ta.value.slice(0, ta.selectionEnd);
  mark.textContent = '\u200b';
  m.append(mark); document.body.append(m);
  const y = ta.getBoundingClientRect().top + mark.offsetTop, lh = mark.offsetHeight || parseFloat(cs.lineHeight) || 24;
  m.remove();
  const box = sc.getBoundingClientRect(), pad = 8;
  if (y + lh > box.bottom - pad) sc.scrollTop += y + lh - (box.bottom - pad);
  else if (y < box.top + pad) sc.scrollTop -= box.top + pad - y;
}
function drawHistory(ed) {
  const pending = !!ed.histTimer && !same(ed.hist?.[ed.histAt], snap(ed));
  $('.ed-undo', ed.el).disabled = !ed.hist || (ed.histAt === 0 && !pending);
  $('.ed-redo', ed.el).disabled = !ed.hist || pending || ed.histAt >= ed.hist.length - 1;
}
function historyUI(ed) {
  const keys = $('.ed-keys', ed.el);
  // кнопка не забирает фокус у поля: клавиатура на телефоне остаётся, курсор — где был
  keys.addEventListener('pointerdown', e => { if (e.target.closest('button')) e.preventDefault(); });
  $('.ed-undo', keys).addEventListener('click', () => undo(ed));
  $('.ed-redo', keys).addEventListener('click', () => redo(ed));
  ed.el.addEventListener('focusin', e => { if (e.target.matches('textarea, input')) ed.el.classList.add('is-typing'); });
  ed.el.addEventListener('focusout', () => setTimeout(() => {
    if (!ed.el.contains(document.activeElement) || !document.activeElement.matches('textarea, input')) ed.el.classList.remove('is-typing');
  }));
}

// «⋯ → Удалить заметку»: заметка уходит в корзину хранилища .trash/ (edit.remove), не стирается — вернуть можно
// оттуда, в Obsidian или Finder. Несохранённая правка сначала записывается: в корзину уходит то, что видно в окне.
async function deleteNote(ed) {
  if (!ed.path || ed.body.disabled) return;
  if (!confirm(`Удалить «${titleOf(ed.key)}»? Заметка уйдёт в корзину хранилища (.trash) — вернуть можно оттуда.`)) return;
  clearTimeout(ed.timer);
  if (ed.dirty && !ed.stuck) await saveEditor(ed);
  if (ed.dirty || ed.stuck) return toast('правка не записана — заметка не удалена');
  try {
    const r = await api('/api/note/delete', { path: ed.path, rev: ed.rev });
    dropEdit(ed.path);
    const read = 'note:' + ed.path;
    closePane(ed.key, true);
    if (open.includes(read)) closePane(read, true);
    toast('в корзине: ' + r.trash);
  } catch (err) { toast(err instanceof Offline ? 'нет связи — заметка не удалена' : err.message); }
}

// Свойства как в Obsidian (задача 9): строки «ключ — значение» поверх текста шапки. Правда — текст (ed.fm, YAML как
// есть): строки его разбирают и собирают обратно; нетронутое свойство уходит байт в байт, тронутое — заново, в стиле
// своего (кавычки, отступ списка). Что строкой не правится (вложенное, многострочное) — своим текстом в строке.
// Служебные (created, updated… — ed.meta с сервера) спрятаны, но остаются и показываются кнопкой; «как текст» — вся
// шапка одним полем; «---» первой строкой текста — новое свойство.
const META = ['position', 'created', 'updated', 'modified', 'author', 'cssclasses', 'cssclass'];
const FM_KEY = /^([^\s#'"\-:?&*!|>%@`{}\[\],][^:]*?):(?:[ \t]+(.*?))?[ \t]*$/;
function fmBlocks(text) {
  const out = [];
  for (const l of String(text || '').split('\n')) {
    const m = l.match(FM_KEY);
    if (m) out.push({ key: m[1], val: m[2] ?? '', rest: [], raw: [l] });
    else if (out.length && out.at(-1).key !== null) { out.at(-1).rest.push(l); out.at(-1).raw.push(l); }
    else out.push({ key: null, raw: [l], rest: [] });                // комментарий или мусор до первого ключа — как есть
  }
  for (const b of out) if (b.key !== null) Object.assign(b, fmRead(b));
  return out;
}
function fmUnquote(v) {
  if (/^"(?:[^"\\]|\\.)*"$/.test(v)) { try { return { v: JSON.parse(v), q: '"' }; } catch { return null; } }
  if (/^'(?:[^']|'')*'$/.test(v)) return { v: v.slice(1, -1).replace(/''/g, "'"), q: "'" };
  if (/^["']/.test(v) || /\s#/.test(v) || /^[|>&*!%@`{]/.test(v)) return null;
  return { v, q: '' };
}
function fmRead(b) {
  const rest = b.rest.filter(l => l.trim());
  if (!rest.length && !/^\[(?!\[)/.test(b.val)) {                     // одно значение строкой
    const u = fmUnquote(b.val);
    return u ? { kind: 'text', value: u.v, q: u.q } : { kind: 'raw', value: b.val };
  }
  if (!rest.length) {                                                // [a, b] — список строкой, если он простой
    const inner = b.val.match(/^\[(.*)\]$/);
    const parts = inner ? (inner[1].trim() ? inner[1].split(',').map(x => fmUnquote(x.trim())) : []) : [null];
    return inner && !/[\[\]{}]/.test(inner[1]) && parts.every(Boolean)
      ? { kind: 'list', value: parts.map(x => x.v), q: parts[0]?.q || '', indent: '  ' } : { kind: 'raw', value: b.val };
  }
  const items = rest.map(l => l.match(/^(\s*)-(?:\s+(.*))?$/));
  const one = items.every(m => m && m[1] === items[0][1]) && !b.val;
  const vals = one ? items.map(m => fmUnquote((m[2] || '').trim())) : [null];
  if (one && vals.every(Boolean)) return { kind: 'list', value: vals.map(x => x.v), q: vals.find(x => x.q)?.q || '', indent: items[0][1] };
  return { kind: 'raw', value: [b.val, ...b.rest].join('\n').replace(/\n+$/, '') };
}
function fmQuote(v, q) {
  v = String(v);
  if (q === '"') return JSON.stringify(v);
  const plain = v && !/^[\s\-?:,\[\]{}#&*!|>'"%@`]/.test(v) && !/:(\s|$)|\s#|\s$|\n/.test(v);
  if (q === "'" && !/\n/.test(v)) return "'" + v.replace(/'/g, "''") + "'";
  return plain ? v : JSON.stringify(v);
}
function fmWrite(b) {
  if (!b.dirty) return b.raw.join('\n');
  if (b.kind === 'text') return b.value === '' && !b.q ? b.key + ':' : `${b.key}: ${fmQuote(b.value, b.q)}`;
  if (b.kind === 'list') {
    const items = b.value.map(x => String(x).trim()).filter(Boolean);
    return items.length ? b.key + ':\n' + items.map(x => `${b.indent || '  '}- ${fmQuote(x, b.q)}`).join('\n') : b.key + ': []';
  }
  const [first, ...more] = String(b.value).split('\n');                // своим текстом: первая строка — после ключа
  return b.key + ':' + (first.trim() ? ' ' + first : '') + more.map(l => '\n' + l).join('');
}
function propsUI(ed) {
  const box = $('.ed-fm', ed.el);
  $('.ed-add', box).addEventListener('click', () => addProp(ed));
  $('.ed-meta', box).addEventListener('click', () => { ed.showMeta = !ed.showMeta; drawProps(ed); });
  $('.ed-raw', box).addEventListener('click', () => {
    ed.rawFm = !ed.rawFm;
    drawProps(ed);
    (ed.rawFm ? ed.fm : $('.ed-rows input', box))?.focus();
  });
  const rows = $('.ed-rows', box);
  rows.addEventListener('input', e => {
    const row = e.target.closest('.ed-prop');
    const b = row && ed.blocks[+row.dataset.i];
    if (!b) return;
    if (e.target.matches('.ed-k')) {
      const k = e.target.value.trim();
      const bad = !/^[^\s#'"\-:?&*!|>%@`{}\[\],][^:]*$/.test(k) || ed.blocks.some(x => x !== b && x.key === k);
      e.target.classList.toggle('is-bad', bad);
      e.target.title = bad ? (k ? 'такое имя уже есть или в нём «:» и служебные знаки' : 'имя свойства') : '';
      if (bad) return;
      b.key = k;
    } else if (e.target.matches('.ed-v')) {
      b.value = b.kind === 'list' ? e.target.value.split('\n') : e.target.value;
      if (b.kind === 'list') e.target.rows = Math.max(1, e.target.value.split('\n').length);
    }
    b.dirty = true;
    syncProps(ed);
  });
  rows.addEventListener('click', e => {
    const x = e.target.closest('.ed-x');
    if (!x) return;
    ed.blocks.splice(+x.closest('.ed-prop').dataset.i, 1);
    syncProps(ed);
    drawProps(ed, false);
  });
  rows.addEventListener('keydown', e => {                  // ↩ в имени — к значению, в последнем значении — новое свойство
    if (e.key !== 'Enter' || e.metaKey || e.ctrlKey || e.target.matches('textarea')) return;
    e.preventDefault();
    if (e.target.matches('.ed-k')) e.target.closest('.ed-prop').querySelector('.ed-v')?.focus();
    else if (!e.target.closest('.ed-prop').nextElementSibling) addProp(ed); else ed.body.focus();
  });
}
// Шапка собирается из строк; новая пустая строка (без имени) в текст не идёт, пока ей не дали имя.
function syncProps(ed) {
  const text = ed.blocks.filter(b => b.key !== '').map(fmWrite).join('\n').replace(/\n+$/, '');
  if (text === ed.fm.value) return;
  ed.fm.value = text;
  ed.onInput();
}
function drawProps(ed, parse = true) {
  const box = $('.ed-fm', ed.el);
  if (parse) ed.blocks = fmBlocks(ed.fm.value);
  const hide = new Set(ed.meta || META);
  const meta = ed.blocks.filter(b => b.key && hide.has(b.key)).length;
  const btn = $('.ed-meta', box);
  btn.hidden = !meta || ed.rawFm;
  btn.textContent = (ed.showMeta ? 'скрыть служебные' : 'служебные') + ' · ' + meta;
  $('.ed-raw', box).textContent = ed.rawFm ? 'строками' : 'как текст';
  $('.ed-add', box).hidden = ed.rawFm;
  ed.fm.hidden = !ed.rawFm;
  const rows = $('.ed-rows', box);
  rows.hidden = ed.rawFm;
  box.classList.toggle('is-empty', !ed.rawFm && !ed.blocks.some(b => b.key !== null));
  if (ed.rawFm) return;
  rows.innerHTML = ed.blocks.map((b, i) => {
    if (b.key === null || (hide.has(b.key) && !ed.showMeta)) return '';
    const v = b.kind === 'list' ? b.value.join('\n') : String(b.value ?? '');
    const field = b.kind === 'text'
      ? `<input class="ed-v" value="${esc(v)}" aria-label="${esc(b.key || 'значение')}" spellcheck="false">`
      : `<textarea class="ed-v${b.kind === 'raw' ? ' is-raw' : ''}" rows="${Math.max(1, v.split('\n').length)}" spellcheck="false" aria-label="${esc(b.key || 'значение')}"`
        + ` placeholder="${b.kind === 'list' ? 'по одному на строку' : ''}"${b.kind === 'raw' ? ' title="вложенное или многострочное — правится текстом YAML"' : ''}>${esc(v)}</textarea>`;
    return `<div class="ed-prop${hide.has(b.key) ? ' is-meta' : ''}" data-i="${i}"><input class="ed-k" value="${esc(b.key)}" placeholder="имя" aria-label="имя свойства" spellcheck="false">`
      + `${field}<button type="button" class="ed-x" aria-label="убрать свойство ${esc(b.key)}" title="убрать">×</button></div>`;
  }).join('');
}
function addProp(ed) {
  if (ed.rawFm) { ed.rawFm = false; drawProps(ed); }
  ed.blocks.push({ key: '', kind: 'text', value: '', q: '', dirty: true, raw: [], rest: [] });
  drawProps(ed, false);
  $('.ed-fm', ed.el).hidden = false;
  const all = ed.el.querySelectorAll('.ed-prop .ed-k');
  all[all.length - 1]?.focus();
}
// «---» первой строкой текста, как в Obsidian: строка уходит из текста, в свойствах — новое, курсор в его имени.
function propsFromDashes(ed) {
  const b = ed.body;
  if (ed.key === 'new' || ed.stuck || b.value.split('\n')[0].trim() !== '---' || b.selectionStart > 4) return false;
  b.value = b.value.replace(/^---[ \t]*\n?/, '');
  ed.onInput();
  addProp(ed);
  return true;
}
// Файл к заметке: сервер кладёт его рядом с ней (<папка>/files/, edit.attach), ссылку ![[…]] в текст вставляет редактор —
// там, где курсор, — и она уходит обычной правкой (заметку пишет один писатель). Без связи файл не прикрепить: он не
// ждёт на телефоне, в отличие от текста.
async function attachFiles(ed, files) {
  if (!ed.path || ed.stuck || ed.body.disabled) return toast('файл прикрепляется к сохранённой заметке');
  for (const file of files) {
    ed.mark(ed.dirty, 'прикрепляю ' + file.name + '…', false, 'wait');
    try {
      const d = await new Promise((resolve, reject) => {
        const x = new XMLHttpRequest();
        x.open('POST', '/api/note/attach?path=' + encodeURIComponent(ed.path) + '&name=' + encodeURIComponent(file.name));
        x.setRequestHeader('X-Workspace', '1');
        x.upload.onprogress = e => { if (e.lengthComputable) ed.mark(ed.dirty, `прикрепляю ${file.name} · ${Math.floor(e.loaded / e.total * 100)}%`, false, 'wait'); };
        x.onload = () => {
          let r = {};
          try { r = JSON.parse(x.responseText); } catch { /* не JSON — ошибка по статусу */ }
          if (x.status === 401 && r.login) { location.replace('/login'); return reject(new Error('нужен вход')); }
          if ([502, 503, 504].includes(x.status)) return reject(new Error('нет связи: Мак не отвечает — файл не прикреплён'));
          if (x.status < 200 || x.status >= 300) return reject(new Error(r.error || 'ошибка ' + x.status));
          resolve(r);
        };
        x.onerror = () => reject(new Error('нет связи — файл не прикреплён'));
        x.send(file);
      });
      const b = ed.body, at = b.selectionEnd ?? b.value.length;
      const before = b.value.slice(0, at), after = b.value.slice(at);
      const ins = (before && !before.endsWith('\n') ? '\n' : '') + d.link + (after.startsWith('\n') ? '' : '\n');
      b.value = before + ins + after;
      ed.fit();
      b.selectionStart = b.selectionEnd = at + ins.length;
      ed.onInput();
      toast('прикреплено: ' + d.path);
    } catch (err) { ed.mark(ed.dirty, file.name + ': ' + err.message, true); toast(file.name + ': ' + err.message); return; }
  }
}
function editorText(ed) {
  const fm = ed.fm.value.trim();
  return (fm ? `---\n${fm}\n---\n${ed.gap || '\n'}` : '') + ed.body.value;
}
// Заметка сохраняется сама: через паузу в наборе, при уходе со страницы и по ⌘S. Новая — через паузу подлиннее
// (из первой строки сервер берёт имя файла — не резать его на полуслове), дальше вкладка правит её как любую.
// Нет связи — текст остаётся на телефоне (черновик новой — в браузере, правка — в «правках с телефона») и уходит сам,
// когда связь вернётся (setLink); отказ сервера (заметка изменилась с открытия) — автосохранение встаёт, текст в окне.
const AUTOSAVE_MS = 800, NEW_MS = 3000;
function autosave(ed, ms) {
  clearTimeout(ed.timer);
  if (!ed.stuck) ed.timer = setTimeout(() => saveEditor(ed), ms ?? (ed.key === 'new' ? NEW_MS : AUTOSAVE_MS));
}
function flushEditors() {
  for (const ed of editors.values()) if (ed.dirty && !ed.stuck) { clearTimeout(ed.timer); saveEditor(ed); }
}
document.addEventListener('visibilitychange', () => { if (document.hidden) flushEditors(); });
addEventListener('pagehide', flushEditors);
// final — вкладку закрывают: новая без связи уходит в очередь телефона, а не ждёт в черновике.
async function saveEditor(ed, final = false) {
  if (ed.body.disabled) return;
  if (ed.busy) { ed.again = true; return; }             // идёт запись — допишем следом
  if (ed.key === 'new' ? !ed.body.value.trim() || ed.stuck : !ed.dirty || ed.stuck) return;
  ed.busy = true;
  ed.save.disabled = true;
  try {
    if (ed.key === 'new') {
      const sent = ed.body.value;
      ed.cid ||= newId();                               // потерялся ответ — повтор не создаст вторую заметку
      let r;
      try { r = await api('/api/note/new', { text: sent, id: ed.cid }); } catch (err) {
        if (!(err instanceof Offline)) throw err;
        setLink(false, err.why);
        if (!final) return ed.mark(true, 'на телефоне — уйдёт во входящие, когда будет связь', false, 'wait');
        queueNote(ed.body.value, ed.cid);               // закрывают без связи — заметка ждёт в очереди телефона
        ed.body.value = ''; ed.cid = null; ed.fit();
        ed.mark(false, 'на телефоне — уйдёт, когда будет связь', false, 'wait');
        return toast('Нет связи: заметка сохранена на телефоне и уйдёт сама');
      }
      setLink(true);
      store.set('draft', '');
      const key = 'edit:' + r.path;                     // дальше это обычная заметка: вкладка становится её правкой
      editors.delete('new');
      ed.key = key; ed.path = r.path; ed.el.dataset.key = key;
      editors.set(key, ed);
      open = open.map(k => k === 'new' ? key : k);
      if (active === 'new') active = key;
      store.set('active', active);
      save();
      render();
      // Шапку и версию — с диска, текст — свой: пока заметка создавалась, могли печатать дальше.
      const d = await api('/api/note?path=' + encodeURIComponent(ed.path));
      const m = d.text.match(FM);
      ed.fm.value = m ? m[1] : '';
      ed.gap = m ? m[2] : '\n';
      ed.rev = d.rev;
      ed.meta = d.meta || ed.meta;
      drawProps(ed);
      $('.ed-fm', ed.el).hidden = false;
      $('.ed-attach', ed.el).hidden = $('.ed-more', ed.el).hidden = false;
      if (ed.body.value.trim() === sent.trim()) ed.mark(false, 'во входящих');
      else { ed.mark(true); ed.again = true; }
    } else {
      const text = editorText(ed);
      let r;
      try { r = await api('/api/note/save', { path: ed.path, text, rev: ed.rev }); } catch (err) {
        if (!(err instanceof Offline)) { ed.stuck = true; throw err; }
        keepEdit(ed.path, text, ed.rev);                // на телефоне: переживёт и закрытие вкладки, и перезапуск
        setLink(false, err.why);
        return ed.mark(true, 'на телефоне — сохранится, когда будет связь', false, 'wait');
      }
      dropEdit(ed.path);
      setLink(true);
      ed.rev = r.rev;
      if (editorText(ed) === text)                      // пока писали, не печатали — всё на диске
        ed.mark(false, 'сохранено ' + new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }));
      else ed.again = true;
      stage.querySelector(`iframe[data-key="${CSS.escape('note:' + ed.path)}"]`)?.contentWindow?.postMessage({ type: 'workspace-reload' }, '*');
    }
  } catch (err) { ed.mark(true, err.message, true); toast(err.message); }
  finally {
    ed.busy = false; ed.save.disabled = ed.body.disabled;
    if (ed.again) { ed.again = false; autosave(ed, 0); }
  }
}
addEventListener('beforeunload', e => {                  // правка заметки не теряется молча; черновик новой и так помнится
  if ([...editors.values()].some(ed => ed.dirty && ed.key !== 'new' && !pendingEdits()[ed.path])) e.preventDefault();
  // новая с текстом: pagehide уже отправил её (flushEditors), черновик в браузере — до ответа сервера
});

// --- связь и то, что ждёт на телефоне (решение владельца 08.11: отдельного режима «Мак не в сети» нет). Пульт всегда
// открывается обычным — из последнего состояния (копия в телефоне) — и обновляется в фоне; нет связи — видно старое,
// заметки пишутся как обычно и ждут на телефоне, связь вернулась — уходят сами. Что со связью — строкой в карточке
// «Сервер» на страницах (page.js получает workspace-link), а не отдельным экраном.
let link = store.get('link', { ok: null, at: 0, why: '' });   // ok: true — пульт ответил; false — нет; at — когда отвечал
function setLink(ok, why) {
  const was = link.ok;
  // Хаб молчит, а сервис статистики на сервере отвечал минуту-другую назад — это не «нет связи»: компьютер выключен,
  // сервер работает, заметки уходят в ящик на сервере (dropQueue).
  const serverUp = Date.now() - statsAt.health < 3 * 60e3;
  link = ok ? { ok: true, at: Date.now(), why: '' }
    : { ok: false, at: link.at, why: serverUp ? 'компьютер не в сети · сервер работает' : (why || 'сервер не отвечает') };
  store.set('link', link);
  document.body.classList.toggle('is-unlinked', !ok);
  tellLink();
  if (ok && was === false) {                            // связь вернулась: очередь, правки с телефона, открытые черновики
    flush();
    flushEdits();
    flushTasks();
    for (const ed of editors.values()) if (ed.dirty && !ed.stuck && !ed.busy) autosave(ed, 0);
  }
}
function tellLink(f) {
  const msg = { type: 'workspace-link', ok: link.ok, at: link.at, why: link.why };
  for (const x of f ? [f] : stage.querySelectorAll('iframe')) x.contentWindow?.postMessage(msg, '*');
}

// Сервис статистики оболочка спрашивает сама, мимо Мака (S.stats — адрес и токен, приходят только после входа):
// жизненные показатели раз в минуту, полный ответ раз в пять минут — и только пока пульт на экране. Мак спит — виджет
// «Сервер» и приложения всё равно свежие. Страницам — workspace-stats (только своему адресу страниц: в ответе почта).
// Копия — в телефоне рядом с копией состояния; страница входа стирает обе (login.js).
const HEALTH_MS = 60e3, STATS_MS = 300e3;
let stats = store.get('stats', { health: null, stats: null }), statsAt = { health: 0, stats: 0 }, polling = false;
async function pollStats() {
  const cfg = S?.stats;
  if (polling || !cfg?.url || !cfg?.token || document.hidden) return;
  const now = Date.now(), full = now - statsAt.stats >= STATS_MS;
  if (!full && now - statsAt.health < HEALTH_MS) return;
  polling = true;
  try {
    const r = await fetch(cfg.url + '/stats' + (full ? '' : '?health=1'),
      { headers: { Authorization: 'Bearer ' + cfg.token }, cache: 'no-store', credentials: 'omit', signal: AbortSignal.timeout?.(15000) });
    if (!r.ok) throw new Error(String(r.status));
    const d = await r.json();
    statsAt.health = now;
    if (full) { statsAt.stats = now; stats = { stats: d, health: d.health || stats.health }; }
    else stats = { ...stats, health: d };
    store.set('stats', stats);
    tellStats();
  } catch { /* нет сети или сервис молчит — остаётся прежнее, страница покажет время проверки */ }
  finally { polling = false; }
}
function tellStats(f) {
  if (!stats.health && !stats.stats) return;
  const msg = { type: 'workspace-stats', health: stats.health, stats: stats.stats };
  for (const x of f ? [f] : stage.querySelectorAll('iframe')) x.contentWindow?.postMessage(msg, pagesOrigin());
}
setInterval(pollStats, 15e3);
document.addEventListener('visibilitychange', () => { if (!document.hidden) pollStats(); });

// Новые заметки, написанные без связи и закрытые до её возвращения. У каждой свой номер — повтор после потерянного
// ответа второй заметки не создаст (edit.py).
const queue = () => store.get('queue', []);
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12));
function queueNote(text, id) {
  if (!text.trim()) return;
  store.set('queue', [...queue(), { id: id || newId(), at: Date.now(), text }]);
  store.set('draft', '');
  drawQueue();
  if (link.ok === false) dropQueue();                   // хаба нет прямо сейчас — сразу в ящик на сервере
}
setInterval(() => { if (link.ok === false && !document.hidden) dropQueue(); }, 30e3);
let flushing = false;
async function flush() {
  if (flushing || !queue().length) return;
  flushing = true;
  let sent = 0;
  try {
    for (const n of queue()) {
      try {
        await api('/api/note/new', { text: n.text, id: n.id, at: n.at });
        store.set('queue', queue().filter(x => x.id !== n.id));
        sent++;
      } catch (err) {
        if (err instanceof Offline) { flushing = false; return dropQueue(); }   // хаба нет — в ящик на сервере, если он есть
        store.set('queue', queue().map(x => x.id === n.id ? { ...x, error: err.message } : x));
      }
    }
  } finally { flushing = false; drawQueue(); }
  if (sent) toast(`Ушло во входящие с телефона: ${sent}`);
}

// Ящик на сервере (S.drop, lifeos/server/drop.py): хаб — компьютер владельца — выключен, а заметка не должна жить
// только в телефоне. Каждая шифруется здесь открытым ключом владельца: свежий ключ AES-256-GCM шифрует {id, at, text},
// RSA-OAEP-256 заворачивает его. Сервер хранит только шифр; открывает хаб (`lifeos drop pull`) и пишет заметку тем же
// edit.new с тем же номером — повтора не будет. Правки и задачи ждут хаба: им нужна версия заметки.
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = (s) => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function sealNote(n, spki) {
  const pub = await crypto.subtle.importKey('spki', unb64(spki), { name: 'RSA-OAEP', hash: 'SHA-256' }, false, ['encrypt']);
  const aes = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt']);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const c = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, aes, new TextEncoder().encode(JSON.stringify({ id: n.id, at: n.at, text: n.text })));
  const k = await crypto.subtle.encrypt({ name: 'RSA-OAEP' }, pub, await crypto.subtle.exportKey('raw', aes));
  return { v: 1, k: b64(k), iv: b64(iv), c: b64(c) };
}
let dropping = false;
async function dropQueue() {
  const box = S?.drop;
  if (dropping || !box?.url || !box?.token || !box?.key || !queue().length || !crypto.subtle) return;
  dropping = true;
  let sent = 0;
  try {
    for (const n of queue()) {
      try {
        const r = await fetch(box.url, { method: 'POST', body: JSON.stringify(await sealNote(n, box.key)), cache: 'no-store',
          credentials: 'omit', headers: { Authorization: 'Bearer ' + box.token, 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout?.(15000) });
        if (!r.ok) break;                             // ящик не принял — заметка остаётся в телефоне, как раньше
        store.set('queue', queue().filter(x => x.id !== n.id));
        sent++;
      } catch { break; }                              // и сервера нет — ждём связи
    }
  } finally { dropping = false; drawQueue(); }
  if (sent) toast(`На сервер, зашифровано: ${sent} — во входящие, когда включится компьютер`);
}

// Правки заметок, не сохранённые без связи: путь → текст и версия, от которой правили. Открытый редактор досылает
// свою сам; закрытые — flushEdits. Заметка с тех пор менялась — отказ сервера, правка остаётся здесь с ошибкой.
const pendingEdits = () => store.get('edits', {});
function keepEdit(path, text, rev) { store.set('edits', { ...pendingEdits(), [path]: { text, rev, at: Date.now() } }); drawQueue(); }
function dropEdit(path) { const e = pendingEdits(); if (path in e) { delete e[path]; store.set('edits', e); drawQueue(); } }
async function flushEdits() {
  let saved = 0;
  for (const [path, p] of Object.entries(pendingEdits())) {
    if (editors.has('edit:' + path)) continue;
    try {
      await api('/api/note/save', { path, text: p.text, rev: p.rev });
      dropEdit(path);
      saved++;
    } catch (err) {
      if (err instanceof Offline) break;
      store.set('edits', { ...pendingEdits(), [path]: { ...p, error: err.message } });
    }
  }
  drawQueue();
  if (saved) toast(`Сохранено правок с телефона: ${saved}`);
}

// Задачи с пульта (решение 10.11): правка строки — галочка, день, время, срок, приоритет — и «создать заметку».
// Правка без связи ждёт в очереди телефона и уходит, когда связь вернётся (как правки заметок, решение 08.11);
// заметку без связи не создать — она сразу открывается в редакторе.
const pendingTasks = () => store.get('tasks', []);
async function taskOp(d) {
  const t = d.task || {};
  const where = { file: String(t.file || ''), line: t.line, raw: String(t.raw || '') };
  if (d.op === 'set') {
    try {
      const r = await api('/api/task/set', { ...where, change: d.change || {} });
      dataChanged();
      return r;
    } catch (err) {
      if (!(err instanceof Offline)) throw err;
      store.set('tasks', [...pendingTasks(), { id: newId(), at: Date.now(), ...where, change: d.change || {} }]);
      drawQueue();
      return { queued: true };
    }
  }
  if (d.op === 'note') {
    const r = await api('/api/task/note', where);
    dataChanged();
    openPane('edit:' + r.path);
    return r;
  }
  throw new Error('не знаю, что сделать с задачей: ' + d.op);
}
async function flushTasks() {
  let saved = 0;
  const moved = {};                                     // строка до правки → после: следующая правка той же задачи
  for (const x of pendingTasks()) {
    if (x.error) continue;
    try {
      const r = await api('/api/task/set', { file: x.file, line: x.line, raw: moved[x.file + '\n' + x.raw] || x.raw, change: x.change });
      moved[x.file + '\n' + x.raw] = r.raw;
      store.set('tasks', pendingTasks().filter(y => y.id !== x.id));
      saved++;
    } catch (err) {
      if (err instanceof Offline) break;
      store.set('tasks', pendingTasks().map(y => y.id === x.id ? { ...y, error: err.message } : y));
    }
  }
  drawQueue();
  if (saved) { dataChanged(); toast(`Задачи с телефона: правок ${saved}`); }
}

// Что ждёт — под новой заметкой: заметки очереди и правки, с кнопкой «Удалить»; правку с ошибкой можно открыть.
function drawQueue() {
  const rows = queue().map(n => ({ id: 'q:' + n.id, at: n.at, text: n.text.trim().slice(0, 140), error: n.error }))
    .concat(Object.entries(pendingEdits()).map(([path, p]) => ({ id: 'e:' + path, at: p.at, text: 'правка: ' + path, error: p.error, path })))
    .concat(pendingTasks().map(x => ({ id: 't:' + x.id, at: x.at, text: 'задача: ' + x.raw.replace(/^\s*[-*] \[.\]\s*/, '').slice(0, 120), error: x.error })));
  for (const box of document.querySelectorAll('.ed-queue')) {
    box.hidden = !rows.length;
    $('small', box).textContent = rows.length || '';
    $('ol', box).innerHTML = rows.map(r => `<li><small>${esc(when(r.at / 1000))}</small><span>${r.path ? `<a href="#" data-edit="${esc(r.path)}">${esc(r.text)}</a>` : esc(r.text)}</span>`
      + (r.error ? `<b class="err">${esc(r.error)}</b>` : '') + `<button type="button" data-drop="${esc(r.id)}">Удалить</button></li>`).join('');
  }
}
stage.addEventListener('click', e => {
  const go = e.target.closest('.ed-queue [data-edit]');
  if (go) { e.preventDefault(); return openPane('edit:' + go.dataset.edit); }
  const b = e.target.closest('.ed-queue [data-drop]');
  if (!b || !confirm('Удалить с телефона? На Мак это уже не попадёт.')) return;
  const [kind, id] = [b.dataset.drop.slice(0, 1), b.dataset.drop.slice(2)];
  if (kind === 'q') store.set('queue', queue().filter(x => x.id !== id));
  else if (kind === 't') store.set('tasks', pendingTasks().filter(x => x.id !== id));
  else dropEdit(id);
  drawQueue();
});
addEventListener('online', () => refresh());
document.addEventListener('visibilitychange', () => { if (!document.hidden && link.ok === false) refresh(); });

function reloadPanes() {
  stage.querySelectorAll('iframe').forEach(f => f.contentWindow?.postMessage({ type: 'workspace-reload' }, '*'));
}

// --- чат ---

// Markdown ответа — как в чате Claude: заголовки, списки (с вложенностью), цитаты, таблицы, код с кнопкой «копировать»
function picture(path, alt) {
  const name = alt || path.split(/[\\/]/).pop();
  return `<chat-picture data-path="${esc(path)}" data-alt="${esc(name)}">${esc(name)}</chat-picture>`;
}
function showPicture(blob, name, alt) {
  const dialog = document.createElement('dialog'), src = URL.createObjectURL(blob);
  dialog.className = 'chat-viewer';
  dialog.setAttribute('aria-label', alt);
  dialog.innerHTML = `<img src="${src}" alt="${esc(alt)}"><footer><a download="${esc(name)}" href="${src}">Скачать</a>
    <button type="button" autofocus>Закрыть</button></footer>`;
  dialog.addEventListener('click', e => { if (!e.target.closest('a')) dialog.close(); });
  dialog.addEventListener('close', () => { URL.revokeObjectURL(src); dialog.remove(); });
  document.body.append(dialog);
  dialog.showModal();
}

// Use the authenticated shell API only when a preview comes into view. No image paths in URLs.
const pictures = new IntersectionObserver(entries => {
  for (const {target, isIntersecting} of entries) if (isIntersecting && target.isConnected) {
    pictures.unobserve(target);
    target.load();
  }
}, {rootMargin:'200px'});
customElements.define('chat-picture', class extends HTMLElement {
  connectedCallback() {
    // The streamed Markdown is replaced on each token. Load once the message is committed.
    if (!this.closest('.live')) pictures.observe(this);
  }
  disconnectedCallback() {
    pictures.unobserve(this);
    this.request?.abort();
    if (this.src) URL.revokeObjectURL(this.src);
  }
  async load() {
    const {path, alt} = this.dataset, request = this.request = new AbortController();
    try {
      const r = await fetch('/api/chat-image', {method:'POST', headers:{'X-Workspace':'1','Content-Type':'application/json'},
        body:JSON.stringify({path}), signal:request.signal, cache:'no-store'});
      if (!r.ok) throw new Error();
      const blob = await r.blob();
      if (request.signal.aborted) return;
      const button = document.createElement('button'), img = new Image();
      button.type = 'button';
      button.setAttribute('aria-label', 'Увеличить · ' + alt);
      button.onclick = () => showPicture(blob, path.split(/[\\/]/).pop(), alt);
      img.alt = alt;
      img.src = this.src = URL.createObjectURL(blob);
      await img.decode();
      if (request.signal.aborted) return;
      const log = $('#log'), stick = log.scrollHeight - log.scrollTop - log.clientHeight < 100;
      button.append(img);
      this.replaceChildren(button);
      if (stick) toBottom();
    } catch {
      if (!request.signal.aborted) this.textContent = alt + ' · изображение недоступно';
    }
  }
});

function inline(t) {
  return t.split(/(`[^`]+`)/).map((part, i) => {
    if (i % 2) return '<code>' + esc(part.slice(1, -1)) + '</code>';
    return part.split(/(!?\[[^\]]*\]\((?:<[^>]+>|[^()\n]*(?:\([^()]*\)[^()\n]*)*)\)|!\[\[[^\]]+\]\])/g).map((token, n) => {
      if (n % 2) {
        const link = token.match(/^!?\[([^\]]*)\]\((.*)\)$/);
        const [raw, alt] = link ? [link[2].replace(/^<(.*)>$/, '$1'), link[1]] : token.slice(3, -2).split('|');
        let path = raw;
        try { path = decodeURIComponent(raw); } catch { /* literal percent sign */ }
        if (/\.(png|jpe?g|gif|webp)$/i.test(path) && !/^(?:[a-z][\w+.-]*:|\/\/)/i.test(path.replace(/^[a-z]:[\\/]/i, ''))) {
          return picture(path, alt);
        }
      }
      return formatInline(token);
    }).join('');
  }).join('');
}
function formatInline(part) {
  return esc(part)
      .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
      .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, '$1<i>$2</i>')
      .replace(/~~([^~]+)~~/g, '<s>$1</s>')
      .replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (m, n, a) => `<a class="wl" data-note="${n}">${a || n.split('/').pop()}</a>`)
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
}
function md(text) {
  const lines = String(text || '').replace(/\r/g, '').split('\n'), out = [];
  const isList = l => /^\s*([-*+]|\d+[.)])\s+/.test(l);
  const isBlockStart = l => /^```|^#{1,6}\s|^>|^\s*(---|\*\*\*)\s*$/.test(l) || isList(l) || /^\|.*\|\s*$/.test(l);
  for (let i = 0; i < lines.length;) {
    const l = lines[i];
    if (/^```/.test(l)) {
      const lang = l.slice(3).trim(), code = [];
      for (i++; i < lines.length && !/^```/.test(lines[i]); i++) code.push(lines[i]);
      i++;
      out.push(`<div class="code"><div class="code-head"><span>${esc(lang || 'код')}</span><button type="button" data-copy>${ICON.copy}<span>Копировать</span></button></div><pre><code>${esc(code.join('\n'))}</code></pre></div>`);
      continue;
    }
    const h = l.match(/^(#{1,6})\s+(.*)$/);
    if (h) { const n = Math.min(4, h[1].length + 1); out.push(`<h${n}>${inline(h[2])}</h${n}>`); i++; continue; }
    if (/^\s*(---|\*\*\*)\s*$/.test(l)) { out.push('<hr>'); i++; continue; }
    if (/^>/.test(l)) {
      const q = [];
      for (; i < lines.length && /^>/.test(lines[i]); i++) q.push(lines[i].replace(/^>\s?/, ''));
      out.push('<blockquote>' + md(q.join('\n')) + '</blockquote>');
      continue;
    }
    if (/^\|.*\|\s*$/.test(l) && /^\|[\s:|-]+\|\s*$/.test(lines[i + 1] || '')) {
      const row = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
      const head = row(l), body = [];
      for (i += 2; i < lines.length && /^\|.*\|\s*$/.test(lines[i]); i++) body.push(row(lines[i]));
      out.push('<div class="table"><table><thead><tr>' + head.map(c => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>'
        + body.map(r => '<tr>' + r.map(c => `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table></div>');
      continue;
    }
    if (isList(l)) {
      const items = [];
      for (; i < lines.length && (isList(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length)); i++) items.push(lines[i]);
      out.push(list(items));
      continue;
    }
    if (!l.trim()) { i++; continue; }
    const para = [];
    for (; i < lines.length && lines[i].trim() && !isBlockStart(lines[i]); i++) para.push(lines[i]);
    if (!para.length) { para.push(l); i++; }
    out.push('<p>' + para.map(inline).join('<br>') + '</p>');
  }
  return out.join('');
}
function list(items) {                         // список с вложенностью по отступу
  const ind = l => l.match(/^\s*/)[0].replace(/\t/g, '  ').length;
  const base = ind(items[0]), ordered = /^\s*\d/.test(items[0]);
  let html = `<${ordered ? 'ol' : 'ul'}>`, sub = [];
  const flush = () => { if (sub.length) { html = html.replace(/<\/li>$/, '') + list(sub) + '</li>'; sub = []; } };
  for (const it of items) {
    if (ind(it) > base) { sub.push(it); continue; }
    flush();
    const t = it.replace(/^\s*([-*+]|\d+[.)])\s+/, '');
    const task = t.match(/^\[( |x|X)\]\s+(.*)$/);
    html += '<li>' + (task ? `<span class="box${task[1] === ' ' ? '' : ' on'}"></span>${inline(task[2])}` : inline(t)) + '</li>';
  }
  flush();
  return html + `</${ordered ? 'ol' : 'ul'}>`;
}

chatEl.addEventListener('click', e => {
  const a = e.target.closest('[data-note]');
  if (!a) return;
  e.preventDefault();
  openNote(a.dataset.note).catch(err => toast(err.message));
});

// затронутые заметки — из графа хода, а не со слов модели: записанное видно всегда
function touched(g) {
  if (!g || !(g.read?.length || g.wrote?.length)) return '';
  const list = ps => ps.map(p => `<li><a class="wl" data-note="${esc(p)}">${esc(p)}</a></li>`).join('');
  return `<details class="touched"><summary>прочитано ${g.read.length} · записано ${g.wrote.length}</summary>`
    + (g.wrote.length ? `<p>записано:</p><ul>${list(g.wrote)}</ul>` : '') + (g.read.length ? `<p>прочитано:</p><ul>${list(g.read)}</ul>` : '') + '</details>';
}

const steps = n => n + ' ' + (n % 10 === 1 && n % 100 !== 11 ? 'действие' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'действия' : 'действий');
function activityHtml(m, open = false) {
  const rows = m.activity?.length ? m.activity.filter(Boolean) : (m.steps || []).map(text => ({kind:'tool', text}));
  if (!rows.length) return '';
  const count = rows.filter(r => r.kind === 'tool').length;
  return `<details class="steps"${open ? ' open' : ''}><summary>Ход работы${count ? ' · ' + steps(count) : ''}</summary><ul>`
    + rows.map(row => `<li class="${row.kind === 'summary' ? 'summary' : 'tool'}">${esc(row.text)}</li>`).join('') + '</ul></details>';
}
function msgHtml(m) {
  if (m.role === 'user') return `<div class="msg user">${esc(m.text)}${(m.images || []).map(path => picture(path)).join('')}</div>`;
  return `<div class="msg model">` + activityHtml(m)
    + `<div class="body">${md(m.text)}</div>` + touched(m.graph)
    + (m.error ? `<p class="err">${esc(m.error)}</p>` : '') + (m.note ? `<p class="note">${esc(m.note)}</p>` : '')
    + (m.rev ? `<p class="rev">страницы сохранены версией ${esc(m.rev)}</p>` : '')
    + (m.text ? `<div class="acts"><button type="button" class="icon-btn" data-copy-msg title="Скопировать ответ" aria-label="Скопировать ответ">${ICON.copy}</button></div>` : '') + '</div>';
}

function say(text, kind) {
  const log = $('#log');
  log.insertAdjacentHTML('beforeend', `<div class="msg model"><p class="${kind === 'info' ? 'rev' : 'err'}">${esc(text)}</p></div>`);
  log.scrollTop = log.scrollHeight;
}

const mine = () => isBusy(sid);
// лента чата внизу. Чат скрыт (свёрнут, другая вкладка, телефон на странице) — высоты нет и прокрутка не встаёт:
// отложить до показа, его ловит ResizeObserver ниже
let shownSession, bottomLater = false;
function toBottom(smooth) {
  const log = $('#log');
  bottomLater = !log.clientHeight;
  if (smooth) log.scrollTo({ top: log.scrollHeight, behavior: 'smooth' });
  else log.scrollTop = log.scrollHeight;
  drawToBottom();
}
// кнопка «в самый низ» — когда ниже экрана больше половины экрана ленты
function drawToBottom() {
  const log = $('#log');
  $('#to-bottom').hidden = log.scrollHeight - log.scrollTop - log.clientHeight < Math.max(200, log.clientHeight / 2);
}
// поток ответа — по разговорам: вкладку открыли посреди ответа — видно уже написанное, шаги и время хода
const bufs = {};
const bufOf = id => (bufs[id] ||= { raw: '', steps: [], activity: [], status: '', out: 0, t0: Date.now() });
function renderChat() {
  const log = $('#log'), msgs = S.session?.messages || [];
  const pending = log.querySelector('.confirm');
  // другой разговор (или первый показ) открывается на последнем сообщении, тот же — там, где читали
  const fresh = (S.session?.id || null) !== shownSession;
  shownSession = S.session?.id || null;
  const atBottom = fresh || log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  log.innerHTML = msgs.length ? msgs.map(msgHtml).join('') : '<p class="empty">Спросите или попросите страницу: «добавь на Сегодня блок задач на неделю»</p>';
  live = null;
  const waiting = [...outbox].filter(x => x.dataset.sid === sid);
  if (waiting.length) { log.querySelector('.empty')?.remove(); log.append(...waiting); }
  if (mine()) {
    live = document.createElement('div');
    live.className = 'msg model live';
    const b = bufOf(sid);
    live.innerHTML = `<div class="activity">${activityHtml(b, b.expanded !== false)}</div><div class="body">${b.raw ? md(b.raw) : ''}</div>`
      + `<div class="status"><span class="spark" aria-hidden="true">✻</span><span class="doing">${esc(b.status ? b.status[0].toUpperCase() + b.status.slice(1) : 'Думаю')}</span><span class="meta"></span></div>`;
    live.addEventListener('toggle', e => {
      if (e.target.matches('details.steps') && live?.contains(e.target)) b.expanded = e.target.open;
    }, true);
    live.dataset.out = b.out || '';
    log.append(live);
    spin(live, b.t0);
  }
  if (pending && !mine()) log.append(pending);
  for (const q of S.asks || []) if (q.sid === sid) log.insertAdjacentHTML('beforeend', askCard(q));
  if (atBottom || mine()) toBottom(); else drawToBottom();
  $('#sessions').innerHTML = S.sessions.map(s => `<li${s.id === sid ? ' class="now"' : ''}><button type="button" data-sid="${esc(s.id)}">`
    + `<span>${esc(s.title || 'Новый разговор')}</span><small>${when(s.at)}</small></button></li>`).join('');
  const cur = S.sessions.find(s => s.id === sid);
  $('#session-title').textContent = cur?.title || 'Новый разговор';
  $('#versions').innerHTML = S.versions.map((v, i) => `<li${i ? '' : ' class="now"'}><span title="${esc(v.title)}">${esc(v.title)}</span><small>${when(v.at)}</small>`
    + `<button type="button" data-rev="${esc(v.rev)}" data-title="${esc(v.title)}">Вернуть</button></li>`).join('');
  $('#send').hidden = mine();
  $('#stop').hidden = !mine();
  drawDigest();
  drawPrefs();
  warm();
}

const kTok = n => n >= 1000 ? Math.round(n / 1000) + ' тыс.' : String(n);
const ringSvg = share => `<svg class="i ring" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" class="track"/>`
  + `<circle cx="12" cy="12" r="8" class="fill" stroke-dasharray="${(Math.min(1, share) * 50.27).toFixed(2)} 50.27" transform="rotate(-90 12 12)"/></svg>`;
const LIMIT_NAME = { five_hour: 'за пять часов', seven_day: 'за неделю', seven_day_opus: 'за неделю, Opus', seven_day_sonnet: 'за неделю, Sonnet' };
const LIMIT_STATUS = { allowed: 'в пределах', allowed_warning: 'близко к пределу', rejected: 'исчерпан' };
function warm() {                            // кольцо — сколько окна занято; во всплывающем — контекст, кеш, расход, лимиты
  const s = S.session, ring = $('#limit-ring');
  const ctx = s?.context || 0, win = s?.window || 200000, share = Math.min(1, ctx / win);
  const left = s?.warm_until ? Math.round((s.warm_until * 1000 - Date.now()) / 60000) : null;
  const hot = left > 0 && !mine();
  const cold = !!s?.turns && !hot && !mine();          // был разговор, кеш истёк — следующий ответ медленнее и дороже
  // остыл — вместо кольца часы (Автор, 05.11): сейчас важнее, что ответ будет медленнее; заполненность — во всплывающем
  ring.innerHTML = cold ? `<span class="cold" title="контекст остыл">${ICON.clock}</span>` : ringSvg(share);
  ring.classList.toggle('is-warm', hot);
  ring.classList.toggle('is-cold', cold);
  ring.classList.toggle('is-full', share > .8);
  const state = mine() ? 'модель отвечает' : !s?.turns ? 'новый разговор — первый ответ соберёт контекст'
    : left > 0 ? `контекст тёплый ещё ${left} мин` : 'контекст остыл — первый ответ медленнее и дороже, дальше снова тёплый';
  // все разговоры списка (последние 40, chat.KEEP) — цена по счётчику Claude Code; подписка её не списывает, она для сравнения
  const spent = (S.sessions || []).reduce((a, x) => (x.cost ? { sum: a.sum + x.cost, n: a.n + 1 } : a), { sum: 0, n: 0 });
  // Лимиты — последнее, что Claude Code сообщил (rate_limit_event), а не текущее: у каждого время замера; срок сброса
  // прошёл — старая доля уже неправда, пишется «сброшен», пока новый ответ модели не принесёт свежий замер (Автор, 10.11).
  const now = Date.now() / 1000;
  const lim = Object.entries(S.limits || {}).map(([k, v]) => {
    const resetAt = v.resetsAt ? (v.resetsAt > 1e12 ? v.resetsAt / 1000 : v.resetsAt) : 0;
    const seen = v.seen ? ' · замер ' + ago(v.seen, now) : '';
    if (resetAt && resetAt < now)
      return `<li><span>${esc(LIMIT_NAME[k] || k)}</span><b class="is-stale">сброшен ${esc(when(resetAt))} · свежего замера нет</b></li>`;
    const pct = typeof v.utilization === 'number' ? Math.round(v.utilization * (v.utilization <= 1 ? 100 : 1)) + '% · ' : '';
    const reset = resetAt ? ' · сброс ' + when(resetAt) : '';
    return `<li><span>${esc(LIMIT_NAME[k] || k)}</span><b>${pct}${esc(LIMIT_STATUS[v.status] || v.status || '')}${esc(reset)}${esc(seen)}</b></li>`;
  }).join('');
  $('#limits').innerHTML = `<h4>Разговор</h4><ul class="kv"><li><span>контекст</span><b>${kTok(ctx)} из ${kTok(win)} · ${Math.round(share * 100)}%</b></li>`
    + `<li><span>кеш</span><b>${esc(state)}</b></li>` + (s?.cost ? `<li><span>расход по счётчику</span><b>$${s.cost.toFixed(2)}</b></li>` : '') + '</ul>'
    + `<h4>Подписка</h4>` + (spent.n ? `<ul class="kv"><li><span>расход по счётчику, все разговоры (${spent.n})</span><b>$${spent.sum.toFixed(2)}</b></li></ul>` : '')
    + (lim ? `<ul class="kv">${lim}</ul><p class="hint">Лимиты — по последнему ответу модели, сами не обновляются.</p>`
      : '<p class="hint">Claude Code ещё не сообщал о лимитах — появятся после ответа модели.</p>')
    + `<p class="hint">Claude Code из ${esc(S.cwd)} · ${S.prefs?.confirm ? 'с подтверждением' : 'режим ' + esc(S.mode)}</p>`;
}
setInterval(() => S && warm(), 20000);

function pageNow() {                         // что открыто у человека — модели в сообщение
  const key = active && active !== 'chat' && !isChat(active) ? active : open.filter(k => !isChat(k)).pop();
  if (!key) return {};
  return { title: titleOf(key), path: key === 'vault' ? 'Хранилище' : key.startsWith('note:') ? key.slice(5) : (pageOf(key) || {}).note || '' };
}

// Черновик живёт в браузере, пока сервер не подтвердил приём: перезагрузка, сбой или потерянный запрос текст не уносят.
const input0 = $('#input');
input0.value = store.get('draft', '') || '';
input0.addEventListener('input', e => {
  e.target.style.height = 'auto'; e.target.style.height = e.target.scrollHeight + 'px';
  store.set('draft', e.target.value);
});
input0.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !matchMedia('(pointer: coarse)').matches) { e.preventDefault(); $('#composer').requestSubmit(); }
});

// Сообщение — сразу в ленте с пометкой «отправляется…». У него метка (mid) и время отправки по часам сервера (skew —
// поправка из /api/state): опоздавшее и повтор принятого сервер отвергает, а не запускает второй ход (9.11).
// Подтверждения нет за SEND_WAIT — «не дошло», текст обратно в поле, кнопка «отправить ещё раз» с той же меткой.
const SEND_WAIT = 15000;
let skew = 0;
const outbox = new Set();                              // неподтверждённые сообщения: перерисовка ленты их не стирает
const newMid = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2));
function outgoing(text) {
  const el = document.createElement('div');
  el.className = 'msg user is-sending';
  el.innerHTML = `<span class="txt"></span><small class="sendstate">отправляется…</small>`;
  el.querySelector('.txt').textContent = text;
  el.dataset.sid = sid;
  outbox.add(el);
  const log = $('#log');
  log.querySelector('.empty')?.remove();
  log.append(el);
  log.scrollTop = log.scrollHeight;
  return el;
}
function drop(el) { outbox.delete(el); el.remove(); }
function giveBack(text) {                              // текст — в поле, если человек там ещё ничего не начал
  const input = $('#input');
  if (!input.value.trim()) { input.value = text; store.set('draft', text); input.dispatchEvent(new Event('input')); }
}
async function sendMsg(m) {
  const { el, text, files } = m;
  el.classList.add('is-sending');
  el.classList.remove('is-failed');
  el.querySelector('.sendstate').textContent = 'отправляется…';
  try {
    const r = await api('/api/chat', { sid, text, mid: m.mid, at: Date.now() + skew, page: pageNow(), files: files.map(f => f.path) }, SEND_WAIT);
    drop(el);
    if (r.confirm === 'digest') { store.set('draft', $('#input').value); return confirmDigest(r.sections, text); }
    if (r.attach) { store.set('draft', $('#input').value); toast('дайджест уже идёт — открываю его'); return attachDigest(r.attach); }
    if (files.length) { attachedFiles = []; drawAttached(); }   // быстрое действие без вложений их не трогает
    store.set('draft', $('#input').value);
    S.session.messages.push({ role: 'user', images: files.filter(f => f.image).map(f => f.path), text: text + (files.length ? '\n\nВложения: ' + files.map(f => f.name).join(', ') : '') });
    S.busy = [...new Set([...(S.busy || []), sid])];
    renderChat();
  } catch (err) {
    if (err.repeat) { drop(el); store.set('draft', $('#input').value); return refresh(); }   // первое уже дошло — ход идёт
    if (!(err instanceof Offline) && !err.late) { drop(el); say(err.message); return giveBack(text); }
    el.classList.remove('is-sending');
    el.classList.add('is-failed');
    const st = el.querySelector('.sendstate');
    st.textContent = err.late ? err.message : 'не дошло — ' + err.why;
    if (!err.late) {                                   // опоздавшее повторять нечем: сервер его уже видел и отверг
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'retry';
      b.textContent = 'отправить ещё раз';
      b.addEventListener('click', () => { if (!mine()) sendMsg(m); else toast('модель ещё отвечает'); });
      st.append(' · ', b);
    }
    giveBack(text);
  }
}
$('#composer').addEventListener('submit', async e => {
  e.preventDefault();
  const input = $('#input'), files = attachedFiles.slice();
  const text = input.value.trim() || (files.length ? 'Посмотри вложения' : '');
  if (!text || mine() || uploading) return;
  input.value = '';                                    // черновик в хранилище браузера остаётся до подтверждения
  input.style.height = 'auto';
  [...outbox].filter(x => x.classList.contains('is-failed')).forEach(drop);     // новое сообщение заменяет недошедшее
  await sendMsg({ el: outgoing(text), text, files, mid: newMid() });
});

// вложения: файл уходит в папку вложений оболочки (вне хранилища), модели — его путь. Пока грузится — пилюля с кольцом
// и процентом (как кольцо контекста); fetch не сообщает, сколько отправлено, поэтому — XMLHttpRequest.
let attachedFiles = [], loading = [], uploading = 0;
const kb = n => n >= 1048576 ? (n / 1048576).toFixed(1) + ' МБ' : Math.max(1, Math.round(n / 1024)) + ' КБ';
function drawAttached() {
  $('#attached').innerHTML = attachedFiles.map((f, i) => `<span class="chip" title="${esc(f.path)}">${f.image ? picture(f.path, f.name) : ICON.clip}<span>${esc(f.name)}</span><small>${kb(f.size)}</small>`
    + `<button type="button" data-drop="${i}" aria-label="Убрать ${esc(f.name)}">${ICON.x}</button></span>`).join('')
    + loading.map(f => `<span class="chip is-loading" title="загружаю">${ringSvg(f.share)}<span>${esc(f.name)}</span><small>${Math.floor(f.share * 100)}%</small></span>`).join('');
}
function sendFile(file, progress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open('POST', '/api/upload?name=' + encodeURIComponent(file.name));
    x.setRequestHeader('X-Workspace', '1');
    x.upload.onprogress = e => { if (e.lengthComputable) progress(e.loaded / e.total); };
    x.onload = () => {
      let d = {};
      try { d = JSON.parse(x.responseText); } catch { /* не JSON — ниже ошибка по статусу */ }
      if (x.status === 401 && d.login) { location.replace('/login'); return reject(new Error('нужен вход')); }
      if ([502, 503, 504].includes(x.status)) return reject(new Error('нет связи: сервер на связи, Мак не отвечает'));
      if (x.status < 200 || x.status >= 300) return reject(new Error(d.error || x.statusText || 'ошибка ' + x.status));
      resolve(d);
    };
    x.onerror = () => reject(new Error('нет связи — файл не загружен'));
    x.send(file);
  });
}
async function upload(list) {
  for (const file of list) {
    const f = { name: file.name, share: 0 };
    loading.push(f);
    uploading++;
    drawAttached();
    try {
      const d = await sendFile(file, share => { if (Math.floor(share * 100) !== Math.floor(f.share * 100)) { f.share = share; drawAttached(); } });
      attachedFiles.push({ name: file.name, size: file.size, path: d.path, image: d.image });
    } catch (err) { toast(file.name + ': ' + err.message); }
    loading = loading.filter(x => x !== f);
    uploading--;
    drawAttached();
  }
}
$('#attach').addEventListener('click', () => $('#file').click());
$('#file').addEventListener('change', e => { upload([...e.target.files]); e.target.value = ''; });
$('#attached').addEventListener('click', e => {
  const b = e.target.closest('[data-drop]');
  if (b) { attachedFiles.splice(+b.dataset.drop, 1); drawAttached(); }
});
$('#input').addEventListener('paste', e => { const fs = [...(e.clipboardData?.files || [])]; if (fs.length) { e.preventDefault(); upload(fs); } });
chatEl.addEventListener('dragover', e => { if (e.dataTransfer?.types?.includes('Files')) { e.preventDefault(); chatEl.classList.add('is-drop'); } });
chatEl.addEventListener('dragleave', e => { if (!chatEl.contains(e.relatedTarget)) chatEl.classList.remove('is-drop'); });
chatEl.addEventListener('drop', e => { if (e.dataTransfer?.files?.length) { e.preventDefault(); chatEl.classList.remove('is-drop'); upload([...e.dataTransfer.files]); } });

// провайдер, модель и режим действий — для новых разговоров, до следующей смены
// выбор — кнопкой с меню, а не системным списком: ширина по тексту, на телефоне не увеличивает страницу
const PERM = [[false, 'Авто', 'модель действует сама'], [true, 'С подтверждением', 'перед записью и командами спросит вас']];
const modelName = v => (S.models.find(m => m[0] === v) || [, 'по умолчанию'])[1];
function drawPrefs() {
  const providerName = (S.providers || []).find(p => p[0] === S.prefs.provider)?.[1] || 'Codex';
  $('#input').placeholder = 'Сообщение для ' + providerName;
  $('#model-box').hidden = S.prefs.provider !== 'claude';
  $('#model-label').innerHTML = `<span>${esc(modelName(S.prefs.model))}</span>${ICON.down}`;
  $('#model').innerHTML = S.models.map(([v, t]) => `<button type="button" data-model="${esc(v)}" class="${v === S.prefs.model ? 'is-on' : ''}">${esc(t)}</button>`).join('');
  $('#perm-label').innerHTML = `<span>${S.prefs.confirm ? 'С подтверждением' : 'Авто'}</span>${ICON.down}`;
  $('#perm-label').classList.toggle('is-confirm', S.prefs.confirm);
  $('#perm').innerHTML = PERM.map(([v, t, d]) => `<button type="button" data-confirm="${v ? 1 : 0}" class="${v === S.prefs.confirm ? 'is-on' : ''}">${t}<small>${d}</small></button>`).join('');
}
async function setPrefs(p) {
  try { S.prefs = (await api('/api/prefs', p)).prefs; drawPrefs(); toast(p.provider ? 'провайдер: ' + ((S.providers || []).find(x => x[0] === S.prefs.provider)?.[1] || S.prefs.provider) + ' — для новых разговоров' : p.confirm === undefined ? 'модель: ' + modelName(S.prefs.model) + ' — со следующего сообщения'
    : p.confirm ? 'действия модели — с вашего подтверждения: вопрос появится в чате' : 'действия модели — авто'); }
  catch (err) { toast(err.message); drawPrefs(); }
}
$('#model').addEventListener('click', e => { const b = e.target.closest('[data-model]'); if (b) { $('#model-box').open = false; setPrefs({ model: b.dataset.model }); } });
$('#perm').addEventListener('click', e => { const b = e.target.closest('[data-confirm]'); if (b) { $('#perm-box').open = false; setPrefs({ confirm: b.dataset.confirm === '1' }); } });

// вопрос модели «можно?» — в режиме с подтверждением; ответ уходит мосту, модель ждёт
function askCard(q) {
  return `<div class="ask" data-ask="${esc(q.id)}"><h3>Модель просит разрешения</h3><pre>${esc(q.what)}</pre>`
    + '<div class="row"><button type="button" class="go" data-allow="1">Разрешить</button><button type="button" data-allow="0">Отклонить</button></div></div>';
}
$('#log').addEventListener('click', async e => {
  const b = e.target.closest('[data-allow]');
  if (!b) return;
  const card = b.closest('[data-ask]');
  card.querySelectorAll('button').forEach(x => { x.disabled = true; });
  try { await api('/api/permission/answer', { id: card.dataset.ask, allow: b.dataset.allow === '1' }); }
  catch (err) { toast(err.message); card.remove(); }
});
// «Стоп» всегда сверяется с оболочкой: если ход уже кончился, а «done» потерялся, кнопка снимает «думает».
$('#stop').addEventListener('click', async () => {
  try { await api('/api/stop', { sid }); } catch (err) { say(err.message); }
  await refresh();
});
$('#new').addEventListener('click', async () => { if (tabsView()) return newChat(); try { sid = (await api('/api/new', {})).session.id; store.set('sid', sid); await refresh(); } catch (err) { say(err.message); } });
$('#sessions').addEventListener('click', async e => {
  const b = e.target.closest('button[data-sid]');
  if (!b) return;
  $('#sessions-box').open = false;
  if (tabsView()) return openPane('chat:' + b.dataset.sid);
  sid = b.dataset.sid;
  store.set('sid', sid);
  await refresh();
});
$('#top-digest').addEventListener('click', () => S?.digest && attachDigest(S.digest.sid));
$('#digest').addEventListener('click', async () => {
  if (S.digest) return attachDigest(S.digest.sid);
  try { confirmDigest((await api('/api/digest', undefined, 70000)).sections); } catch (err) { say(err.message); }
});
$('#versions').addEventListener('click', async e => {
  const b = e.target.closest('button[data-rev]');
  if (!b || !confirm(`Вернуть страницы к версии «${b.dataset.title}»? Текущие сохранятся в истории.`)) return;
  try { await api('/api/rollback', { rev: b.dataset.rev }); await refresh(); reloadPanes(); toast('страницы возвращены'); } catch (err) { toast(err.message); }
});

const sch = $('#schedule');
async function loadSchedule() {
  const st = S.schedule;
  let sections = [];
  try { sections = (await api('/api/digest', undefined, 70000)).sections; } catch (err) { say(err.message); }
  const on = new Set(st.sections || sections.map(s => s.name));
  sch.every.innerHTML = st.choices.map(n => `<option value="${n}"${n === st.every ? ' selected' : ''}>${n ? 'каждые ' + n + ' ч' : 'выключен'}</option>`).join('');
  sch.from.value = st.from;
  sch.to.value = st.to;
  $('#schedule-sections').innerHTML = sections.map(s => `<label><input type="checkbox" name="s" value="${esc(s.name)}"${on.has(s.name) ? ' checked' : ''}>${esc(s.title)}</label>`).join('');
  $('#schedule-last').textContent = st.last ? 'Последний прогон: ' + when(st.last) : '';
}
sch.addEventListener('submit', async e => {
  e.preventDefault();
  const f = new FormData(sch);
  try {
    const r = await api('/api/settings', { every: +f.get('every'), from: +f.get('from'), to: +f.get('to'), sections: f.getAll('s') });
    S.schedule = { ...S.schedule, ...r.schedule };
    toast(r.schedule.every ? `Дайджест по расписанию: каждые ${r.schedule.every} ч, с ${r.schedule.from} до ${r.schedule.to}` : 'Дайджест по расписанию выключен');
  } catch (err) { toast(err.message); }
});
$('#schedule-now').addEventListener('click', async () => {
  try { await api('/api/schedule/run', {}); toast('Дайджест по расписанию запущен отдельным разговором — он появится в списке разговоров'); }
  catch (err) { toast(err.message); }
});

$('#start-form').addEventListener('change', async e => {
  try {
    S.start = (await api('/api/settings', { start: e.target.value })).start;
    toast('При входе: ' + e.target.closest('label').textContent.trim());
  } catch (err) { toast(err.message); }
});

// Тема — настройка оболочки (одна на все устройства): здесь, на <html> через theme.js, и во всех открытых страницах —
// сообщением workspace-theme; новая рамка получает её при загрузке. Копию для следующего открытия пишет theme.js.
function applyTheme() {
  window.lifeosTheme?.(S?.theme || 'auto');
  stage.querySelectorAll('iframe').forEach(tellTheme);
}
function tellTheme(f) {
  f.contentWindow?.postMessage({ type: 'workspace-theme', theme: S?.theme || 'auto' }, pagesOrigin());
}
$('#theme-form').addEventListener('change', async e => {
  const was = S.theme;
  S.theme = e.target.value;                             // сразу, не дожидаясь ответа; отказ — вернуть прежнюю
  applyTheme();
  try {
    S.theme = (await api('/api/settings', { theme: e.target.value })).theme;
    toast('Тема: ' + e.target.closest('label').textContent.trim());
  } catch (err) {
    S.theme = was;
    for (const r of $('#theme-form').elements) r.checked = r.value === (S.theme || 'auto');
    toast(err.message);
  }
  applyTheme();
  keepState();
});

// при входе — то, что выбрано в настройках: «Сегодня», чат или новая заметка
function applyStart() {
  if (S.start === 'chat') return focusChat();
  if (S.start === 'note') return openPane('new');
  const h = homeKey();
  if (h) openPane(h);
}

// --- настройки: интеграции — список workspace_app/settings.py; секреты сервер не отдаёт ---
const DOTS = '••••••••••••';
const STATE_WORD = { on: 'подключено', part: 'не всё задано', off: 'не подключено' };
const mdLite = t => esc(t).replace(/`([^`]+)`/g, '<code>$1</code>');
async function loadSettings() {
  document.querySelectorAll('.integ-list:empty').forEach(el => { el.innerHTML = '<div class="ws-loader" role="status">Загрузка…</div>'; });
  showSetTab(store.get('setTab', 'set-start'));
  for (const r of $('#start-form').elements) r.checked = r.value === (S.start || 'today');
  for (const r of $('#theme-form').elements) r.checked = r.value === (S.theme || 'auto');
  loadSchedule().catch(() => {});
  loadAuth().catch(err => { $('#logins').innerHTML = `<p class="err">${esc(err.message)}</p>`; });
  loadAutomations().catch(err => { $('#automation-summary').textContent = err.message; });
  drawModelMenu();
  try { drawIntegrations(await api('/api/integrations')); } catch (err) { document.querySelectorAll('.integ-list').forEach(el => { el.innerHTML = `<p class="err">${esc(err.message)}</p>`; }); }
}
async function loadAutomations() {
  const r = await api('/api/automations');
  $('#automation-summary').textContent = r.total
    ? `Собрано ходов: ${r.total}. Кандидаты появляются после ${r.min_count} одинаковых ходов.`
    : 'Пока нет завершённых ходов. После трёх одинаковых появится кандидат.';
  $('#automation-candidates').innerHTML = r.candidates.length ? r.candidates.map(x => `<li><b>${x.count} раз</b> · успешно ${x.ok}, с ошибкой ${x.errors}`
    + `<small>${esc(x.provider || 'модель')} · ${esc((x.actions || []).join(' → ') || 'без действий')}${x.wrote ? ' · были записи' : ''} · последний ${when(x.last)}</small></li>`).join('')
    : '<li class="hint">Повторов пока нет.</li>';
  // цепочки внутри разных ходов: ход целиком повторяется редко, а маршрут «прочитать → команда → записать» — часто
  const pats = r.patterns || [];
  $('#automation-patterns').innerHTML = pats.length ? pats.map(x => `<li><b>в ${x.turns} ходах</b> · успешно ${x.ok}`
    + `<small>${esc(x.actions.join(' → '))} · ${esc(Object.entries(x.providers || {}).map(([k, n]) => `${k || 'модель'} ${n}`).join(', '))} · последний ${when(x.last)}</small></li>`).join('')
    : '<li class="hint">Повторяющихся цепочек пока нет.</li>';
  const num = n => n == null ? '—' : Number(n).toLocaleString('ru-RU');
  const provs = Object.entries(r.providers || {});
  $('#automation-providers').innerHTML = provs.length ? provs.map(([k, p]) => `<li><b>${esc(k || 'модель')}</b> · ходов ${p.turns}, успешно ${p.ok}`
    + `<small>действий на ход ${p.actions_per_turn} · на ход: вход ${num(p.in_per_turn)} (из кэша ${num(p.cached_per_turn)}), выход ${num(p.out_per_turn)}`
    + `${p.with_tokens < p.turns ? ` · расход известен у ${p.with_tokens} из ${p.turns}` : ''}</small></li>`).join('')
    : '<li class="hint">Ходов пока нет.</li>';
}
// меню моделей чата: видна ли модель, порядок (↑ ↓) и какая за «по умолчанию»; сохраняется сразу, чат перерисовывается
function drawModelMenu() {
  const provider = S.prefs.provider || 'codex';
  const providerForm = $('#provider-menu');
  providerForm.innerHTML = (S.providers || []).map(([key, name]) => `<label class="def"><input type="radio" name="provider" value="${esc(key)}" ${key === provider ? 'checked' : ''}>${esc(name)}</label>`).join('');
  $('#provider-settings').innerHTML = provider === 'codex'
    ? '<p class="hint">Codex запускается на этом Маке через локальный вход ChatGPT. Сейчас у него выбран режим «Авто»; выбор модели и подтверждения действий появятся при переходе на app-server.</p>'
    : '<p class="hint">Claude Code запускается на этом Маке. Его модели и режим действий настраиваются ниже.</p>';
  $('#model-menu').hidden = provider !== 'claude';
  $('#model-menu-heading').hidden = provider !== 'claude';
  $('#model-menu').previousElementSibling.hidden = provider !== 'claude';
  const m = S.model_menu;
  const form = $('#model-menu');
  if (!m) { form.innerHTML = '<p class="hint">меню моделей придёт с сервером</p>'; return; }
  const names = Object.fromEntries(m.all), rows = [...m.menu, ...m.all.map(x => x[0]).filter(k => !m.menu.includes(k))];
  form.innerHTML = '<ol>' + rows.map((k, i) => {
    const on = m.menu.includes(k);
    return `<li data-model="${esc(k)}" class="${on ? '' : 'is-off'}"><label><input type="checkbox" name="on" ${on ? 'checked' : ''}>${esc(names[k])}</label>`
      + `<label class="def"><input type="radio" name="default" value="${esc(k)}" ${m.default === k ? 'checked' : ''} ${on ? '' : 'disabled'}>по умолчанию</label>`
      + `<span class="mv"><button type="button" data-up aria-label="выше" ${i && on ? '' : 'disabled'}>↑</button>`
      + `<button type="button" data-down aria-label="ниже" ${on && i < m.menu.length - 1 ? '' : 'disabled'}>↓</button></span></li>`;
  }).join('') + '</ol>'
    + `<label class="def none"><input type="radio" name="default" value="" ${m.default ? '' : 'checked'}>по умолчанию — как решит Claude Code</label>`;
}
$('#provider-menu').addEventListener('change', e => { if (e.target.name === 'provider') setPrefs({ provider: e.target.value }); });
async function saveModelMenu(menu, def) {
  try {
    const r = await api('/api/settings', { models: { menu, default: menu.includes(def) ? def : '' } });
    S.model_menu = { menu: r.menu, default: r.default, all: r.all };
    S.models = r.models;
    if (S.prefs.model && !r.menu.includes(S.prefs.model)) S.prefs.model = '';
    drawModelMenu(); drawPrefs();
    toast('меню моделей сохранено');
  } catch (err) { toast(err.message); drawModelMenu(); }
}
$('#model-menu').addEventListener('change', e => {
  const form = $('#model-menu'), m = S.model_menu;
  const menu = [...form.querySelectorAll('li')].filter(li => li.querySelector('[name=on]').checked).map(li => li.dataset.model);
  const def = form.querySelector('[name=default]:checked')?.value || '';
  if (e.target.name === 'default') saveModelMenu(menu, def);
  else if (e.target.name === 'on') saveModelMenu(menu, m.default);
});
$('#model-menu').addEventListener('click', e => {
  const b = e.target.closest('[data-up], [data-down]');
  if (!b) return;
  const menu = [...S.model_menu.menu], k = b.closest('li').dataset.model, i = menu.indexOf(k), j = b.matches('[data-up]') ? i - 1 : i + 1;
  if (i < 0 || j < 0 || j >= menu.length) return;
  [menu[i], menu[j]] = [menu[j], menu[i]];
  saveModelMenu(menu, S.model_menu.default);
});
function drawIntegrations(d) {
  for (const box of document.querySelectorAll('.integ-list'))     // подключения — по своим вкладкам: интеграции, сайт, модели
    box.innerHTML = d.items.filter(it => (it.tab || 'integrations') === box.dataset.tab).map(integForm).join('');
  $('#integrations-where').innerHTML = `Адреса и названия пишутся в <code>${esc(d.config)}</code>, ключи — файлами в <code>${esc(d.conf)}</code> (права 600). `
    + 'Заданный ключ показан точками: сам он со страницы не читается. Пустое поле — оставить как есть.';
}
function integForm(it) {
  {
    const fields = it.fields.map(f => f.kind === 'info'
      ? `<div class="f info"><span>${esc(f.label)}</span><b class="${f.set ? 'ok' : 'no'}">${esc(f.text)}</b></div>`
      : f.many ? `<label class="f many"><span>${esc(f.label)}</span><textarea name="${esc(f.key)}" rows="${Math.max(2, f.value.split('\n').length + 1)}" placeholder="${esc(f.hint || '')}" spellcheck="false">${esc(f.value)}</textarea></label>`
      : `<label class="f"><span>${esc(f.label)}</span><input name="${esc(f.key)}" ${f.kind === 'secret'
        ? `type="password" autocomplete="new-password" placeholder="${f.set ? DOTS : 'не задан'}" class="${f.set ? 'is-set' : ''}"`
        : `type="text" value="${esc(f.value)}" placeholder="${esc(f.hint || '')}"`}></label>`).join('');
    const editable = it.fields.some(f => f.kind !== 'info');
    return `<form class="integ" data-item="${esc(it.id)}"><header><h3>${esc(it.title)}</h3><span class="st st-${it.state}">${STATE_WORD[it.state]}</span></header>`
      + `<p class="hint">${mdLite(it.what)}</p><details class="how"><summary>Как подключить</summary><p>${mdLite(it.how)}</p>`
      + (it.link ? `<p><a href="${esc(it.link)}" target="_blank" rel="noopener">${esc(it.link)}</a></p>` : '') + '</details>'
      + `<div class="fields">${fields}</div>`
      + (it.issue ? `<details class="how"><summary>Выпустить ключ под своим входом</summary><div class="fields issue">`
        + '<label class="f"><span>логин</span><input name="login" autocomplete="off"></label>'
        + '<label class="f"><span>пароль</span><input name="password" type="password" autocomplete="off"></label></div>'
        + '<div class="row"><button type="button" data-issue>Выпустить ключ</button></div></details>' : '')
      + `<div class="row">${editable ? '<button type="submit">Сохранить</button>' : ''}${it.check ? '<button type="button" data-check>Проверить</button>' : ''}</div>`
      + '<pre class="out" hidden></pre></form>';
  }
}
$('#settings').addEventListener('submit', async e => {
  if (!e.target.matches('form.integ')) return;
  e.preventDefault();
  const f = e.target, values = {};
  f.querySelectorAll('.fields:not(.issue) > label.f input, .fields:not(.issue) > label.f textarea').forEach(i => { values[i.name] = i.value; });
  try { drawIntegrations(await api('/api/integrations', { item: f.dataset.item, values })); toast('сохранено'); } catch (err) { toast(err.message); }
});
$('#settings').addEventListener('click', async e => {
  const f = e.target.closest('form.integ');
  if (!f) return;
  const out = $('.out', f);
  if (e.target.closest('[data-check]')) {
    out.hidden = false;
    out.textContent = 'проверяю…';
    try { const r = await api('/api/integrations/check', { item: f.dataset.item }); out.textContent = (r.ok ? '✓ ' : '✗ ') + r.text; out.className = 'out ' + (r.ok ? 'ok' : 'no'); }
    catch (err) { out.textContent = err.message; }
  }
  if (e.target.closest('[data-issue]')) {
    try {
      const r = await api('/api/integrations/issue', { item: f.dataset.item, login: f.login.value, password: f.password.value, company: f.yougile_company?.value || '' });
      drawIntegrations(r);
      toast('ключ выпущен' + (r.issued ? ': ' + r.issued : ''));
    } catch (err) { toast(err.message); }
  }
});
// разделы настроек — вкладками: на экране один, выбранный помнится; полоска вкладок листается вбок на телефоне
function showSetTab(id) {
  const tabs = [...$('#settings .set-nav').querySelectorAll('[data-tab]')];
  if (!tabs.some(t => t.dataset.tab === id)) id = tabs[0].dataset.tab;
  for (const t of tabs) {
    const on = t.dataset.tab === id;
    t.classList.toggle('is-active', on);
    t.setAttribute('aria-selected', on);
    $('#' + t.dataset.tab).hidden = !on;
    if (on) t.scrollIntoView({ inline: 'nearest', block: 'nearest' });
  }
  store.set('setTab', id);
  $('#settings').scrollTop = 0;
}
$('#settings .set-nav').addEventListener('click', e => {
  const t = e.target.closest('[data-tab]');
  if (t) showSetTab(t.dataset.tab);
});

// Офлайн-копии принадлежат устройству: сервер, заметки и очередь отправки не трогаются. Рамки страниц живут на
// другом origin, поэтому просят удалить и свою копию отдельно. После очистки грузим пульт заново из сети.
async function clearDeviceCache() {
  if (!confirm('Очистить офлайн-копии пульта на этом устройстве? Несохранённые заметки и отправка не затрагиваются.')) return;
  for (const f of stage.querySelectorAll('iframe')) f.contentWindow?.postMessage({ type: 'workspace-clear-cache' }, pagesOrigin());
  try {
    Object.keys(localStorage).filter(k => k === 'workspace.state').forEach(k => localStorage.removeItem(k));
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k.startsWith('lifeos-shell-')).map(k => caches.delete(k)));
    navigator.serviceWorker?.controller?.postMessage({ type: 'workspace-clear-cache' });
  } catch { /* без Cache Storage всё равно перезагрузим из сети */ }
  location.reload();
}
$('#clear-cache').addEventListener('click', clearDeviceCache);

// входы извне: список устройств, выйти здесь, выйти везде
async function loadAuth() { drawAuth(await api('/api/auth')); drawPush($('#push-box')); }
function drawAuth(a) {
  const ua = s => /iPhone|iPad/.test(s) ? 'iPhone / iPad' : /Android/.test(s) ? 'Android' : /Mac OS/.test(s) ? 'Mac' : /Windows/.test(s) ? 'Windows' : 'браузер';
  $('#logins-where').textContent = a.domain ? `Извне оболочка открывается на ${a.domain} — по паролю и коду из приложения. `
    + (a.enabled ? '' : 'Вход ещё не настроен: на Маке — lifeos workspace password.') : 'Адрес извне не задан (workspace_domain в lifeos.yaml).';
  $('#logins').innerHTML = (a.sessions.length ? '<ol class="logins">' + a.sessions.map(s => `<li><span>${s.user ? esc(s.user) + ' · ' : ''}${esc(ua(s.ua))}${s.current ? ' · <b>это устройство</b>' : ''}</span>`
    + `<small>вход ${when(s.created)} · был ${when(s.seen)}${s.device ? ' · устройство ' + esc(s.device) : ''}${s.ip ? ' · адрес ' + esc(s.ip) + (s.device ? ' (со слов сервера)' : '') : ''}</small>`
    + `<button type="button" data-revoke="${esc(s.id)}">Выйти</button></li>`).join('') + '</ol>' : '<p class="hint">Входов извне нет.</p>')
    + '<div class="row">' + (a.sessions.length ? '<button type="button" data-revoke-all>Выйти на всех устройствах</button>' : '')
    + (a.remote ? '<button type="button" data-logout>Выйти здесь</button>' : '') + '</div>';
}
$('#logins').addEventListener('click', async e => {
  try {
    if (e.target.closest('[data-logout]')) { await api('/api/logout', {}); location.replace('/login'); return; }
    const one = e.target.closest('[data-revoke]'), all = e.target.closest('[data-revoke-all]');
    if (!one && !all) return;
    if (all && !confirm('Выйти на всех устройствах? Войти снова — паролем и кодом.')) return;
    drawAuth(await api('/api/auth/revoke', all ? { all: true } : { id: one.dataset.revoke }));
    if (S.remote) await api('/api/auth');               // если вышли здесь — api() уведёт на вход
  } catch (err) { toast(err.message); }
});

// --- вход извне: вкладка login:<id> — кто, откуда, «Это я» / «Это не я» и итог проверки (workspace_auth.mark) ---
function loginPane() {
  let el = document.getElementById('login-pane');
  if (!el) {
    el = document.createElement('div');
    el.id = 'login-pane';
    el.className = 'settings';
    el.hidden = true;
    $('#settings').after(el);
    el.addEventListener('click', onLoginClick);
  }
  return el;
}
const MARK_WORD = { new: 'не отмечен', mine: 'подтверждён: «это я»', 'not-mine': '«это не я» — вход закрыт' };
async function loadLogin() {
  const el = loginPane(), key = el.dataset.key;
  if (!key) return;
  if (!el.childElementCount) el.innerHTML = '<div class="ws-loader" role="status">Загрузка…</div>';
  try {
    const r = await api('/api/login/one?id=' + encodeURIComponent(key.slice(6)));
    if (el.dataset.key === key) drawLogin(r);
  } catch (err) { if (el.dataset.key === key) el.innerHTML = `<section><h2>Вход</h2><p class="err">${esc(err.message)}</p></section>`; }
}
function drawLogin(r) {
  const el = loginPane(), by = r.by || {}, c = r.check;
  const row = (k, v) => v ? `<li><span>${esc(k)}</span><b>${v}</b></li>` : '';
  el.innerHTML = `<section><h2>Вход в пульт · ${esc(r.user || '')}</h2>`
    + `<p class="hint login-mark is-${esc(r.mark)}">${esc(MARK_WORD[r.mark] || r.mark)}${by.at ? ' · ' + when(by.at) + (by.user ? ', отметил ' + esc(by.user) : '') + (by.device ? ' (' + esc(by.device) + ')' : '') : ''}</p>`
    + '<ul class="kv">' + row('логин', esc(r.user)) + row('когда', when(r.at)) + row('устройство', esc(r.device || 'без сертификата'))
    + row('браузер', esc(r.browser)) + row('адрес', r.ip ? esc(r.ip) + ' <small>(со слов сервера)</small>' : '')
    + row('сессия', r.alive ? 'открыта' + (r.seen ? ', была ' + when(r.seen) : '') + (r.here ? ' · <b>это устройство</b>' : '') : 'закрыта')
    + '</ul>' + `<p class="hint login-ua">${esc(r.ua || '')}</p>`
    + (r.here ? '<p class="hint">Это вход с этого устройства — отмечают его с другого своего устройства или с Мака.</p>'
      : '<div class="row">' + (r.mark === 'new' ? '<button type="button" class="go" data-login-mark="mine">Это я</button>' : '')
      + (r.mark !== 'not-mine' ? '<button type="button" data-login-mark="not-mine">Это не я</button>' : '') + '</div>'
      + (r.mark !== 'not-mine' ? `<p class="hint">«Это не я» закроет этот вход, проверит журнал входов${r.bot ? ' и пришлёт итог в бот' : ''}.</p>` : ''))
    + '</section>'
    + (c ? '<section><h2>Проверка</h2><ul class="kv">'
      + row('когда', when(c.at)) + row('вход', r.closed ? 'закрыт' : 'уже был закрыт')
      + row(`неудачных попыток за ${c.days} дн.`, String(c.fails) + (c.last_fail ? ', последняя ' + when(c.last_fail) : ''))
      + (c.fail_from || []).map(([ip, n]) => row('попытки с', esc(ip) + ' ×' + n)).join('')
      + row(`входов «${esc(r.user)}» за ${c.days} дн.`, String(c.logins))
      + row('других открытых входов', String((c.others || []).length)) + row('неподтверждённых входов', String((c.unconfirmed || []).length))
      + row('вход закрыт после подбора', c.locked ? 'да, сейчас' : 'нет')
      + '</ul>' + ((c.others || []).length ? '<ol class="logins">' + c.others.map(s => `<li><span>${esc(s.device || s.ip || '?')}</span><small>вход ${when(s.created)} · был ${when(s.seen)}</small></li>`).join('') + '</ol>' : '')
      + '<h3>Что сделать</h3><ol class="advice">' + (c.advice || []).map(a => `<li>${mdLite(a)}</li>`).join('') + '</ol></section>' : '')
    + '<section><h2>Уведомления</h2><div class="push-box"></div></section>';
  drawPush(el.querySelector('.push-box'));
}
async function onLoginClick(e) {
  const b = e.target.closest('[data-login-mark]');
  if (!b) return;
  const el = loginPane(), id = el.dataset.key.slice(6), mine = b.dataset.loginMark === 'mine';
  if (!mine && !confirm('Закрыть этот вход и проверить журнал входов?')) return;
  b.disabled = true;
  try { drawLogin(await api('/api/login/mark', { id, mine }, 60000)); dataChanged(true); }
  catch (err) { toast(err.message); b.disabled = false; }
}

// --- пуш: подписка этого устройства на новые входы (webpush.py; пуш пустой — текст берёт сервис-воркер) ---
const b64key = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - s.length % 4) % 4)), c => c.charCodeAt(0));
const pushable = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
async function pushSub() { return pushable() ? (await navigator.serviceWorker.ready).pushManager.getSubscription() : null; }
async function pushOn() {
  if (!S?.push_key) throw new Error('Мак не ответил — ключ уведомлений неизвестен');
  if (await Notification.requestPermission() !== 'granted') throw new Error('уведомления запрещены в настройках браузера');
  const reg = await navigator.serviceWorker.ready;
  const key = b64key(S.push_key);
  let sub = await reg.pushManager.getSubscription();
  if (sub && sub.options?.applicationServerKey && new Uint8Array(sub.options.applicationServerKey).join() !== key.join()) { await sub.unsubscribe(); sub = null; }
  sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await api('/api/push/subscribe', { endpoint: sub.endpoint }, 20000);
}
async function pushOff() {
  const sub = await pushSub();
  if (sub) { await api('/api/push/unsubscribe', { endpoint: sub.endpoint }, 20000).catch(() => {}); await sub.unsubscribe(); }
}
async function drawPush(box) {
  if (!box) return;
  const ios = /iPhone|iPad/.test(navigator.userAgent), app = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (!pushable()) {
    box.innerHTML = `<p class="hint">${ios && !app ? 'На iPhone уведомления приходят только приложению: «Поделиться» → «На экран Домой», потом откройте пульт оттуда и включите здесь.' : 'Этот браузер не умеет уведомления.'}</p>`;
    return;
  }
  const sub = await pushSub().catch(() => null), perm = Notification.permission;
  box.innerHTML = '<p class="hint">' + (perm === 'denied' ? 'Уведомления пульту запрещены — разрешите их в настройках браузера или телефона.'
    : sub && perm === 'granted' ? 'На этом устройстве уведомления о новых входах включены.' : 'Пуш на это устройство, когда в пульт входят с другого.')
    + (S?.bot ? ' Сообщение в бот приходит в любом случае.' : '') + '</p>'
    + (perm === 'denied' ? '' : `<div class="row"><button type="button" data-push="${sub && perm === 'granted' ? 'off' : 'on'}">${sub && perm === 'granted' ? 'Выключить' : 'Включить уведомления'}</button></div>`);
  box.onclick = async e => {
    const b = e.target.closest('[data-push]');
    if (!b) return;
    b.disabled = true;
    try { await (b.dataset.push === 'on' ? pushOn() : pushOff()); }
    catch (err) { toast(err.message); }
    drawPush(box);
  };
}
// подписка есть — привязать её к нынешней сессии (новый вход на том же телефоне); раз за запуск, молча
let pushBound = false;
async function pushRebind() {
  if (pushBound || !S?.push_key || !pushable() || Notification.permission !== 'granted') return;
  pushBound = true;
  try { const sub = await pushSub(); if (sub) await api('/api/push/subscribe', { endpoint: sub.endpoint }, 20000); }
  catch { pushBound = false; }
}
// тап по уведомлению при открытом пульте — сервис-воркер просит открыть вход здесь
navigator.serviceWorker?.addEventListener('message', e => {
  if (e.data?.type !== 'workspace-open-login') return;
  const id = new URL(e.data.url, location.origin).searchParams.get('login');
  if (id && /^[0-9a-f]{8}$/.test(id)) openPane('login:' + id);
});

// дайджест — только после галочек разделов (все отмечены) и «Запустить»
function confirmDigest(sections, asked) {
  const log = $('#log');
  log.querySelector('.confirm')?.remove();
  const box = document.createElement('form');
  box.className = 'confirm';
  box.innerHTML = `<h3>Дайджест — что собрать</h3><p class="hint">${asked ? 'На «' + esc(asked) + '». ' : ''}Разделы подключённых источников; снимите лишнее.</p>`
    + `<div class="checks">${sections.map(s => `<label><input type="checkbox" name="s" value="${esc(s.name)}" checked>${esc(s.title)}</label>`).join('')}</div>`
    + '<div class="row"><button type="submit" class="go">Запустить</button><button type="button" data-cancel>Отмена</button></div>';
  box.addEventListener('submit', async e => {
    e.preventDefault();
    const names = new FormData(box).getAll('s');
    if (!names.length) return say('Отметьте хотя бы один раздел.');
    try {
      const r = await api('/api/digest', { sid, sections: names, page: pageNow() });
      box.remove();
      if (r.attach) { toast('дайджест уже идёт — открываю его'); return attachDigest(r.attach); }
      S.busy = [...new Set([...(S.busy || []), sid])]; renderChat();
    } catch (err) { say(err.message); }
  });
  box.querySelector('[data-cancel]').addEventListener('click', () => box.remove());
  log.append(box);
  log.scrollTop = log.scrollHeight;
  box.querySelector('.go').focus();
}

function onChat(ev) {
  if (ev.kind === 'start') {
    S.busy = [...new Set([...(S.busy || []), ev.id])];
    delete bufs[ev.id];
    if (ev.id === sid) renderChat();
    if (tabsView()) render();                          // звёздочка на вкладке разговора
    return;
  }
  if (ev.kind === 'ask') {
    S.asks = [...(S.asks || []), { ...ev.ask, sid: ev.id }];
    if (ev.id === sid) { $('#log').insertAdjacentHTML('beforeend', askCard(ev.ask)); $('#log').scrollTop = $('#log').scrollHeight; }
    else toast(`модель в разговоре «${chatTitle(ev.id)}» просит разрешения`);
    return;
  }
  if (ev.kind === 'asked') {
    S.asks = (S.asks || []).filter(q => q.id !== ev.ask.id);
    const card = document.querySelector(`[data-ask="${CSS.escape(ev.ask.id)}"]`);
    if (card) card.outerHTML = `<p class="rev">${ev.ask.allow ? 'разрешено' : 'не разрешено'}</p>`;
    return;
  }
  if (ev.kind === 'done') { delete bufs[ev.id]; if (ev.error && (!ev.id || ev.id === sid)) say(ev.error); refresh(); return; }
  if (!ev.id) return;
  const b = bufOf(ev.id);                               // копится и у разговора, который сейчас не на экране
  if (ev.kind === 'delta') b.raw += ev.text;
  if (ev.kind === 'text') b.raw = ev.text + '\n\n';
  if (ev.kind === 'step') b.steps.push(ev.text);
  if (ev.kind === 'activity') b.activity[ev.index] = ev.row;
  if (ev.kind === 'status' && ev.text) b.status = ev.text;
  if (ev.kind === 'tokens') b.out = ev.out;
  if (ev.id !== sid) return;
  if (!live) renderChat();
  if (!live) return;
  const body = $('.body', live), log = $('#log');
  const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 120;     // читает выше — не дёргаем
  if (ev.kind === 'delta' || ev.kind === 'text') body.innerHTML = md(b.raw);
  if (ev.kind === 'activity' || ev.kind === 'step') {
    const container = $('.activity', live), details = $('details', container);
    const previous = details && $('ul', details).children[ev.index];
    if (previous && ev.kind === 'activity' && previous.classList.contains(ev.row.kind)) {
      previous.textContent = ev.row.text;
    } else {
      container.innerHTML = activityHtml(b, details?.open ?? true);
    }
  }
  if (ev.kind === 'status' && ev.text) $('.doing', live).textContent = ev.text[0].toUpperCase() + ev.text.slice(1);
  if (ev.kind === 'tokens') live.dataset.out = ev.out;
  if (stick) log.scrollTop = log.scrollHeight; else drawToBottom();
}

// звёздочка Claude и время хода — пока модель работает
const SPARK = ['·', '✢', '✱', '✶', '✻', '✽', '✻', '✶', '✱', '✢'];   // без ✳ и ✴: iPhone рисует их зелёными эмодзи
let spinTimer = null;
function spin(el, t0 = Date.now()) {
  clearInterval(spinTimer);
  let k = 0;
  spinTimer = setInterval(() => {
    if (!el.isConnected) return clearInterval(spinTimer);
    $('.spark', el).textContent = SPARK[k++ % SPARK.length];
    const s = Math.round((Date.now() - t0) / 1000), out = +el.dataset.out || 0;
    $('.meta', el).textContent = (s >= 60 ? Math.floor(s / 60) + ' мин ' + (s % 60) + ' с' : s + ' с') + (out ? ' · ↓ ' + kTok(out) + ' ток.' : '');
  }, 120);
}

// копировать: код из блока и ответ целиком
$('#log').addEventListener('click', async e => {
  const b = e.target.closest('[data-copy], [data-copy-msg]');
  if (!b) return;
  const text = b.matches('[data-copy]') ? b.closest('.code').querySelector('code').textContent
    : b.closest('.msg').querySelector('.body').innerText;
  try { await navigator.clipboard.writeText(text); } catch { return toast('не скопировалось'); }
  const was = b.innerHTML;
  b.innerHTML = ICON.check + (b.matches('[data-copy]') ? '<span>Скопировано</span>' : '');
  setTimeout(() => { b.innerHTML = was; }, 1400);
});

// --- связь ---

// Последнее состояние оболочки — копией в телефоне: пульт открывается сразу (меню, вкладки, страницы со своими
// последними данными), свежее приходит в фоне. Чатов в копии нет — сообщения и список разговоров только с Мака.
// Копии ещё нет и связи нет (первый запуск без сети) — пустое состояние: «Хранилище», новая заметка.
const BLANK = { pages: [], sessions: [], session: null, asks: [], versions: [], models: [], providers: [], prefs: { provider: 'codex', model: '', confirm: false },
  start: 'today', theme: 'auto', busy: [], limits: {}, cwd: '', mode: '', schedule: null, digest: null };
function keepState() {
  store.set('state', { ...S, session: S.session && { ...S.session, messages: [] }, sessions: [], asks: [], busy: [], digest: null });
}
async function refresh() {
  try {
    let st = await api('/api/state' + (sid ? '?sid=' + encodeURIComponent(sid) : ''));
    if (!st.session) {
      const s = st.sessions.find(x => !x.turns) || (await api('/api/new', {})).session;
      sid = s.id;
      store.set('sid', sid);
      st = await api('/api/state?sid=' + encodeURIComponent(sid));
    }
    S = st;
    if (st.now) skew = st.now * 1000 - Date.now();      // часы браузера к часам сервера: по ним меряется опоздание
    keepState();
    for (const x of S.sessions) if (open.includes('chat:' + x.id)) chatTitles[x.id] = x.title;   // названия вкладок — и без связи
    for (const id of Object.keys(chatTitles)) if (!open.includes('chat:' + id)) delete chatTitles[id];
    store.set('chatTitles', chatTitles);
    store.set('boot', { origin: S.pages_origin, home: homeKey(), start: S.start || 'today', chat_view: S.chat_view,
      titles: Object.fromEntries(S.pages.map(p => ['page:' + p.id, p.title])) });
    applyTheme();
    render();
    renderChat();
    drawHub();
    setLink(true);
    pollStats();
    flush();                                            // пульт ответил — заметки и правки с телефона уходят сами
    flushEdits();
    flushTasks();
    pushRebind();
  } catch (err) {
    if (!(err instanceof Offline)) return say('нет связи с оболочкой: ' + err.message);
    if (!S) { S = { ...BLANK }; render(); renderChat(); }
    setLink(false, err.why);
  }
}

// --- two machines by turns (lifeos hub): which machine answers, take or release it. After a release the tunnel stays off
// for a few minutes, so the phone reconnects to the other machine; there the chip offers to take the vault.
const HUB_NAMES = { mac: 'Мак', pc: 'ПК' };
const hubName = n => HUB_NAMES[n] || n || 'никого';
function drawHub() {
  const h = S?.hub, b = $('#top-hub');
  if (!b) return;
  b.hidden = !h?.enabled;
  if (!h?.enabled) return;
  b.textContent = hubName(h.machine) + (h.running ? ' …' : '');
  b.classList.toggle('is-active', h.role === 'active');
  b.classList.toggle('is-orphan', !!h.orphan);
  b.title = h.role === 'active' ? 'Рабочая машина — нажмите, чтобы сдать'
    : 'Запасная: хранилище у ' + hubName(h.holder) + ' — нажмите, чтобы взять';
}
async function hubAction() {
  const h = S?.hub;
  if (!h?.enabled || h.running) return;
  let body;
  if (h.role === 'active') {
    if (!confirm(`Сдать ${hubName(h.machine)}? Коммит, снимок, замок снимается; пульт на 3 минуты перейдёт на другую машину.`)) return;
    body = { action: 'release' };
  } else {
    const other = h.holder && h.holder !== h.machine;
    const since = (h.since || '').slice(0, 16).replace('T', ' ');
    if (!confirm(other ? `Хранилище у ${hubName(h.holder)} с ${since}: оно не сдано. Взять всё равно? Что ${hubName(h.holder)} сделал после последней точки, останется у него отдельно.`
      : `Взять хранилище на ${hubName(h.machine)}?`)) return;
    body = { action: 'take', force: !!other };
  }
  try {
    S.hub = (await api('/api/hub', body, 15000)).hub;
    drawHub();
    toast(body.action === 'take' ? 'Беру хранилище…' : 'Сдаю…');
  } catch (err) { toast(err.message); }
}
function onHub(h) {
  const was = S?.hub?.running;
  if (!S) return;
  S.hub = h;
  drawHub();
  if (!was || h.running) return;
  if (h.error) return toast('Не вышло: ' + h.error);
  const r = h.result || {};
  if (r.kept_apart) return toast(`Хранилище взяла другая машина: работа ${hubName(h.machine)} отложена в ветку ${r.branch || '—'}`);
  if (was === 'take') toast(`Хранилище на ${hubName(h.machine)}` + (r.restored ? `: из снимка ${r.restored.copied} файлов` : ''));
  if (was === 'release') toast('Сдано. Через минуту пульт откроется на другой машине');
}
$('#top-hub').addEventListener('click', hubAction);

// Поток событий. Оболочка шлёт ping каждые 15 с; тишина дольше 45 с — поток мёртв, хотя ошибки не было (туннель,
// сон телефона): переподключиться и перечитать состояние, иначе потерянный «done» оставит чат «думающим». Без связи
// переподключение — реже: раз в 15 с, это же и проверка, не вернулась ли связь.
function listen() {
  const es = new EventSource('/api/events');
  let heard = Date.now(), gone = false;
  const restart = () => { if (gone) return; gone = true; clearInterval(watch); es.close(); setTimeout(() => { listen(); refresh(); }, link.ok === false ? 15000 : 3000); };
  const watch = setInterval(() => { if (Date.now() - heard > 45000) restart(); }, 10000);
  const on = (kind, fn) => es.addEventListener(kind, e => { heard = Date.now(); fn(e); });
  on('ping', () => {});
  on('notes', () => {
    stage.querySelectorAll('iframe').forEach(f => f.contentWindow?.postMessage({type: 'workspace-notes'}, pagesOrigin()));
  });
  on('chat', e => onChat(JSON.parse(e.data)));
  on('pages', e => { refresh(); if (JSON.parse(e.data || '{}').reload) reloadPanes(); else dataChanged(true); });   // ход модели — на месте
  on('data', e => { dataChanged(JSON.parse(e.data || '{}').all); if (active && isLogin(active)) loadLogin(); });   // «обновить» из другого окна, раздел дайджеста, новый вход
  on('digest', e => { if (S) { S.digest = JSON.parse(e.data); drawDigest(); } });
  on('hub', e => onHub(JSON.parse(e.data)));
  es.onopen = () => { heard = Date.now(); };
  es.onerror = restart;
}

addEventListener('resize', () => { folds(); render(); });

// телефон: при клавиатуре Safari прокручивает всю страницу к полю ввода, и шапка уезжает. Оболочка встаёт ровно в
// видимую область: высота — её высота, сдвиг Safari — обратно; шапка сверху, поле ввода над клавиатурой.
if (window.visualViewport) {
  const vv = window.visualViewport, root = document.documentElement;
  const fit = () => {
    if (!mobile()) { root.style.removeProperty('--vvh'); document.body.style.transform = ''; return; }
    const log = $('#log'), h0 = log.clientHeight;
    root.style.setProperty('--vvh', vv.height + 'px');
    document.body.style.transform = vv.offsetTop ? `translateY(${vv.offsetTop}px)` : '';
    // клавиатура открылась или ушла — лента меняет высоту снизу. Держим нижний край видимого: на экране остаётся тот
    // кусок, что читали, а не прыжок в конец ленты (Пример 25.11); кто был внизу, внизу и остаётся
    const d = h0 - log.clientHeight;
    if (d && h0 && log.clientHeight) { log.scrollTop += d; drawToBottom(); }
    if (document.activeElement?.matches?.('.ed-body')) keepCaret(document.activeElement);   // высота уже новая: замер читает её
  };
  vv.addEventListener('resize', fit);
  vv.addEventListener('scroll', fit);
  addEventListener('scroll', () => { if (mobile() && scrollY) scrollTo(0, 0); }, { passive: true });
  fit();
}

// телефон: листают чат вверх, к прежним сообщениям, — клавиатура уходит, чтобы читать на весь экран (Автор, 10.11).
// По пальцу, а не по scroll: ленту листает и сама оболочка, когда приходит ответ, — тогда клавиатура остаётся.
{
  const log = $('#log');
  let y0 = null;
  log.addEventListener('touchstart', e => { y0 = e.touches.length === 1 ? e.touches[0].clientY : null; }, { passive: true });
  log.addEventListener('touchmove', e => {
    if (y0 === null || document.activeElement !== $('#input')) return;
    if (e.touches[0].clientY - y0 > 24) { $('#input').blur(); y0 = null; }   // палец вниз — лента вверх
  }, { passive: true });
  log.addEventListener('touchend', () => { y0 = null; }, { passive: true });
}
(async () => {
  sid = store.get('sid', null);
  folds();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});   // вид — в кеш телефона
  navigator.storage?.persist?.().catch(() => {});      // попросить браузер не стирать очередь заметок
  S = store.get('state', null);                        // копия — сразу на экран, не дожидаясь Мака
  const cached = !!S;
  if (cached) { render(); renderChat(); applyStart(); document.body.classList.toggle('is-unlinked', link.ok === false); }
  await refresh();
  pollStats();                                         // Мак спит — сервис статистики всё равно спросить
  if (!S) {
    const boot = $('#boot-wait');
    if (boot) {
      boot.classList.add('load-failed');
      boot.innerHTML = '<p>Не удалось загрузить панель</p><button type="button">Повторить</button>';
      boot.querySelector('button').onclick = () => location.reload();
    }
    return;
  }
  if (!cached) { applyStart(); if (!S.pages.length) openPane('new'); }
  // ссылка из бота или уведомления: /?login=<id> — вкладка этого входа поверх стартовой
  const lid = new URLSearchParams(location.search).get('login');
  if (lid && /^[0-9a-f]{8}$/.test(lid)) { openPane('login:' + lid); history.replaceState(null, '', '/'); }
  listen();
})();
