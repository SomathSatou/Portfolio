/* AUDIT · automia — frontend Matrix (vanilla JS) */
'use strict';

const API = '/api';
const LS = { access: 'audit_access', refresh: 'audit_refresh' };

/* ─── Matrix rain ─── */
(function rain() {
  const c = document.getElementById('rain');
  const ctx = c.getContext('2d');
  const glyphs = 'アイウエオカキクケコサシスセソ0123456789$#@%&*+=<>;:';
  let cols, drops;
  function size() {
    c.width = innerWidth;
    c.height = innerHeight;
    cols = Math.floor(c.width / 16);
    drops = Array.from({ length: cols }, () => Math.random() * -50);
  }
  size();
  addEventListener('resize', size);
  (function frame() {
    ctx.fillStyle = 'rgba(0,0,0,0.08)';
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.font = '15px monospace';
    for (let i = 0; i < cols; i++) {
      const ch = glyphs[Math.random() * glyphs.length | 0];
      ctx.fillStyle = Math.random() < 0.05 ? '#b6ffb6' : '#00ff41';
      ctx.fillText(ch, i * 16, drops[i] * 16);
      if (drops[i] * 16 > c.height && Math.random() > 0.975) drops[i] = 0;
      drops[i]++;
    }
    requestAnimationFrame(frame);
  })();
})();

/* ─── helpers ─── */
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function fmtTs(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'medium' });
}
function fmtDur(sec) {
  if (sec == null) return '—';
  if (sec < 60) return sec + 's';
  if (sec < 3600) return Math.floor(sec / 60) + 'm' + (sec % 60 ? (sec % 60) + 's' : '');
  const h = Math.floor(sec / 3600);
  return h + 'h' + String(Math.floor((sec % 3600) / 60)).padStart(2, '0');
}
function fmtGeo(s) {
  const parts = [s.geo_city, s.geo_country].filter(Boolean);
  const geo = parts.length ? esc(parts.join(', ')) : '<span class="t-dim">—</span>';
  return geo + (s.label ? ` <span class="tag">${esc(s.label)}</span>` : '');
}

/* ─── auth : session hub (cookie .automia.org) ou JWT legacy ─── */
let sessionAuth = false;

function csrfToken() {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? m[1] : '';
}

function authHeaders() {
  return sessionAuth
    ? { 'X-CSRFToken': csrfToken() }
    : { 'Authorization': 'Bearer ' + localStorage.getItem(LS.access) };
}

/* ─── API ─── */
async function api(path, opts = {}, retry = true) {
  const res = await fetch(API + path, {
    ...opts,
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(),
      ...(opts.headers || {}),
    },
  });
  if (res.status === 401 && retry && !sessionAuth && localStorage.getItem(LS.refresh)) {
    const ok = await refreshToken();
    if (ok) return api(path, opts, false);
  }
  if (res.status === 401 || res.status === 403) {
    if (path !== '/audit/login/') logout();
    throw new Error('denied');
  }
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}

async function refreshToken() {
  try {
    const res = await fetch(API + '/auth/refresh/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh: localStorage.getItem(LS.refresh) }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    localStorage.setItem(LS.access, data.access);
    if (data.refresh) localStorage.setItem(LS.refresh, data.refresh);
    return true;
  } catch { return false; }
}

function logout() {
  if (sessionAuth) {
    fetch(API + '/auth/session/logout/', { method: 'POST' }).catch(() => {});
    sessionAuth = false;
  }
  localStorage.removeItem(LS.access);
  localStorage.removeItem(LS.refresh);
  $('dash-view').classList.add('hidden');
  $('login-view').classList.remove('hidden');
}

/* ─── login ─── */
$('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  $('login-error').textContent = '';
  try {
    const res = await fetch(API + '/audit/login/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: $('email').value,
        password: $('password').value,
      }),
    });
    if (!res.ok) throw new Error(res.status === 403
      ? 'ACCESS DENIED — compte non autorisé'
      : 'Erreur ' + res.status);
    const data = await res.json();
    localStorage.setItem(LS.access, data.access);
    localStorage.setItem(LS.refresh, data.refresh);
    $('login-view').classList.add('hidden');
    $('dash-view').classList.remove('hidden');
    loadAll();
  } catch (err) {
    $('login-error').textContent = '» ' + err.message;
  }
});
$('logout').addEventListener('click', logout);

