import { api } from '../api.js';
import { html, setHTML, $, esc } from '../ui.js';

export function renderLogin(root, onLoggedIn, notice = '') {
  setHTML(root, html`
    <div class="login-wrap">
      <section class="login-art">
        <div class="row" style="gap:12px"><div class="brand-mark">GF</div><div><div class="brand-name">GARMENT FLOW</div><div class="brand-sub">Production Planning System</div></div></div>
        <div>
          <h2>Plan every line. See every day. Ship on time.</h2>
          <p>One schedule for orders, line capacity and daily output – so delays show up on the board before they show up at the shipping dock.</p>
          <div class="mini-gantt" aria-hidden="true">
            <div style="width:78%;background:#3b82f6"></div><div style="width:55%;margin-left:18%;background:#22a55b"></div>
            <div style="width:40%;margin-left:5%;background:#a3d935"></div><div style="width:62%;margin-left:30%;background:#e5484d"></div>
          </div>
        </div>
        <small style="color:#8ea6c6">Garment Flow · local desktop edition</small>
      </section>
      <section class="login-form">
        <form id="login-form" novalidate>
          <div><h1>Sign in</h1><p class="muted" style="margin:6px 0 0">Use your Garment Flow account.</p></div>
          ${notice ? html`<div class="err">${notice}</div>` : ''}
          <div class="err" id="login-err" hidden></div>
          <div class="field"><label for="u">Username</label><input id="u" name="username" type="text" autocomplete="username" autofocus></div>
          <div class="field"><label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password"></div>
          <button class="btn primary" id="login-btn" type="submit">Sign in</button>
        </form>
      </section>
    </div>`);
  const form = $('#login-form', root);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const err = $('#login-err', root), btn = $('#login-btn', root);
    err.hidden = true;
    if (!form.username.value.trim() || !form.password.value) { err.textContent = 'Enter your username and password.'; err.hidden = false; return; }
    btn.disabled = true; btn.textContent = 'Signing in…';
    try {
      const res = await api.post('/auth/login', { username: form.username.value.trim(), password: form.password.value });
      onLoggedIn(res.user);
    } catch (ex) {
      err.textContent = ex.message; err.hidden = false;
      btn.disabled = false; btn.textContent = 'Sign in';
      form.password.select();
    }
  });
}
