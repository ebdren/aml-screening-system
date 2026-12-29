'use strict';
const S = { lang: 'ar', role: null, page: null, me: null, tab: 'open' };
try { S.lang = localStorage.getItem('aml_lang') || 'ar'; } catch (e) {}
const t = k => (T[k] || [k, k])[S.lang === 'ar' ? 0 : 1];
const $ = s => document.querySelector(s);
// Builds elements from text only, so names from files can never run as code.
function h(tag, a, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(a || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(9)) if (c != null && c !== false) e.append(c.nodeType ? c : String(c));
  return e;
}
const PATH = { clear: 'M3 8.5l3.2 3.2L13 5', match: 'M4 4l8 8M12 4l-8 8', possible: 'M8 3.5v5.5M8 12v.6', manual: 'M8 2.5a3 3 0 0 1 1.5 5.6c-1 .6-1.5 1-1.5 2M8 12.8v.4' };
function icon(k) {
  const n = 'http://www.w3.org/2000/svg', s = document.createElementNS(n, 'svg'), p = document.createElementNS(n, 'path');
  s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true');
  for (const [a, v] of Object.entries({ d: PATH[k], fill: 'none', stroke: 'currentColor', 'stroke-width': 2.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })) p.setAttribute(a, v);
  s.append(p); return s;
}
const pill = (k, txt) => h('span', { class: 'pill ' + (PATH[k] ? k : 'plain') }, PATH[k] && icon(k), txt || t(k));
const nm = s => h('bdi', {}, s || '');
const num = s => h('bdi', { class: 'n', dir: 'ltr' }, s ?? '');
const when = s => s ? num(new Date(s).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })) : '';
let timer;
function toast(m, bad) { const e = $('#toast'); e.textContent = m; e.className = 'on' + (bad ? ' bad' : ''); clearTimeout(timer); timer = setTimeout(() => e.className = '', 5000); }
async function api(path, body) {
  let r;
  try { r = await fetch('/api/' + path, body === undefined ? {} : { method: 'POST', headers: { 'content-type': 'application/json', 'x-aml': '1' }, body: JSON.stringify(body) }); }
  catch (e) { throw Error(t('x_net')); }
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && !d.error) { S.role = null; login(); throw Error(''); }
  if (!r.ok) throw Error(T['x_' + d.error] ? t('x_' + d.error) : t('x_unexpected'));
  return d;
}
const guard = f => async ev => { ev?.preventDefault?.(); const b = ev?.submitter || ev?.currentTarget; if (b?.disabled) return; if (b && 'disabled' in b) b.disabled = true;
  try { await f(ev); } catch (e) { if (e.message) toast(e.message, true); } finally { if (b && 'disabled' in b) b.disabled = false; } };
const lang = () => { $('#toast').className = ''; S.lang = S.lang === 'ar' ? 'en' : 'ar'; try { localStorage.setItem('aml_lang', S.lang); } catch (e) {} S.role ? render() : login(); };
const dir = () => { document.documentElement.lang = S.lang; document.documentElement.dir = S.lang === 'ar' ? 'rtl' : 'ltr'; };
const field = (label, input, hint) => h('label', {}, h('span', {}, label, hint && h('span', { class: 'mut sm' }, ' (' + hint + ')')), input);
const table = (heads, rows, empty) => rows.length ? h('div', { class: 'scroll' }, h('table', { class: 'list' }, h('thead', {}, h('tr', {}, heads.map(x => h('th', { scope: 'col' }, x)))), h('tbody', {}, rows.map(r => h('tr', {}, r.map((c, i) => h('td', { 'data-l': heads[i] || null }, h('div', {}, c)))))))) : h('p', { class: 'mut' }, empty || t('none'));
const head = (title, p, ...x) => h('div', { class: 'head' }, h('div', {}, h('h1', {}, title), p && h('p', { class: 'mut' }, p)), ...x);