/* ─── tabs ─── */
document.querySelectorAll('.tab[data-tab]').forEach((b) =>
  b.addEventListener('click', () => {
    document.querySelectorAll('.tab[data-tab]').forEach((x) => x.classList.remove('active'));
    b.classList.add('active');
    document.querySelectorAll('.panel').forEach((p) => p.classList.add('hidden'));
    $('tab-' + b.dataset.tab).classList.remove('hidden');
  }));

/* ─── state & loaders ─── */
const pager = { sessions: 1, commands: 1, events: 1, bans: 1 };
let users = [];

function table(el, head, rows) {
  el.innerHTML = '<thead><tr>' + head.map((h) => `<th>${h}</th>`).join('') +
    '</tr></thead><tbody>' +
    (rows.length ? rows.join('') :
      `<tr><td colspan="${head.length}" class="t-dim">— aucune donnée —</td></tr>`) +
    '</tbody>';
}

async function loadSummary() {
  const s = await api('/audit/summary/');
  $('stats').innerHTML = [
    ['SESSIONS', s.total_sessions],
    ['COMMANDES', s.total_commands],
    ['ÉCHECS LOGIN', s.failed_logins, 'warn'],
    ['UTILISATEURS', s.users.length],
  ].map(([l, n, cls]) =>
    `<div class="stat ${cls || ''}"><div class="num">${n}</div><div class="lbl">${l}</div></div>`).join('');

  table($('users-table'),
    ['USER', 'SESSIONS', 'COMMANDES', 'DERNIÈRE CONNEXION'],
    s.users.map((u) => `<tr>
      <td class="t-green">${esc(u.username)}</td>
      <td>${u.sessions}</td><td>${u.commands}</td>
      <td class="t-dim">${fmtTs(u.last_login)}</td></tr>`));

  table($('ips-table'),
    ['IP', 'LOCALISATION', 'NB', 'VUE LE'],
    s.recent_ips.map((r) => `<tr>
      <td class="t-green">${esc(r.ip)}</td>
      <td>${fmtGeo(r)}</td>
      <td>${r.count}</td>
      <td class="t-dim">${fmtTs(r.last_seen)}</td></tr>`));
}

async function loadSessions() {
  const p = new URLSearchParams({ page: pager.sessions, page_size: 50 });
  if ($('f-sess-user').value) p.set('user', $('f-sess-user').value);
  if ($('f-sess-ip').value) p.set('ip', $('f-sess-ip').value);
  const d = await api('/audit/sessions/?' + p);
  table($('sessions-table'),
    ['USER', 'LOGIN', 'LOGOUT', 'DURÉE', 'IP', 'POSITION', 'SRC'],
    d.results.map((s) => `<tr>
      <td class="t-green">${esc(s.username)}</td>
      <td>${fmtTs(s.login_at)}</td>
      <td>${s.logout_at ? fmtTs(s.logout_at) : '<span class="t-green">● actif</span>'}</td>
      <td class="t-dim">${fmtDur(s.duration_seconds)}</td>
      <td>${esc(s.ip || '—')}</td>
      <td>${fmtGeo(s)}</td>
      <td class="t-dim">${esc(s.source)}</td></tr>`));
  setPager('sess', d);
}

async function loadCommands() {
  const p = new URLSearchParams({ page: pager.commands, page_size: 50 });
  if ($('f-cmd-user').value) p.set('user', $('f-cmd-user').value);
  if ($('f-cmd-source').value) p.set('source', $('f-cmd-source').value);
  if ($('f-cmd-q').value) p.set('q', $('f-cmd-q').value);
  const d = await api('/audit/commands/?' + p);
  table($('commands-table'),
    ['USER', 'HORODATAGE', 'COMMANDE', 'RUN_AS', 'SOURCE'],
    d.results.map((c) => `<tr>
      <td class="t-green">${esc(c.username)}</td>
      <td class="t-dim">${fmtTs(c.executed_at)}</td>
      <td class="t-cmd">${esc(c.command)}</td>
      <td class="t-dim">${esc(c.run_as || '—')}</td>
      <td class="t-dim">${esc(c.source)}</td></tr>`));
  setPager('cmd', d);
}

async function loadEvents() {
  const p = new URLSearchParams({ page: pager.events, page_size: 50 });
  if ($('f-ev-type').value) p.set('type', $('f-ev-type').value);
  if ($('f-ev-ip').value) p.set('ip', $('f-ev-ip').value);
  if ($('f-ev-unbanned').classList.contains('on')) p.set('exclude_banned', '1');
  const d = await api('/audit/auth-events/?' + p);
  table($('events-table'),
    ['HORODATAGE', 'TYPE', 'USER', 'IP', 'POSITION', 'ACTION'],
    d.results.map((e) => `<tr>
      <td>${fmtTs(e.occurred_at)}</td>
      <td class="${e.event_type === 'failed_login' ? 't-red' : 't-dim'}">${esc(e.event_type)}</td>
      <td>${esc(e.username || '—')}</td>
      <td class="t-green">${esc(e.ip || '—')}</td>
      <td>${fmtGeo(e)}</td>
      <td>${e.ip ? `<button class="ban-btn" data-ip="${esc(e.ip)}">BAN</button>` : ''}</td></tr>`));
  setPager('ev', d);
}

