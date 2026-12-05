// DownStream's shell: first-run set-up, sign-in, the sections and the one way to the server.
// A screen is a module, static/js/<name>.js, loaded on its first visit: render(root, params) draws it into root and
// returns its cleanup. It draws its heading before it waits for anything: the shell moves focus there right after
// render. It imports what it shares from "app" or "./app.js": the server's import map sends both, and every screen,
// to the address of its current version, so there is one copy of the shell.

const app = document.getElementById('app'), live = document.getElementById('live');
const NO_ANSWER = 'DownStream stopped answering. Check that it is running, then try again.';
const NOT_LOADED = 'This screen didn’t load. Try again.';
const ADDRESS = /^https?:\/\/[^\s/]+(\/\S*)?$/i;  // as the server checks its URLs

// The sections the navigation lists: hash, label, icon
const SECTIONS = [['#/series', 'Series', 'series'], ['#/downloads', 'Downloads', 'down'],
  ['#/services', 'Services', 'key'], ['#/settings', 'Settings', 'gear']];
// Each hash route: the section it belongs to and the module that draws it; its named groups are the screen's params
const ROUTES = [[/^#\/series$/, 'Series', 'series.js'], [/^#\/downloads$/, 'Downloads', 'downloads.js'],
  [/^#\/services$/, 'Services', 'services.js'], [/^#\/settings$/, 'Settings', 'settings.js']];

/* ---------- Markup ---------- */
export const esc = v => String(v ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
export const ic = (name, cls = '') => `<svg class="ic ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const glyph = (cls, icon) => `<span class="glyph ${cls}" aria-hidden="true">${ic(icon)}</span>`;
export const empty = (icon, title, text, action = '', bad = false) => `<div class="empty"><span class="eicon ${bad ? 'bad' : ''}">${ic(icon)}</span>
  <h2>${title}</h2><p>${esc(text)}</p>${action}</div>`;
let uid = 0;
// A real input with its visible label; its error, or else its note, is linked to it
export function field(name, label, { value = '', type = 'text', err = '', note = '', attrs = '' } = {}) {
  const id = `f${++uid}`;
  const sub = err ? `<p class="fnote bad" id="${id}n">${ic('alert')}${esc(err)}</p>` : note ? `<p class="fnote" id="${id}n">${esc(note)}</p>` : '';
  return `<div class="fcell"><label for="${id}">${label}</label><input class="field" id="${id}" name="${name}" type="${type}"
    value="${esc(value)}" ${err ? 'aria-invalid="true"' : ''} ${sub ? `aria-describedby="${id}n"` : ''} ${attrs}>${sub}</div>`;
}
const primary = label => `<button class="btn primary block lg">${label}</button>`;
const MARK = `<div class="mark" aria-hidden="true">${ic('mark')}</div>`;
export const say = text => { live.textContent = ''; setTimeout(() => { live.textContent = text; }, 50); };
const values = form => Object.fromEntries(new FormData(form));
const off = button => button.matches('[aria-disabled="true"], [aria-busy="true"]');

// A button at work shows a spinner for its label; it keeps focus, and a second press does nothing. The work ends in a
// new view, which replaces the button.
async function busy(button, label, work) {
  if (off(button)) return;
  button.setAttribute('aria-busy', 'true');  // still the main action, so not greyed: off() ignores a second press
  button.setAttribute('aria-label', label);
  button.innerHTML = '<span class="spin"></span>';
  await work();
}

/* ---------- The server ---------- */
let signedIn = false;
const failure = (message, status) => Object.assign(new Error(message), { status });

// Every request goes through here: JSON both ways, marked as the page's own (X-Unshackle). A 401 once signed in is a
// session that ended: the page returns to sign-in, and the caller's promise never settles, as its screen is gone.
export async function api(path, body, method = body === undefined ? 'GET' : 'POST') {
  const headers = { 'X-Unshackle': '1', ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) };
  let r, text;
  try {
    r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    text = await r.text();
  } catch {
    throw failure(NO_ANSWER, 0);
  }
  if (r.status === 401 && signedIn) {
    signIn();
    return new Promise(() => {});
  }
  // the server words its own errors in plain text; anything else (a proxy's error page) is named by its status
  const own = r.headers.get('Content-Type')?.startsWith('text/plain') && text.trim();
  if (!r.ok) throw failure(own || `${r.status} ${r.statusText}`.trim(), r.status);
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    throw failure('DownStream’s answer couldn’t be read. Reload the page, then try again.', r.status);
  }
}

/* ---------- Views ---------- */
const focusOn = el => {
  if (!el) return;
  if (el.matches('h1')) el.tabIndex = -1;
  el.focus({ preventScroll: true });
};
// One cross-fade per change of view; the first paint, and a browser without view transitions, swap at once
function show(update) {
  const changed = !!app.firstElementChild;
  if (changed && document.startViewTransition) document.startViewTransition(() => update(changed));
  else update(changed);
}

// Sign-in and set-up: one form on a dark stage. submit handles its primary button, act its other buttons (data-act),
// input every edit; focus goes to the first field in error, else what `at` names, else the new view's heading.
function auth(title, body, { submit, act, input } = {}, at = '') {
  show(changed => {
    app.innerHTML = `<div class="scroll"><main class="auth" id="main"><form class="col" novalidate>${body}</form></main></div>`;
    document.title = `${title} – DownStream`;
    const form = app.querySelector('form');
    form.addEventListener('submit', e => {
      e.preventDefault();
      const button = e.submitter || form.querySelector('.primary');
      if (!off(button)) submit(form, button);
    });
    form.addEventListener('click', e => {
      const button = e.target.closest('[data-act]');
      if (button && !off(button)) act(button.dataset.act, button, form);
    });
    if (input) form.addEventListener('input', e => input(form, e.target));
    focusOn(form.querySelector('[aria-invalid="true"]') || at && form.querySelector(at) || changed && form.querySelector('h1'));
  });
}

/* ---------- Shell and routes ---------- */
let turn = 0, leave = () => {};

function shell(label) {
  const links = SECTIONS.map(([href, name, icon]) =>
    `<a href="${href}" ${name === label ? 'aria-current="page"' : ''}>${ic(icon)}<span>${name}</span></a>`).join('');
  return `<nav class="side material" aria-label="DownStream"><div class="brand"><span class="mark">${ic('mark')}</span>DownStream</div>${links}</nav>
    <div class="scroll"><main class="main" id="main"></main></div><nav class="tabbar material" aria-label="DownStream">${links}</nav>`;
}

// A section's error state. Sign Out lives in Settings, so it stays reachable while Settings can't be drawn.
const failed = (label, title, message) => `<div class="titlebar"><h1 class="large" id="view-h">${label}</h1></div>${empty('alert', title, message,
  `<button class="btn primary" type="button" data-reload>Try Again</button>${label === 'Settings'
    ? '<button class="btn" type="button" data-signout>Sign Out</button>' : ''}`, true)}`;

async function route() {
  const found = ROUTES.map(([pattern, label, file]) => [location.hash.match(pattern), label, file]).find(([m]) => m);
  if (!found) {
    history.replaceState(null, '', '#/series');
    return route();
  }
  const [match, label, file] = found, mine = ++turn;
  let screen;
  try {
    screen = await import(`./${file}`);
  } catch {  // page files need no session: ask whether the server answers at all, and whether the session ended meanwhile
    const session = await api('/api/session').catch(e => ({ error: e.message }));
    if (mine !== turn || !signedIn) return;
    if (session.logged_in === false) return signIn();
    screen = { render: root => { root.innerHTML = failed(label, `Can’t Load ${label}`, session.error || NOT_LOADED); } };
  }
  if (mine !== turn || !signedIn) return;
  show(changed => {
    leave();
    app.innerHTML = shell(label);
    document.title = `${label} – DownStream`;
    const main = app.querySelector('main');
    try {
      leave = screen.render(main, match.groups || {}) || (() => {});
    } catch {
      leave = () => {};
      main.innerHTML = failed(label, `Can’t Load ${label}`, NOT_LOADED);
    }
    if (changed) focusOn(main.querySelector('h1'));
  });
}

function enter() {
  signedIn = true;
  route();
}

async function signOut(button) {
  await busy(button, 'Signing out', async () => {
    try {
      await api('/api/logout', {});
    } catch (e) {
      leave();
      leave = () => {};
      app.querySelector('main').innerHTML = failed('Settings', 'Can’t Sign Out', e.message);
      return;
    }
    signIn();
  });
}

// What any screen may put on a button: data-reload loads the page again, data-signout signs out
app.addEventListener('click', e => {
  const button = e.target.closest('[data-reload], [data-signout]');
  if (button?.hasAttribute('data-reload')) location.reload();
  else if (button && !off(button)) signOut(button);
});
addEventListener('hashchange', () => signedIn && route());

/* ---------- Sign-in ---------- */
function signIn(err = '', password = '') {
  signedIn = false;
  turn++;  // a screen still loading is not drawn over the sign-in
  leave();
  leave = () => {};
  auth('Sign In', `${MARK}<h1 id="view-h">DownStream</h1>${field('password', 'Password',
    { type: 'password', value: password, err, attrs: 'autocomplete="current-password"' })}${primary('Sign In')}`, {
    submit: (form, button) => busy(button, 'Signing in', async () => {
      const typed = values(form).password;
      try {
        await api('/api/login', { password: typed });
      } catch (e) {
        return signIn(e.message, typed);
      }
      enter();
    }),
  });
}

/* ---------- Set-up: the setup code, a password, Sonarr, Unshackle; or a backup restored ---------- */
const SONARR = ['sonarr_url', 'sonarr_api_key', 'sonarr_downloads'];
const UNSHACKLE = ['unshackle_mode', 'unshackle_url', 'unshackle_api_key', 'unshackle_command'];
const BACK = { password: 'code', sonarr: 'password', unshackle: 'sonarr', restore: 'code' };
const TITLES = { restore: 'Restore', restored: 'Restored' };

function setUp(start) {
  const S = { unshackle_mode: start.unshackle_mode }, E = {}, tested = {};
  let step = 'code', found = {}, backups = [], file = null, restored = null;
  const pick = names => Object.fromEntries(names.map(name => [name, S[name] ?? '']));
  const put = (name, label, o = {}) => field(name, label, { value: S[name], err: E[name], ...o });
  const keyField = () => step === 'sonarr' ? 'sonarr_api_key' : S.unshackle_mode === 'local' ? 'unshackle_command' : 'unshackle_api_key';
  const back = `<button class="back" type="button" data-act="back">${ic('back')}Back</button>`;
  const dots = n => `<div class="steps" role="img" aria-label="Step ${n + 1} of 4">${[0, 1, 2, 3].map(i =>
    `<i class="${i === n ? 'on' : ''}"></i>`).join('')}</div>`;
  const okLine = text => `<span class="ok-line">${glyph('ok', 'check')}${esc(text)}</span>`;  // Sonarr's own version string
  const testRow = () => `<div class="frow"><span data-tested>${tested[step] ? okLine(tested[step]) : ''}</span>
    <button class="btn sm" type="button" data-act="test">Test</button></div>`;
  const where = { attrs: 'type="url" autocomplete="off" spellcheck="false"' };
  const key = what => ({ type: 'password', note: found[`${what}_api_key_set`] ? 'Found in the environment' : '', attrs: 'autocomplete="off"' });
  const mode = m => `data-mode="${m}" ${S.unshackle_mode === m ? '' : 'hidden'}`;
  const day = at => new Date(at).toLocaleDateString(undefined,
    { day: 'numeric', month: 'short', ...(new Date(at).getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }) });
  const choice = (value, title, sub) => `<label class="cell lead"><input class="tick" type="radio" name="backup" value="${esc(value)}"
    ${S.backup === value ? 'checked' : ''}><div><div class="t">${esc(title)}</div><div class="s">${esc(sub)}</div></div><span></span></label>`;
  const outcome = (name, c) => c.ok
    ? `<div class="cell"><span>${name}</span><span class="trail"><span class="status ok">${glyph('ok', 'check')}Connected</span></span></div>`
    : `<div class="cell"><div><div>${name}</div><div class="s bad">${esc(c.error)}</div></div>
      <div class="trail"><span class="status bad">${glyph('bad', 'x')}Not Connected</span></div></div>`;

  const VIEWS = {
    code: () => `${dots(0)}<h1 id="view-h">Set Up DownStream</h1>
      ${put('setup_code', 'Setup Code', { attrs: 'autocomplete="off" autocapitalize="off" spellcheck="false"' })}
      <div class="stack">${primary('Continue')}<button class="btn block lg" type="button" data-act="backups">Restore From Backup</button></div>`,
    password: () => `${back}${dots(1)}<h1 id="view-h">Password</h1>
      ${put('password', 'Password', { type: 'password', attrs: 'autocomplete="new-password"' })}
      ${put('confirm', 'Confirm', { type: 'password', attrs: 'autocomplete="new-password"' })}${primary('Continue')}`,
    sonarr: () => `${back}${dots(2)}<h1 id="view-h">Sonarr</h1>${put('sonarr_url', 'URL', where)}${put('sonarr_api_key', 'API Key', key('sonarr'))}
      ${put('sonarr_downloads', 'Downloads Folder', { attrs: 'autocomplete="off" spellcheck="false"' })}${testRow()}${primary('Continue')}`,
    unshackle: () => `${back}${dots(3)}<h1 id="view-h">Unshackle</h1><fieldset class="fcell"><legend>Runs</legend><div class="seg">
      ${['Remote', 'Local'].map(l => `<label><input type="radio" name="unshackle_mode" value="${l.toLowerCase()}"
        ${S.unshackle_mode === l.toLowerCase() ? 'checked' : ''}>${l}</label>`).join('')}</div></fieldset>
      <div class="stack" ${mode('remote')}>${put('unshackle_url', 'URL', where)}${put('unshackle_api_key', 'API Key', key('unshackle'))}</div>
      <div ${mode('local')}>${put('unshackle_command', 'Command', { attrs: 'placeholder="unshackle" autocomplete="off" spellcheck="false"' })}</div>
      ${testRow()}${primary('Finish Setup')}`,
    restore: () => `${back}<h1 id="view-h">Restore</h1><fieldset><legend class="sec"><h2>${backups.length ? 'Saved Backups' : 'Backup'}</h2></legend>
      <div class="group">${file ? choice('file', file.name, `${Math.ceil(file.size / 1024)} KB`) : ''}${backups.map(b => choice(b.name, day(b.at), b.name)).join('')}
      <button class="cell go" type="button" data-act="file"><span>Choose File</span><span class="trail">${ic('chev', 'chev')}</span></button></div>
      ${E.backup ? `<p class="fnote bad">${ic('alert')}${esc(E.backup)}</p>` : ''}</fieldset>
      <input type="file" accept=".yaml,.yml" hidden>
      ${put('password', 'Password', { type: 'password', note: 'The new password for DownStream', attrs: 'autocomplete="new-password"' })}
      ${S.passphrase === undefined ? '' : put('passphrase', 'Passphrase', { type: 'password', attrs: 'autocomplete="off"' })}${primary('Restore')}`,
    restored: () => `${MARK}<h1 id="view-h">Restored</h1><div class="group">
      <div class="cell"><span>Series</span><span class="trail num">${restored.series}</span></div>
      ${outcome('Sonarr', restored.sonarr)}${outcome('Unshackle', restored.unshackle)}</div>${primary('Continue')}`,
  };

  function go(to, errors = {}, at = '') {
    step = to;
    for (const name in E) delete E[name];
    Object.assign(E, errors);
    auth(TITLES[step] || 'Set Up', VIEWS[step](), { submit, act, input }, at || (E.backup ? '[name="backup"]:checked, [data-act="file"]' : ''));
  }

  // Whether what is typed reaches Sonarr or Unshackle; the row says so, or the key's field says why not
  async function test(form) {
    const at = step, url = at === 'sonarr' ? 'sonarr_url' : 'unshackle_url';
    if ((at === 'sonarr' || S.unshackle_mode === 'remote') && !ADDRESS.test(S[url] || '')) {
      go(at, { [url]: 'Enter an address that starts with http:// or https://' });
      return false;
    }
    const row = form.querySelector('[data-tested]'), hold = form.querySelectorAll('[data-act="test"], .primary');
    row.innerHTML = '<span class="status"><span class="spin" aria-hidden="true"></span>Testing</span>';
    hold.forEach(b => b.setAttribute('aria-disabled', 'true'));
    try {
      const r = await api(`/api/${at}/test`, { setup_code: S.setup_code, ...pick(at === 'sonarr' ? SONARR : UNSHACKLE) });
      tested[at] = r.version ? `Connected · ${r.version.split('.').slice(0, 3).join('.')}`
        : `Connected · ${r.services} ${r.services === 1 ? 'service' : 'services'}`;
    } catch (e) {
      if (step === at) go(at, { [keyField()]: e.message });
      return false;
    }
    row.innerHTML = okLine(tested[at]);
    hold.forEach(b => b.removeAttribute('aria-disabled'));
    say(tested[at]);
    return true;
  }

  function submit(form, button) {
    Object.assign(S, values(form));
    if (step === 'code') {
      return busy(button, 'Checking', async () => {
        try {
          found = await api('/api/setup/found', { setup_code: S.setup_code });
        } catch (e) {
          return go('code', { setup_code: e.message });
        }
        for (const name of ['sonarr_url', 'sonarr_downloads', 'unshackle_url', 'unshackle_command']) S[name] ??= found[name];
        go('password');
      });
    }
    if (step === 'password') {
      const wrong = S.password.length < 8 ? { password: 'Use at least 8 characters' }
        : S.confirm !== S.password ? { confirm: 'Doesn’t match the password' } : null;
      return wrong ? go('password', wrong) : go('sonarr');
    }
    if (step === 'sonarr') {
      if (!S.sonarr_downloads.trim()) return go('sonarr', { sonarr_downloads: 'Enter the downloads folder as Sonarr sees it' });
      return (tested.sonarr ? Promise.resolve(true) : test(form)).then(ok => ok && step === 'sonarr' && go('unshackle'));
    }
    if (step === 'unshackle') {
      if (S.unshackle_mode === 'remote' && !ADDRESS.test(S.unshackle_url)) {
        return go('unshackle', { unshackle_url: 'Enter an address that starts with http:// or https://' });
      }
      return busy(button, 'Finishing Setup', async () => {
        try {
          await api('/api/setup', { setup_code: S.setup_code, password: S.password, ...pick(SONARR), ...pick(UNSHACKLE) });
        } catch (e) {
          return go('unshackle', { [keyField()]: e.message });
        }
        enter();
      });
    }
    if (step === 'restore') {
      if (S.password.length < 8) return go('restore', { password: 'Use at least 8 characters' });
      if (!S.backup) return go('restore', { backup: 'Choose a backup' });
      return busy(button, 'Restoring', async () => {
        const from = S.backup === 'file' ? { text: file.text } : { name: S.backup };
        try {
          restored = await api('/api/setup/restore', { setup_code: S.setup_code, password: S.password, passphrase: S.passphrase || '', ...from });
        } catch (e) {  // an encrypted backup asks for its passphrase: its field appears, with the server's words
          const asked = /passphrase/i.test(e.message);
          if (asked) S.passphrase ??= '';
          return go('restore', asked ? { passphrase: e.message } : { backup: e.message });
        }
        go('restored');
      });
    }
    enter();  // Restored: on to the app
  }

  function act(name, button, form) {
    Object.assign(S, values(form));
    if (name === 'back') go(BACK[step]);
    if (name === 'test') test(form);
    if (name === 'file') form.querySelector('[type="file"]').click();
    if (name === 'backups') {
      busy(button, 'Checking', async () => {
        try {
          backups = (await api('/api/setup/backups', { setup_code: S.setup_code })).saved;
        } catch (e) {
          return go('code', { setup_code: e.message });
        }
        S.backup ??= backups[0]?.name;
        go('restore');
      });
    }
  }

  // An edit takes back what was said of the old value: its field's error, and a passed test
  async function input(form, target) {
    if (target.type === 'file') {
      const picked = target.files[0];
      try {
        file = { name: picked.name, size: picked.size, text: await picked.text() };
        S.backup = 'file';
        return go('restore', {}, '[value="file"]');
      } catch {
        return go('restore', { backup: 'This file can’t be read' });
      }
    }
    Object.assign(S, values(form));
    form.querySelectorAll('[data-mode]').forEach(group => { group.hidden = group.dataset.mode !== S.unshackle_mode; });
    tested[step] = null;
    form.querySelector('[data-tested]')?.replaceChildren();
    if (target.getAttribute('aria-invalid')) {
      delete E[target.name];
      target.removeAttribute('aria-invalid');
      target.removeAttribute('aria-describedby');
      target.parentElement.querySelector('.fnote.bad')?.remove();
    }
  }

  go('code');
}

/* ---------- Start ---------- */
async function start() {
  try {
    const session = await api('/api/session');
    if (!session.configured) setUp(session.setup);
    else if (session.logged_in) enter();
    else signIn();
  } catch (e) {
    auth('DownStream', `${MARK}<h1 id="view-h">Can’t Reach DownStream</h1><p>${esc(e.message)}</p>${primary('Try Again')}`,
      { submit: () => location.reload() });
  }
}
start();