async function login() {
  dir();
  const mode = await fetch('/api/mode').then(r => r.json()).catch(() => ({ password: true }));
  const enter = async (role, password) => { await api('login', { role, password }); S.role = role; S.page = null; await render(); };
  const go = role => guard(() => enter(role, ''));
  const who = h('select', {}, ['bd', 'officer'].map(k => h('option', { value: k }, t('who_' + k)))), pw = h('input', { type: 'password', autocomplete: 'current-password', dir: 'ltr' }), err = h('p', { class: 'err', role: 'alert' });
  const form = mode.password ? h('form', { class: 'gap', onsubmit: guard(async () => { err.textContent = ''; try { await enter(who.value, pw.value); } catch (e) { err.textContent = e.message; pw.select(); } }) }, field(t('as'), who), field(t('pw'), pw), err, h('div', { class: 'row flat' }, h('button', { class: 'btn pri' }, t('enter'))))
    : h('div', { class: 'row' }, h('button', { class: 'btn pri', type: 'button', onclick: go('bd') }, t('loginBd')), h('button', { class: 'btn', type: 'button', onclick: go('officer') }, t('loginOf')));
  $('#app').replaceChildren(h('div', { class: 'login' }, h('div', { class: 'card' }, h('div', { class: 'brand' }, h('h1', {}, t('title')), h('span', { class: 'demo' }, t('demo'))),
    h('p', { class: 'mut' }, t('loginP')), form, h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: lang }, t('lang'))))));
}

const NAV = { bd: ['new', 'mine', 'cust'], officer: ['queue', 'ban', 'lists', 'cust', 'mine', 'audit', 'err', 'demo'] };
async function render() {
  dir();
  S.me = await api('me'); S.role = S.me.role;
  if (!NAV[S.role].includes(S.page)) S.page = NAV[S.role][0];
  const me = S.me, count = { queue: me.open_cases, err: me.open_errors, ban: me.lifts };
  const body = await PAGES[S.page]();
  $('#app').replaceChildren(h('div', { class: 'shell' },
    h('aside', { class: 'side' }, h('div', { class: 'brand' }, h('img', { class: 'clogo', src: '/static/client_logo.png', width: 416, height: 61, alt: 'Arab African Investment Management' }), t('title'), h('span', { class: 'demo' }, t('demo'))),
      h('nav', {}, NAV[S.role].map(p => h('button', { 'aria-current': S.page === p ? 'page' : null, onclick: guard(async () => { S.page = p; S.banAdd = false; await render(); scrollTo(0, 0); }) }, t('n_' + p), count[p] ? h('span', { class: 'cnt' + (p === 'err' ? ' red' : '') }, count[p]) : null))),
      h('div', { class: 'foot' }, h('span', { class: 'mut sm' }, t('who_' + S.role)), h('button', { class: 'btn', onclick: lang }, t('lang')), h('button', { class: 'btn', onclick: guard(async () => { await api('logout', {}); S.role = null; login(); }) }, t('out')))),
    h('main', {}, me.broken && h('div', { class: 'bar alert', role: 'alert' }, t('brokenBar')), me.stale && h('div', { class: 'bar alert', role: 'alert' }, t('staleBar')),
      me.role === 'officer' && h('div', { class: 'bar' }, h('span', { class: 'mut' }, t('bar')), me.sources.filter(s => s.id !== 'manual').map(s => h('span', {}, s['label_' + S.lang], ' ', when(s.verified_at), s.file_date ? h('span', { class: 'mut' }, ' (', t('fileDate'), ' ', num(s.file_date), ')') : null))),
      body)));
}