async function loadBans() {
  const p = new URLSearchParams({ page: pager.bans, page_size: 50 });
  if ($('f-ban-ip').value) p.set('ip', $('f-ban-ip').value);
  const d = await api('/audit/bans/?' + p);
  table($('bans-table'),
    ['IP', 'SOURCE', 'RAISON', 'BANNI LE', 'PAR', 'ACTION'],
    d.results.map((b) => `<tr>
      <td class="${b.source.startsWith('blocklist') ? 't-dim' : 't-red'}">${esc(b.ip)}</td>
      <td class="t-dim">${esc(b.source)}</td>
      <td class="t-dim">${esc(b.reason || '—')}</td>
      <td>${fmtTs(b.created_at)}</td>
      <td class="t-dim">${esc(b.requested_by || 'auto')}</td>
      <td><button class="unban-btn" data-ip="${esc(b.ip)}">DÉBLOQUER</button></td></tr>`));
  setPager('ban', d);
}

async function banIp(ip) {
  if (!confirm(`Bannir ${ip} ?\n(tout le trafic entrant sera DROP)`)) return;
  const r = await fetch(API + '/audit/bans/ban/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ ip, reason: 'ban manuel' }),
  });
  const d = await r.json();
  alert(d.detail || 'demande envoyée');
  loadBans();
}

async function unbanIp(ip) {
  if (!confirm(`Débloquer ${ip} ?`)) return;
  const r = await fetch(API + '/audit/bans/unban/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ ip }),
  });
  const d = await r.json();
  alert(d.detail || 'demande envoyée');
  loadBans();
}

document.addEventListener('click', (e) => {
  if (e.target.classList.contains('ban-btn')) banIp(e.target.dataset.ip);
  if (e.target.classList.contains('unban-btn')) unbanIp(e.target.dataset.ip);
});
$('f-ban-reload').addEventListener('click', loadBans);
$('f-ev-unbanned').addEventListener('click', () => {
  $('f-ev-unbanned').classList.toggle('on');
  pager.events = 1;
  loadEvents();
});

/* ─── whitelist ─── */
async function loadWhitelist() {
  const [wl, mode] = await Promise.all([
    api('/audit/whitelist/'),
    api('/audit/whitelist/mode/'),
  ]);
  const on = mode.mode === 'on';
  $('wl-mode').textContent = on ? '■ DÉSACTIVER LE MODE WHITELIST' : '▶ ACTIVER LE MODE WHITELIST';
  $('wl-mode').className = 'btn' + (on ? ' btn-danger' : '');
  $('wl-status').innerHTML = on
    ? '> <span class="t-green">MODE WHITELIST ACTIF</span> — port 22 filtré (whitelist + GitHub Actions + IPs légitimes)'
    : '> mode whitelist inactif — SSH ouvert à toutes les IPs (bans actifs uniquement)';
  table($('wl-table'),
    ['IP/CIDR', 'TYPE', 'NOTE', 'AJOUTÉ PAR', 'LE', 'ACTION'],
    wl.results.map((w) => {
      const knock = w.kind === 'knock';
      const url = knock ? `${API}/audit/knock/${w.token}/` : '';
      const cidrCell = knock && w.cidr === '0.0.0.0/32'
        ? '<span class="t-dim">(en attente du 1er knock)</span>'
        : `<span class="t-green">${esc(w.cidr)}</span>`;
      const lastKnock = knock && w.last_knock_at
        ? `<br><span class="t-dim">dernier knock ${fmtTs(w.last_knock_at)}</span>` : '';
      return `<tr>
      <td>${cidrCell}${lastKnock}</td>
      <td>${knock
        ? `<button class="wl-copy" data-url="${esc(url)}" title="${esc(url)}">⧉ KNOCK</button>`
        : '<span class="t-dim">static</span>'}</td>
      <td>${esc(w.note || '—')}</td>
      <td class="t-dim">${esc(w.added_by || '—')}</td>
      <td class="t-dim">${fmtTs(w.created_at)}</td>
      <td><button class="unban-btn wl-del" data-id="${w.id}">RETIRER</button></td></tr>`;
    }));
}

