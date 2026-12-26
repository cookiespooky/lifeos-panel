// Тема Life OS: светлая, тёмная или как в системе (auto). Выбор — настройка оболочки (settings.json, «Вид»), одна на все
// устройства; здесь только его копия в памяти браузера, чтобы атрибут data-theme на <html> стоял до первой отрисовки, без
// мигания. Скрипт берут оболочка и вход (/app/theme.js) и страницы (/lib/theme.js): у них разные источники и своя копия
// у каждого — оболочке её пишет shell.js по /api/state, страницам — page.js по сообщению оболочки workspace-theme.
(() => {
  const KEY = 'workspace.theme';
  const COLOR = { light: '#F5F6F7', dark: '#1B2128' };      // полоса браузера на телефоне — фон из tokens.css
  const metas = [...document.querySelectorAll('meta[name="theme-color"]')];
  metas.forEach((m) => { m.dataset.own = m.content; });
  const apply = (t) => {
    const on = t === 'light' || t === 'dark';
    if (on) document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
    metas.forEach((m) => { m.content = on ? COLOR[t] : m.dataset.own; });
  };
  try { apply(JSON.parse(localStorage.getItem(KEY))); } catch { /* копии нет или память закрыта — как в системе */ }
  window.lifeosTheme = (t) => {
    apply(t);
    try { localStorage.setItem(KEY, JSON.stringify(t)); } catch { /* не помним — следующее открытие как в системе, потом поправится */ }
  };
})();