const PAGES = {
  async new() {
    const f = {}, out = h('div', { 'aria-live': 'polite' }, h('div', { class: 'idle' }, t('idle'))), err = h('p', { class: 'err', role: 'alert' });
    const inp = (k, a) => f[k] = h('input', { autocomplete: 'off', ...a });
    f.kind = h('select', { onchange: () => { f.id_type.value = f.kind.value === 'company' ? 'register' : 'nid'; } }, ['person', 'company'].map(k => h('option', { value: k }, t(k))));
    f.id_type = h('select', {}, ['nid', 'passport', 'register'].map(k => h('option', { value: k }, t(k))));
    const form = h('form', { class: 'card', novalidate: true, onsubmit: guard(async () => {
      err.textContent = '';
      try {
        const r = await api('requests', { name: f.name.value, name_alt: f.alt.value, kind: f.kind.value, id_type: f.id_type.value, id_no: f.id_no.value });
        out.replaceChildren(h('div', { class: 'big ' + r.result }, h('h2', {}, icon(r.result), t(r.result)), h('p', {}, t('r_' + r.result)), h('dl', {}, h('dt', {}, t('name')), h('dd', {}, nm(r.name)), h('dt', {}, t('ref')), h('dd', {}, num(r.ref)), h('dt', {}, t('time')), h('dd', {}, when(r.at)))));
        if (innerWidth < 861) out.scrollIntoView({ block: 'center' });
      } catch (e) { err.textContent = e.message; }
    }) }, field(t('kind'), f.kind), field(t('name'), inp('name', { dir: 'auto', maxlength: 200 })), field(t('nameAlt'), inp('alt', { dir: 'auto', maxlength: 200 }), t('opt')),
      field(t('idType'), f.id_type), field(t('idNo'), inp('id_no', { dir: 'ltr', maxlength: 40 }), t('opt')), h('p', { class: 'mut sm' }, t('idHint')), err, h('button', { class: 'btn pri' }, t('check')));
    const ex = [['ex1', 'نورهان سامح فتحي الياقوتي', '28507149900001'], ['ex2', 'Mahmood Hasan Muhammad El Zahrawandi', ''], ['ex3', 'ماهر كريم عبدالله الزهراوندى', EXID], ['ex4', 'على حسن المجيد التكريتى', ''], ['ex5', 'شركه مصر نت للانترنت', '', 'company']];
    return [head(t('n_new'), t('newP')), h('div', { class: 'two' }, form, h('div', {}, out, h('div', { class: 'card', id: 'ex' }, h('h2', {}, t('examples')), h('div', { class: 'row' }, ex.map(([k, n, i, c]) => h('button', { class: 'btn', type: 'button', onclick: () => { f.kind.value = c || 'person'; f.id_type.value = c ? 'register' : 'nid'; f.name.value = n; f.alt.value = ''; f.id_no.value = i; err.textContent = ''; f.name.focus(); } }, t(k)))))))];
  },
  async mine() {
    const r = await api('requests');
    return [head(t('n_mine')), h('div', { class: 'card' }, table([t('ref'), t('name'), t('result'), t('final'), t('time')], r.map(x => [num(x.ref), nm(x.name), pill(x.result), x.waiting ? pill('', t('waiting')) : pill(x.final), when(x.at)])))];
  },
  async cust() {
    const d = await api('customers');
    const ti = s => s.split(' | ')[S.lang === 'ar' ? 0 : 1];
    return [head(t('n_cust'), t('custP')), h('div', { class: 'card' }, table([t('cust'), t('status'), t('deals')], d.customers.map(c => [[nm(S.lang === 'ar' ? c.name_ar : c.name_en), h('div', { class: 'mut sm' }, num(c.code))],
      c.flag ? pill(c.flag === 'hold' ? 'possible' : 'match', t('f_' + c.flag)) : pill('', t('f_')), c.deals.map(x => h('div', {}, ti(x.title), ': ', x.status === 'On Hold' ? h('b', {}, t('s_' + x.status)) : t('s_' + x.status)))]))),
      h('div', { class: 'card' }, h('h2', {}, t('notif')), h('p', { class: 'mut sm' }, t('notifP')), table([t('time'), t('subject'), t('detail')], d.notifications.map(n => [when(n.at), [t('m_' + n.kind), ' ', num(n.customer)], [t(n.team), S.lang === 'ar' ? '، ' : ', ', t(n.channel)]])))];
  },
  async queue() {
    const cs = await api('cases?status=' + S.tab), tab = k => h('button', { class: 'btn' + (S.tab === k ? ' pri' : ''), 'aria-pressed': String(S.tab === k), onclick: guard(async () => { S.tab = k; await render(); }) }, t(k));
    return [head(t('n_queue'), t('queueP'), h('div', { class: 'row' }, tab('open'), tab('closed'))), cs.length ? cs.map(caseCard) : h('div', { class: 'idle' }, t(S.tab === 'open' ? 'queueE' : 'none'))];
  },
  async lists() {
    const r = await api('lists'), k = S.me.keys, box = h('div', { 'aria-live': 'polite' }); if (S.fetched) box.append(S.fetched);
    const report = o => h('div', { class: 'msg ' + (o.ok ? 'clear' : 'match') }, h('b', {}, o.ok ? `${t('o_ok')}. ${t('recs')}: ${o.count}. ${t('added')}: ${o.added}. ${t('missing')}: ${o.missing}` : `${t('o_no')}. ${t('E_' + o.code)}`),
      o.steps && o.steps.length ? h('details', {}, h('summary', {}, t('stepsH')), o.steps.map(x => h('div', { class: 'sm', dir: 'auto' }, x))) : null);
    const get = p => guard(async () => { box.replaceChildren(h('div', { class: 'msg manual' }, t('working'))); try { S.fetched = report(await api(p, {})); } catch (e) { box.replaceChildren(); throw e; } await render(); });
    const file = h('input', { type: 'file', accept: '.xlsx', id: 'up', class: 'hide', onchange: guard(async () => { const f = file.files[0]; if (!f) return;
      const q = await fetch('/api/upload/eg', { method: 'POST', headers: { 'x-aml': '1' }, body: f }), o = await q.json(); if (!q.ok) throw Error(t('x_' + o.error)); S.fetched = report(o); await render(); }) });
    const key = (n, on) => h('span', { class: 'row' }, h('bdi', {}, n), pill(on ? 'clear' : '', t(on ? 'keyOn' : 'keyOff')));
    return [head(t('n_lists'), t('listsP')), h('div', { class: 'card' }, h('h2', {}, t('srcH')), h('div', { class: 'steps' },
      h('div', { class: 'step' }, h('b', {}, src('eg')), h('span', { class: 'mut sm' }, t('egP')), h('div', { class: 'row' }, key('Claude API', k.claude), key('Browser Use', k.browser_use)), h('div', { class: 'row' }, h('button', { class: 'btn pri', onclick: get('fetch/eg') }, t('egLive')), h('button', { class: 'btn', onclick: get('fetch/eg?mode=agent') }, t('egAgent')), h('button', { class: 'btn', onclick: () => file.click() }, t('egUp')), h('a', { href: S.me.eg_page, target: '_blank', rel: 'noopener noreferrer' }, t('visit')), file),
        h('div', { class: 'row' }, h('span', { class: 'row' }, h('bdi', {}, 'OpenSanctions'), pill(k.opensanctions ? 'clear' : '', t(k.opensanctions ? 'keyOn' : 'osOff'))), h('button', { class: 'btn', disabled: !k.opensanctions || null, onclick: get('fetch/eg?mode=os') }, t('osGet'))), h('span', { class: 'mut sm' }, t('osP'))),
      h('div', { class: 'step' }, h('b', {}, src('un')), h('span', { class: 'mut sm' }, t('unP')), h('button', { class: 'btn pri', onclick: get('fetch/un') }, t('unLive')))), box),
      h('div', { class: 'card' }, h('h2', {}, t('hist')), table([t('date'), t('src'), t('status'), t('recs'), t('added'), t('changed'), t('missing')], r.map(v => [when(v.at), src(v.source), [v.status === 'applied' ? pill('clear', t('applied')) : pill('match', t('rejected')), v.reason && h('div', { class: 'sm' }, t('E_' + v.reason))], num(v.count ?? ''), ...(v.status === 'applied' ? [num(v.added), num(v.changed), num(v.missing)] : ['', '', ''])])))];
  },
  async ban() {
    const f = {}, err = h('p', { class: 'err', role: 'alert' }), i = (k, a) => f[k] = h('input', { autocomplete: 'off', ...a });
    const banForm = h('form', { class: 'card', novalidate: true, onsubmit: guard(async () => { err.textContent = ''; try { const r = await api('bans', { name_ar: f.ar.value, name_en: f.en.value, id_no: f.id.value, reason: f.reason.value, reference: f.ref.value }); S.banAdd = false; await render(); toast(t('bannedOk') + r.held); } catch (e) { err.textContent = e.message; } }) },
      h('div', { class: 'cols' }, field(t('ar'), i('ar', { dir: 'rtl' })), field(t('en'), i('en', { dir: 'ltr' }), t('opt')), field(t('nid'), i('id', { dir: 'ltr' }), t('opt')), field(t('prosRef'), i('ref', { dir: 'ltr' }))), field(t('reason'), f.reason = h('textarea', { dir: 'auto' })), err, h('button', { class: 'btn red' }, t('addBan')));
    if (S.banAdd) {
      setTimeout(() => f.ar && f.ar.focus(), 0);
      return [head(t('addBan'), t('banP'), h('button', { class: 'btn', type: 'button', onclick: () => { S.banAdd = false; render(); } }, t('back'))), banForm];
    }
    const res = h('div'), q = h('input', { type: 'search', 'aria-label': t('search'), dir: 'auto' });
    const load = async (s = '') => { const d = await api('persons?q=' + encodeURIComponent(q.value) + '&status=' + s); return d; };
    const show = async () => { const d = await load(); res.replaceChildren(h('p', { class: 'mut sm' }, t('showing'), ' ', num(d.rows.length), ' ', t('of'), ' ', num(d.total)), ptable(d.rows)); };
    let deb; q.addEventListener('input', () => { clearTimeout(deb); deb = setTimeout(() => show().catch(e => toast(e.message, true)), 250); });
    const pend = (await api('persons?status=lift_proposed')).rows; await show();
    return [head(t('n_ban'), t('banP'), h('button', { class: 'btn red', type: 'button', onclick: () => { S.banAdd = true; render(); } }, t('newBan'))),
      pend.length ? h('div', { class: 'card' }, h('h2', {}, t('liftsH')), ptable(pend)) : null,
      h('div', { class: 'card' }, h('h2', {}, t('search')), q, res)];
  },
  async audit() {
    const d = await api('audit');
    return [head(t('n_audit'), t('auditP'), pill(d.intact ? 'clear' : 'match', t(d.intact ? 'intact' : 'tampered'))), h('div', { class: 'card' }, table([t('time'), t('by'), t('action'), t('subject'), t('detail')], d.rows.map(r => [when(r.at), t('who_' + r.actor), t('a_' + r.action), ['un', 'eg', 'local'].includes(r.subject) ? src(r.subject) : num(r.subject), auditDetail(r)])))];
  },
  async err() {
    const r = await api('errors');
    return [head(t('n_err'), t('errP')), r.length ? r.map(e => { const n = h('input', { 'aria-label': t('errNote'), placeholder: t('errNote') });
      return h('div', { class: 'card' }, h('div', { class: 'row' }, pill(e.status === 'open' ? 'match' : 'clear', t(e.status)), h('b', {}, t('E_' + e.code)), h('span', { class: 'mut sm' }, when(e.at))), h('p', { class: 'mut sm', dir: 'ltr' }, e.message),
        e.status === 'open' ? h('form', { class: 'row', onsubmit: guard(async () => { await api('errors/' + e.id, { decision: 'close', note: n.value }); await render(); }) }, h('div', { class: 'grow' }, n), h('button', { class: 'btn' }, t('close'))) : h('p', {}, e.note)); }) : h('div', { class: 'idle' }, t('errE'))];
  },
  async demo() {
    const out = h('div', { 'aria-live': 'polite' }); if (S.last) out.append(S.last);
    const run = n => guard(async () => { const o = await api('scenario/' + n, {}); const plain = !('count' in o) && o.ok;
      S.last = h('div', { class: 'msg ' + (o.ok ? 'clear' : 'match') }, plain ? t('o_done') : o.ok ? `${t('o_ok')}. ${t('added')}: ${o.added}. ${t('missing')}: ${o.missing}. ${t('o_held')}: ${o.held}` : `${t('o_no')}. ${t('E_' + o.code)}`); await render(); });
    const st = (k, n, label) => h('div', { class: 'step' }, h('b', {}, t(k)), h('span', { class: 'mut sm' }, t(k + 'p')), h('button', { class: 'btn', onclick: run(n) }, label || t('run')));
    return [head(t('n_demo'), t('demoP')), h('div', { class: 'card' }, h('div', { class: 'steps' }, st('d1', 'incomplete'), st('d2', 'good'), st('d3', 'broken'), S.me.stale ? st('d4', 'good', t('fix4')) : st('d4', 'stale'), S.me.broken ? st('d5', 'repair', t('repair')) : st('d5', 'break')), out),
      h('button', { class: 'btn', onclick: guard(async () => { if (!confirm(t('resetQ'))) return; await api('reset', {}); S.last = null; S.tab = 'open'; await render(); }) }, t('reset'))];
  }
};
const EXID = '28202089980598';
const src = s => { const x = (S.me.sources || []).find(y => y.id === s); return x ? x['label_' + S.lang] : s; };
function auditDetail(r) {
  const d = JSON.parse(r.detail), L = [];
  if (d.result) L.push(t(d.result)); if (d.decision) L.push(t(d.decision === 'confirm' ? 'match' : 'clear')); if (d.level) L.push(t(d.level));
  if (d.note) L.push(d.note); if (d.reason) L.push(d.reason); if (d.reference) L.push(d.reference); if (d.code) L.push(t('E_' + d.code));
  const rec = d.candidates || d.records; if (Array.isArray(rec) && rec.length) L.push(rec.slice(0, 4).join(', ')); else if (typeof d.records === 'number') L.push(`${t('recs')}: ${d.records}`);
  return L.map(x => h('div', {}, nm(x)));
}
function dobOf(s) { const n = s.id_no || ''; return s.id_type === 'nid' && n.length === 14 ? `${n[0] === '2' ? '19' : '20'}${n.slice(1, 3)}-${n.slice(3, 5)}-${n.slice(5, 7)}` : ''; }
function cmp(s, c) {
  const p = c.person, isAr = x => /[\u0600-\u06ff]/.test(x || ''), names = [s.name, s.name_alt], docs = JSON.parse(p.docs || '[]'), tr = (l, a, b, k) => h('tr', {}, h('th', { scope: 'row' }, l), h('td', { class: k }, a), h('td', { class: k }, b || h('span', { class: 'mut' }, t('notInList')))), nk = c.name_level === 'strong' ? 'same' : 'diff';
  const extra = ![p.name_ar, p.name_en].includes(c.matched);
  return h('div', { class: 'scroll' }, h('table', { class: 'cmp' }, h('thead', {}, h('tr', {}, h('th', {}, t('field')), h('th', { scope: 'col' }, t('cust')), h('th', { scope: 'col' }, t('listed')))), h('tbody', {},
    tr(t('ar'), nm(names.find(isAr)), nm(p.name_ar), names.find(isAr) && p.name_ar ? nk : ''), tr(t('en'), nm(names.find(x => x && !isAr(x))), nm(p.name_en), names.find(x => x && !isAr(x)) && p.name_en ? nk : ''),
    p.reference && tr(t('decisionNo'), '', nm(p.reference), ''), extra && tr(t('matched'), '', nm(c.matched), ''),
    tr(t('id'), num(s.id_no), [num(p.id_masked || docs.join(', ')), h('div', { class: 'sm' }, t('id_' + c.id))], { full: 'same', visible: 'same', dob: 'same', differ: 'diff' }[c.id] || ''),
    tr(t('dob'), dobOf(s) && [num(dobOf(s)), h('span', { class: 'mut sm' }, ' ', t('dobFromId'))], p.dob && num(p.dob), ''), tr(t('nat'), '', p.nationality, ''), tr(t('src'), num(s.ref), [src(p.source), ' ', num(p.list_no)], ''))));
}
function caseCard(c) {
  const why = c.why.startsWith('stale') ? 'stale' : c.why, note = h('textarea', { dir: 'auto', maxlength: 2000 }), err = h('p', { class: 'err', role: 'alert' }), [first, ...rest] = c.candidates;
  const act = d => guard(async () => { err.textContent = ''; try { await api('cases/' + c.id, { decision: d, note: note.value }); await render(); toast(t('decided')); } catch (e) { err.textContent = e.message; note.focus(); } });
  return h('section', { class: 'card' }, h('div', { class: 'head' }, h('div', { class: 'row' }, pill(c.level), h('h2', { class: 'flat' }, nm(c.subject.name))), h('span', { class: 'mut sm' }, t('k_' + c.kind), ' ', num(c.ref), ' ', when(c.at))),
    why && h('p', { class: 'msg manual' }, t('w_' + why)), first && cmp(c.subject, first),
    rest.length ? h('details', {}, h('summary', {}, t('more'), ' (', num(c.total - 1), ')'), rest.map(x => h('div', { class: 'gap' }, cmp(c.subject, x)))) : null,
    c.status === 'open' ? h('div', { class: 'gap' }, field(t('note'), note), err, h('div', { class: 'row' }, h('button', { class: 'btn red', onclick: act('confirm') }, t('confirm')), h('button', { class: 'btn', onclick: act('clear') }, t('doClear'))))
      : h('p', { class: 'msg plain' }, pill(c.decision === 'confirm' ? 'match' : 'clear'), ' ', nm(c.note), ' ', h('span', { class: 'sm' }, t('by'), ' ', t('who_' + c.decided_by), ' ', when(c.decided_at))));
}
function ptable(rows) {
  return table([t('name'), t('src'), t('status'), ''], rows.map(p => {
    const box = h('div'), can = p.status === 'lift_proposed' || (p.source === 'manual' && p.status === 'active');
    const hist = guard(async () => { if (box.firstChild) return box.replaceChildren(); const r = await api(`persons/${p.id}/history`); box.replaceChildren(...r.map(x => h('div', { class: 'sm' }, when(x.at), ' ', t('h_' + x.action), ' ', nm(x.detail), ' ', h('span', { class: 'mut' }, t('by'), ' ', t('who_' + x.actor))))); });
    const n = h('input', { placeholder: t('liftNote'), 'aria-label': t('liftNote') }), go = a => guard(async () => { await api(`persons/${p.id}/lift`, { approve: a, note: n.value }); await render(); toast(t('decided')); });
    return [[nm(p.name_ar || p.name_en), p.name_ar && h('div', { class: 'mut sm' }, nm(p.name_en)), box], [src(p.source), h('div', { class: 'mut sm' }, num(p.list_no))], pill({ active: 'match', lift_proposed: 'possible', lifted: '' }[p.status], t('p_' + p.status)),
      [h('button', { class: 'btn', onclick: hist }, t('history')), can && h('div', { class: 'lift' }, n, h('div', { class: 'row' }, h('button', { class: 'btn', onclick: go(true) }, t('lift')), p.status === 'lift_proposed' && h('button', { class: 'btn', onclick: go(false) }, t('keep'))))]];
  }));
}
fetch('/api/me').then(r => r.ok ? render() : login()).catch(login);