$('wl-mode').addEventListener('click', async () => {
  const on = $('wl-mode').textContent.includes('DÉSACTIVER');
  if (on && !confirm('Désactiver le mode whitelist ?\nLe port SSH redeviendra ouvert à toutes les IPs.')) return;
  if (!on && !confirm('ACTIVER le mode whitelist SSH ?\n\nSeules les IPs whitelistées + GitHub Actions + IPs ayant déjà eu une session pourront se connecter en SSH.\n\n⚠ Vérifie que ton IP actuelle est dans la whitelist !')) return;
  const r = await fetch(API + '/audit/whitelist/mode/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ mode: on ? 'off' : 'on' }),
  });
  const d = await r.json();
  alert(d.detail || 'ok');
  loadWhitelist();
});

$('wl-add').addEventListener('click', async () => {
  const cidr = $('f-wl-cidr').value.trim();
  if (!cidr) return;
  const r = await fetch(API + '/audit/whitelist/add/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ cidr, note: $('f-wl-note').value.trim() }),
  });
  const d = await r.json();
  if (!r.ok) return alert(d.detail || 'erreur');
  $('f-wl-cidr').value = ''; $('f-wl-note').value = '';
  loadWhitelist();
});

$('wl-knock').addEventListener('click', async () => {
  const note = $('f-wl-note').value.trim() || prompt('Nom du détenteur (ex: toi, akoia…) :', '');
  if (note === null) return;
  const r = await fetch(API + '/audit/whitelist/add/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ kind: 'knock', note }),
  });
  const d = await r.json();
  if (!r.ok) return alert(d.detail || 'erreur');
  prompt('Lien knock à transmettre (le visiter whitelist son IP actuelle) :', d.knock_url);
  $('f-wl-note').value = '';
  loadWhitelist();
});

document.addEventListener('click', async (e) => {
  if (e.target.classList.contains('wl-copy')) {
    try { await navigator.clipboard.writeText(e.target.dataset.url); }
    catch { prompt('Copie ce lien :', e.target.dataset.url); }
    return;
  }
  if (!e.target.classList.contains('wl-del')) return;
  if (!confirm('Retirer cette entrée de la whitelist ?')) return;
  const r = await fetch(API + '/audit/whitelist/remove/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ id: parseInt(e.target.dataset.id) }),
  });
  const d = await r.json();
  if (!r.ok) alert(d.detail || 'erreur');
  loadWhitelist();
});

function setPager(prefix, d) {
  const key = { sess: 'sessions', cmd: 'commands', ev: 'events', ban: 'bans' }[prefix];
  $(prefix + '-page').textContent = `page ${pager[key]} — ${d.count} entrées`;
  $(prefix + '-prev').disabled = !d.previous;
  $(prefix + '-next').disabled = !d.next;
}
function bindPager(prefix, key, fn) {
  $(prefix + '-prev').addEventListener('click', () => { if (pager[key] > 1) { pager[key]--; fn(); } });
  $(prefix + '-next').addEventListener('click', () => { pager[key]++; fn(); });
}
bindPager('sess', 'sessions', loadSessions);
bindPager('cmd', 'commands', loadCommands);
bindPager('ev', 'events', loadEvents);
bindPager('ban', 'bans', loadBans);

async function loadUsers() {
  const d = await api('/audit/users/');
  users = d.users;
  for (const sel of ['f-sess-user', 'f-cmd-user']) {
    const cur = $(sel).value;
    $(sel).innerHTML = '<option value="">— tous les users —</option>' +
      users.map((u) => `<option>${esc(u)}</option>`).join('');
    $(sel).value = cur;
  }
}

for (const [id, fn, key] of [
  ['f-sess-user', loadSessions, 'sessions'],
  ['f-sess-ip', loadSessions, 'sessions'],
  ['f-cmd-user', loadCommands, 'commands'],
  ['f-cmd-source', loadCommands, 'commands'],
  ['f-cmd-q', loadCommands, 'commands'],
  ['f-ev-type', loadEvents, 'events'],
  ['f-ev-ip', loadEvents, 'events'],
  ['f-ban-ip', loadBans, 'bans'],
]) {
  $(id).addEventListener(id.startsWith('f-') && $(id).tagName === 'INPUT' ? 'input' : 'change',
    () => { pager[key] = 1; fn(); });
}

