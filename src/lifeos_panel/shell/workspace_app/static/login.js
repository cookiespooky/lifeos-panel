// Вход в оболочку извне: логин, пароль и код из приложения-аутентификатора; сессия — cookie, которую скрипт не видит.
// Логин нужен телефону: по паре «логин + пароль» связка ключей запоминает и подставляет пароль.
'use strict';
const f = document.getElementById('login'), err = document.getElementById('err');
f.addEventListener('submit', async (e) => {
  e.preventDefault();
  err.textContent = '';
  const b = f.querySelector('button');
  b.disabled = true;
  try {
    const r = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Workspace': '1' },
      body: JSON.stringify({ user: f.username.value.trim(), password: f.password.value, code: f.code.value.trim() }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'не получилось');
    location.replace('/');
  } catch (x) {
    err.textContent = x.message;
    f.code.value = '';
    f.code.focus();
  } finally { b.disabled = false; }
});

// Страница входа — значит, выход или сессия отозвана: копию данных страниц на этом телефоне забыть (page.js, ?forget).
// Она лежит у адреса страниц, поэтому — невидимой рамкой с него.
(() => {
  // копия состояния оболочки (меню, страницы) — тоже; неотправленные заметки и правки остаются: это текст человека
  try { ['workspace.state', 'workspace.link', 'workspace.stats'].forEach((k) => localStorage.removeItem(k)); } catch { /* нет доступа */ }
  let origin = '';
  try { origin = (JSON.parse(localStorage.getItem('workspace.boot')) || {}).origin || ''; } catch { return; }
  if (!/^https?:\/\//.test(origin)) return;
  const fr = document.createElement('iframe');
  fr.hidden = true;
  fr.setAttribute('sandbox', 'allow-scripts allow-same-origin');
  fr.src = origin + '/?forget';
  document.body.append(fr);
})();