/* ─── comptes unix ─── */
async function loadAccounts() {
  const [acct, reqs] = await Promise.all([
    api('/audit/accounts/'),
    api('/audit/accounts/requests/'),
  ]);
  table($('acct-table'),
    ['COMPTE', 'UID', 'SHELL', 'STATUT', 'CLÉS', 'DERNIER LOGIN', 'ÉCHECS', 'ACTIONS'],
    acct.accounts.map((u) => {
      const locked = u.locked;
      const statut = locked
        ? '<span class="t-red">VERROUILLÉ</span>'
        : '<span class="t-green">actif</span>';
      const actions =
        `<button class="ban-btn acct-act" data-u="${esc(u.username)}" data-a="${locked ? 'unlock' : 'lock'}">${locked ? 'UNLOCK' : 'LOCK'}</button>` +
        ` <button class="ban-btn acct-act" data-u="${esc(u.username)}" data-a="reset_password">RESET MDP</button>`;
      return `<tr>
        <td class="t-green">${esc(u.username)}</td>
        <td class="t-dim">${u.uid}</td>
        <td class="t-dim">${esc(u.shell || '—')}</td>
        <td>${statut}</td>
        <td class="t-dim">${u.has_keys ? 'oui' : '—'}</td>
        <td class="t-dim">${fmtTs(u.last_login)}</td>
        <td class="${u.failed_logins > 100 ? 't-red' : 't-dim'}">${u.failed_logins}</td>
        <td>${actions}</td></tr>`;
    }));
  table($('acct-req-table'),
    ['COMPTE', 'ACTION', 'STATUT', 'PAR', 'RÉSULTAT', 'ERREUR', 'FAIT LE'],
    reqs.requests.map((r) => {
      const res = r.result && r.result.startsWith('prev_shell')
        ? '<span class="t-dim">—</span>'
        : (r.result ? `<span class="t-yellow">${esc(r.result)}</span>` : '<span class="t-dim">—</span>');
      const st = r.status === 'done' ? `<span class="t-green">${r.status}</span>`
        : r.status === 'error' ? `<span class="t-red">${r.status}</span>`
        : `<span class="t-yellow">${r.status}</span>`;
      return `<tr>
        <td>${esc(r.username)}</td>
        <td>${esc(r.action)}</td>
        <td>${st}</td>
        <td class="t-dim">${esc(r.requested_by || '—')}</td>
        <td>${res}</td>
        <td class="t-dim">${esc(r.error || '—')}</td>
        <td class="t-dim">${fmtTs(r.done_at)}</td></tr>`;
    }));
}

document.addEventListener('click', async (e) => {
  if (!e.target.classList.contains('acct-act')) return;
  const u = e.target.dataset.u, a = e.target.dataset.a;
  const labels = { lock: 'Verrouiller', unlock: 'Déverrouiller', reset_password: 'Regénérer le mot de passe de' };
  if (!confirm(`${labels[a]} ${u} ?`)) return;
  const r = await fetch(API + '/audit/accounts/action/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ username: u, action: a }),
  });
  const d = await r.json();
  alert(d.detail || 'ok');
  setTimeout(loadAccounts, 3000);
});

async function loadAll() {
  $('status').textContent = '● SYNC…';
  try {
    await Promise.all([loadSummary(), loadSessions(), loadCommands(), loadEvents(), loadBans(), loadWhitelist(), loadUsers(), loadAccounts()]);
    $('status').textContent = '● LINKED';
  } catch (e) {
    $('status').textContent = '● ERREUR';
  }
}

/* ─── auto-refresh + horloge ─── */
let timer = null;
$('autorefresh').addEventListener('click', () => {
  const on = $('autorefresh').classList.toggle('on');
  if (on) timer = setInterval(loadAll, 30000);
  else clearInterval(timer);
});
setInterval(() => {
  $('clock').textContent = new Date().toLocaleString('fr-FR', {
    weekday: 'short', day: '2-digit', month: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
}, 1000);

/* ─── session existante : hub AutomIA (cookie) puis JWT legacy ─── */
(async () => {
  try {
    const r = await fetch(API + '/auth/me/', { credentials: 'same-origin' });
    if (r.ok) {
      const me = await r.json();
      if (me.is_staff) {
        sessionAuth = true;
        await fetch(API + '/auth/csrf/');  // dépose le cookie csrftoken
        $('login-view').classList.add('hidden');
        $('dash-view').classList.remove('hidden');
        loadAll();
        return;
      }
    }
  } catch { /* pas de session hub */ }
  if (localStorage.getItem(LS.access)) {
    $('login-view').classList.add('hidden');
    $('dash-view').classList.remove('hidden');
    loadAll();
  }
})();
