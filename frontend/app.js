'use strict';
{
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 無痕模式 */ } },
};
const RANK = { viewer: 0, manager: 1, admin: 2 };
const ROLE_NAME = { admin: '管理員', manager: '工地主管', viewer: '唯讀' };
const LV = { h: '高', m: '中', l: '低' };
const OBJ = { excavator: '怪手', truck: '卡車', mixer: '預拌車', forklift: '堆高機', crane_load: '吊物', lift: '高空工作車', rebar: '鋼筋', formwork: '模板', fire: '火焰', smoke: '煙霧' };
const COL = { ok: '#3fcf7f', bad: '#ff3b2f', unk: '#e8e8e8', mat: '#ffc61a', eq: '#7aa7ff' };
const VW = 1000, VH = 562.5;

let token = LS.get('sd_token', '');
let me = null, D = null, cur = 0, mode = LS.get('sd_mode', 'auto'), ws = null, lastKey = '', camsAdmin = [];
let loading = false, pending = false;
const can = r => me && RANK[me.role] >= RANK[r];
const hm = iso => { const d = new Date(iso); return d.toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit', hour12: false }); };
const fmt = (v, d = 1) => v == null ? '—' : (+v).toFixed(d).replace(/\.0$/, '');

async function api(path, opt = {}) {
  const r = await fetch(path, { ...opt, headers: { 'Content-Type': 'application/json', ...(opt.headers || {}), Authorization: 'Bearer ' + token } });
  if (r.status === 401) { showLogin(); throw new Error('請重新登入'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : (j.detail ? '輸入資料有誤' : 'HTTP ' + r.status));
  return j;
}

function toast(title, body, lv = 'h') {
  const t = document.createElement('div');
  t.className = 'toast';
  if (lv !== 'h') t.style.borderLeftColor = lv === 'ok' ? 'var(--grn)' : 'var(--acc)';
  const b = document.createElement('b'); b.textContent = title; if (lv !== 'h') b.style.color = 'var(--ink)';
  t.append(b, body);
  $('toasts').prepend(t);
  setTimeout(() => t.remove(), lv === 'h' ? 15000 : 5000);
}

/* ---------- 登入 ---------- */
function showLogin() {
  token = ''; LS.set('sd_token', '');
  if (ws) { ws.onclose = null; ws.close(); ws = null; }
  $('login').hidden = false; $('lu').focus();
}
$('loginForm').addEventListener('submit', async e => {
  e.preventDefault(); $('loginErr').textContent = '';
  try {
    const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: $('lu').value.trim(), password: $('lp').value }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || '登入失敗');
    token = j.token; LS.set('sd_token', token); $('lp').value = ''; $('login').hidden = true;
    start();
  } catch (err) { $('loginErr').textContent = err.message; }
});
$('logoutBtn').addEventListener('click', showLogin);

/* ---------- 資料載入與即時連線 ---------- */
async function load() {
  if (loading) { pending = true; return; }
  loading = true;
  try { D = await api('/api/dashboard'); render(); }
  catch (e) { if (e.message !== '請重新登入') console.error(e); }
  finally { loading = false; if (pending) { pending = false; setTimeout(load, 300); } }
}
function connect() {
  if (!token) return;
  const u = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws?token=' + encodeURIComponent(token);
  ws = new WebSocket(u);
  ws.onopen = () => { $('conn').textContent = '即時連線中'; $('conn').classList.remove('off'); load(); };
  ws.onmessage = ev => {
    let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.type === 'risk') {
      const where = m.where + '：' + m.detail;
      if (m.level === 'h' || m.level === 'm') toast(`${LV[m.level]}風險 · ${m.title}`, where, m.level);
      if (m.level === 'h' && 'Notification' in window && Notification.permission === 'granted') {
        try { new Notification(`高風險：${m.title}`, { body: where, tag: 'risk-' + m.id, icon: 'icon-192.png' }); } catch (e) { /* 部分手機需透過 Service Worker */ }
        navigator.vibrate?.([200, 100, 200]);
      }
    }
    load();
  };
  ws.onclose = () => { $('conn').textContent = '重新連線中…'; $('conn').classList.add('off'); ws = null; setTimeout(connect, 3000); };
}
setInterval(() => { if (token && !ws) load(); }, 30000);

async function start() {
  try { me = await api('/api/me'); } catch (e) { return; }
  $('who').textContent = `${me.display_name || me.username}（${ROLE_NAME[me.role]}）`;
  $('usersBtn').hidden = !can('admin');
  $('camAdmin').hidden = !can('admin'); $('camViewer').hidden = can('admin');
  if (can('admin')) loadCams();
  await load();
  connect();
}

/* ---------- 畫面 ---------- */
function render() {
  const pg = D.progress || {}, open = D.risks, hi = open.filter(r => r.level === 'h').length;
  const p1 = pg.gap == null ? '尚未建立進度資料' : pg.gap < 0 ? `進度落後計畫 ${fmt(-pg.gap)}%` : pg.gap > 0 ? `進度超前計畫 ${fmt(pg.gap)}%` : '進度符合計畫';
  const p2 = hi ? `${hi} 項高風險待處置` : open.length ? `${open.length} 項風險處理中` : '目前沒有待處置風險';
  $('finding').textContent = p1 + '，' + p2;
  document.title = (hi ? `(${hi}) ` : '') + '工地即時資訊儀表板';
  $('siteName').textContent = D.site.name + (D.site.address ? '（' + D.site.address + '）' : '');
  $('siteMonth').textContent = pg.elapsed != null ? `第 ${Math.min(D.site.months, Math.floor(pg.elapsed) + 1)} / ${D.site.months} 月` : `共 ${D.site.months} 月`;
  const w = D.weather;
  $('weather').textContent = w ? `${w.desc || ''} ${fmt(w.temp)}°C　陣風 ${fmt(w.wind)} m/s` : '—';
  $('metAt').textContent = D.metrics_at ? '門禁 / IoT 更新 ' + hm(D.metrics_at) : '尚未收到門禁 / IoT 數據';
  kpis(pg); layout(); updateCams(); drawS(); risks(); lists();
}

function kpis(pg) {
  const P = D.people;
  const n = P.gate ?? P.camera;
  $('kW').innerHTML = `${n ?? '—'}<small>人</small>`;
  $('kWd').innerHTML = `<span class="up">門禁 ${P.gate ?? '—'}</span>　<span>影像 ${P.camera}</span>`;
  $('kH').innerHTML = P.helmet_rate == null ? '—' : `${fmt(P.helmet_rate)}<small>%</small>`;
  const bad = D.cameras.filter(c => c.no_helmet > 0).map(c => c.code);
  $('kHd').className = 'd ' + (P.no_helmet ? 'dn' : 'up');
  $('kHd').innerHTML = P.no_helmet ? `<span>${P.no_helmet} 人未配戴</span> · ${esc(bad.join('、'))}` : (P.camera ? '全員配戴' : '目前畫面無人員');
  const et = D.equipment.length;
  $('kE').innerHTML = `${D.equipment_running}<small>/ ${et} 台</small>`;
  $('kEm').style.width = et ? D.equipment_running / et * 100 + '%' : '0';
  const c = D.concrete;
  $('kC').innerHTML = c ? `${fmt(c.done, 0)}<small>/ ${fmt(c.plan, 0)} m³</small>` : '—';
  $('kCm').style.width = c && c.plan ? Math.min(100, c.done / c.plan * 100) + '%' : '0';
  $('kA').innerHTML = pg.actual == null ? '—' : `${fmt(pg.actual)}<small>%</small>`;
  $('kAd').className = 'd ' + (pg.gap < 0 ? 'dn' : 'up');
  $('kAd').innerHTML = pg.actual == null ? '' : `<span>計畫 ${fmt(pg.plan_now)}%</span> · <span>${pg.gap >= 0 ? '+' : '−'}${fmt(Math.abs(pg.gap))}%</span>`;
  const s = D.site.safe_days;
  $('kS').innerHTML = s == null ? '—' : `${s}<small>天</small>`;
  $('kSd').textContent = `今日已處置風險 ${D.resolved_today.length} 件`;
  $('kSd').className = 'd up';
}

/* ---------- 監視器 ---------- */
const devOf = w => w < 600 ? '手機' : w < 1000 ? '平板' : w < 1600 ? '桌機' : '大螢幕';
function effMode() {
  const n = D.cameras.length;
  if (n <= 1) return 'single';
  if (mode !== 'auto') return mode;
  const w = innerWidth;
  return (w >= 1600 || (n >= 9 && w >= 1000)) ? 'grid' : 'focus';
}
const colsFor = () => { const w = innerWidth; return Math.min(Math.ceil(Math.sqrt(D.cameras.length)), w < 600 ? 2 : w < 1000 ? 3 : w < 1600 ? 4 : 5); };

function camShell(c) {
  return `<div class="cam" data-cid="${c.id}"><img alt=""><svg class="ov" viewBox="0 0 ${VW} ${VH}" preserveAspectRatio="none"></svg><div class="empty"></div><div class="osd"><span class="rec"></span>${esc(c.code)} ${esc(c.name)}</div></div>`;
}
function layout() {
  const cams = D.cameras;
  if (cur >= cams.length) cur = 0;
  const m = effMode(), cols = colsFor();
  const key = m + cols + cams.map(c => c.id + c.name + c.ai_enabled).join('|');
  const mn = { single: '單畫面', focus: '主畫面＋縮圖', grid: cols + ' 欄宮格' }[m];
  $('lay').textContent = `${devOf(innerWidth)} · ${mn} · ${cams.length} 路`;
  if (key === lastKey) return;
  lastKey = key;
  $('single').hidden = m === 'grid'; $('thumbs').hidden = m !== 'focus'; $('wall').hidden = m !== 'grid';
  if (!cams.length) { $('main').innerHTML = '<div class="empty">尚未設定監視器，請由「鏡頭設定」新增</div>'; $('thumbs').innerHTML = ''; $('wall').innerHTML = ''; return; }
  $('main').innerHTML = m === 'grid' ? '' : camShell(cams[cur]).replace(/^<div class="cam"[^>]*>|<\/div>$/g, '');
  $('main').dataset.cid = cams[cur].id;
  $('thumbs').innerHTML = m === 'focus' ? cams.map(c => `<button aria-label="${esc(c.code + ' ' + c.name)}">${camShell(c)}<span>${esc(c.code)}</span></button>`).join('') : '';
  if (m === 'grid') {
    $('wall').style.gridTemplateColumns = `repeat(${cols},minmax(0,1fr))`;
    $('wall').innerHTML = cams.map(c => `<button aria-label="${esc(c.code + ' ' + c.name)}">${camShell(c)}<span class="alert" hidden>風險</span></button>`).join('');
  }
  for (const box of [$('thumbs'), $('wall')]) [...box.children].forEach((b, i) => b.addEventListener('click', () => sel(i)));
}
function sel(i) { cur = i; lastKey = ''; layout(); updateCams(); }

function overlay(c, small) {
  let s = '';
  const R = b => [b[0] * VW, b[1] * VH, b[2] * VW, b[3] * VH].map(v => v.toFixed(1));
  for (const z of c.zones || []) {
    const [x, y, w, h] = R(z.box);
    s += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#ff3b2f" fill-opacity=".15" stroke="#ff3b2f" stroke-width="2" stroke-dasharray="10 6"/>`;
    if (!small) s += `<text x="${+x + 6}" y="${+y + 22}" font-size="18" font-weight="700" fill="#fff" stroke="#000" stroke-width="3" paint-order="stroke">${esc(z.name)}</text>`;
  }
  for (const o of c.objects || []) {
    let t, l;
    if (o.cls === 'person') { t = o.helmet === true ? 'ok' : o.helmet === false ? 'bad' : 'unk'; l = o.helmet === true ? '人員·安全帽' : o.helmet === false ? '未戴安全帽' : '人員'; }
    else { t = ['rebar', 'formwork'].includes(o.cls) ? 'mat' : ['fire', 'smoke'].includes(o.cls) ? 'bad' : 'eq'; l = (OBJ[o.cls] || o.cls) + (o.label && o.label !== OBJ[o.cls] ? '·' + o.label : ''); }
    const [x, y, w, h] = R(o.box);
    s += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none" stroke="${COL[t]}" stroke-width="${small ? 5 : 3}"/>`;
    if (!small) s += `<rect x="${x}" y="${Math.max(0, y - 24)}" width="${l.length * 18 + 10}" height="24" fill="${COL[t]}"/><text x="${+x + 5}" y="${Math.max(0, y - 24) + 18}" font-size="17" font-weight="700" fill="#111">${esc(l)}</text>`;
  }
  return s;
}
function updateCams() {
  const map = Object.fromEntries(D.cameras.map(c => [c.id, c]));
  const t = Date.now();
  for (const el of document.querySelectorAll('[data-cid]')) {
    const c = map[el.dataset.cid];
    if (!c || !el.querySelector('.ov')) continue;
    const small = el.id !== 'main' && !(el.closest('#wall') && colsFor() < 3);
    el.querySelector('.ov').innerHTML = overlay(c, small);
    el.classList.toggle('offline', !c.online);
    const em = el.querySelector('.empty');
    em.textContent = c.online ? '' : c.last_seen ? `離線（最後回報 ${hm(c.last_seen)}）` : '尚未收到畫面';
    em.hidden = c.online;
    const al = el.parentElement.querySelector('.alert');
    if (al) al.hidden = !D.risks.some(r => r.camera_id === c.id && r.level === 'h');
    if (c.last_seen) {
      const img = el.querySelector('img'), src = `/api/cameras/${c.id}/snapshot?token=${encodeURIComponent(token)}&t=${t}`;
      const pre = new Image(); pre.onload = () => { img.src = src; }; pre.src = src;
    }
  }
  for (const box of [$('thumbs'), $('wall')]) [...box.children].forEach((b, k) => b.setAttribute('aria-pressed', k === cur));
  const c = D.cameras[cur];
  if (!c) { $('act').textContent = ''; $('tags').innerHTML = ''; $('conf').textContent = ''; return; }
  const name = `（${c.code} ${c.name}）`;
  $('act').textContent = !c.ai_enabled ? 'AI 判識已關閉' + name : !c.online ? '畫面離線' + name : '目前施工狀態：' + (c.activity || '判讀中') + name;
  const cnt = {};
  for (const o of c.objects) { const k = o.cls === 'person' ? '人員' : (OBJ[o.cls] || o.cls); cnt[k] = (cnt[k] || 0) + 1; }
  $('tags').innerHTML = Object.entries(cnt).map(([k, v]) => `<span class="tag">${esc(k)} ${v}</span>`).join('') +
    (c.no_helmet ? `<span class="tag" style="border-color:var(--red);color:var(--red)">未戴安全帽 ${c.no_helmet}</span>` : '');
  $('conf').textContent = c.online && c.ai_enabled ? (c.activity_conf ? Math.round(c.activity_conf * 100) + '%' : c.persons + ' 人') : '';
}

/* ---------- S 曲線 ---------- */
const sc = $('scurve');
function drawS() {
  if (!D) return;
  const pg = D.progress, pts = pg.points || [];
  if (!pts.length) { sc.innerHTML = '<p class="emptyMsg">尚未匯入進度計畫（PUT /api/progress）。</p>'; $('sTitle').textContent = '進度 S 曲線'; return; }
  const dl = pg.delay_days;
  $('sTitle').textContent = dl == null ? '進度 S 曲線' : dl > 0 ? `進度 S 曲線：預測完工延後約 ${dl} 天` : dl < 0 ? `進度 S 曲線：預測提前 ${-dl} 天完工` : '進度 S 曲線：預測如期完工';
  const W = sc.clientWidth, H = sc.clientHeight, L = 40, Rm = W < 520 ? 14 : 24, T = 14, B = 30;
  const N = pts.length, tmax = Math.max(N, ...(pg.forecast || []).map(p => p[0]));
  const X = t => L + t / tmax * (W - L - Rm), Y = v => T + (1 - v / 100) * (H - T - B);
  const path = a => a.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
  let s = '';
  for (const v of [0, 25, 50, 75, 100]) s += `<path d="M${L} ${Y(v)}H${W - Rm}" stroke="var(--line)"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v}%</text>`;
  const step = W < 520 ? 6 : W < 800 ? 4 : 3;
  for (let k = 0; k < N; k += step) s += `<text x="${X(k + 0.5)}" y="${H - 8}" text-anchor="middle">${esc(W < 520 ? pts[k].month.slice(5) + '月' : pts[k].month.slice(2).replace('-', '/'))}</text>`;
  const plan = [[0, 0], ...pts.map((p, i) => [i + 1, p.plan])];
  s += `<path d="${path(plan)}" fill="none" stroke="var(--mut)" stroke-width="2" stroke-dasharray="6 5"/>`;
  if (pg.elapsed != null) s += `<path d="M${X(pg.elapsed)} ${T}V${H - B}" stroke="var(--mut)" stroke-dasharray="3 4"/><text x="${X(pg.elapsed) + 5}" y="${T + 12}">今天</text>`;
  if (pg.forecast && pg.forecast.length) s += `<path d="${path(pg.forecast)}" fill="none" stroke="var(--acc)" stroke-width="3"/>`;
  const act = [[0, 0]];
  pts.forEach((p, i) => { if (p.actual != null) act.push([Math.min(i + 1, pg.elapsed ?? i + 1), p.actual]); });
  if (act.length > 1) {
    const [lt, lv] = act[act.length - 1];
    s += `<path d="${path(act)}L${X(lt)} ${Y(0)}L${X(0)} ${Y(0)}Z" fill="var(--ink)" opacity=".08"/><path d="${path(act)}" fill="none" stroke="var(--ink)" stroke-width="3"/><circle cx="${X(lt)}" cy="${Y(lv)}" r="5" fill="var(--ink)"/>`;
    s += `<text x="${X(lt) + 8}" y="${Y(lv) + 18}" style="fill:var(--ink);font-weight:700">實際 ${fmt(lv)}%</text>`;
    if (pg.plan_now != null) s += `<text x="${X(lt) - 8}" y="${Y(pg.plan_now) - 8}" text-anchor="end">計畫 ${fmt(pg.plan_now)}%</text>`;
  }
  if (pg.forecast_end && W >= 520) s += `<text x="${W - Rm}" y="${Y(100) + 34}" text-anchor="end" style="fill:var(--acc);font-weight:700">預測完工 ${esc(pg.forecast_end.replaceAll('-', '/'))}</text>`;
  sc.innerHTML = `<svg>${s}</svg>`;
}
new ResizeObserver(drawS).observe(sc);

/* ---------- 風險 ---------- */
function riskCard(r, done) {
  const meta = `${esc(r.camera || '全區')} · ${hm(r.created_at)}${r.hits > 1 ? ` · 累計 ${r.hits} 次` : ''} · ${esc(r.detail)}`;
  const act = !can('manager') ? '' : done
    ? `<div class="act"><span class="w">${esc(r.resolved_by)} ${r.resolved_at ? hm(r.resolved_at) : ''}${r.note ? '：' + esc(r.note) : ''}</span><button class="btn o" data-id="${r.id}" data-s="open">重新開啟</button></div>`
    : `<div class="act"><input id="note${r.id}" placeholder="處置說明（選填）" aria-label="處置說明"><button class="btn" data-id="${r.id}" data-s="resolved">標記已處置</button></div>`;
  return `<div class="rk ${r.level === 'h' ? '' : r.level} ${done ? 'done' : ''}"><div class="t"><span>${done ? '✓ ' : ''}${esc(r.title)}</span><span class="tag">${LV[r.level]}風險</span></div><div class="w">${meta}</div><div class="fix"><b>處置：</b>${esc(r.fix)}</div><div class="w">負責：${esc(r.owner)}</div>${act}</div>`;
}
function risks() {
  const typing = document.activeElement && document.activeElement.id.startsWith('note');
  if (typing) return; // 正在輸入處置說明時不重繪
  $('openN').textContent = `未結 ${D.risks.length} 件`;
  $('risks').innerHTML = D.risks.length ? D.risks.map(r => riskCard(r, false)).join('') : '<p class="emptyMsg">目前沒有待處置的風險。</p>';
  $('doneSum').textContent = `今日已處置（${D.resolved_today.length}）`;
  $('doneList').innerHTML = D.resolved_today.map(r => riskCard(r, true)).join('') || '<p class="emptyMsg">今天尚無已處置紀錄。</p>';
}
document.addEventListener('click', async e => {
  const b = e.target.closest('button[data-s]');
  if (!b) return;
  b.disabled = true;
  try {
    const note = $('note' + b.dataset.id)?.value || '';
    await api('/api/risks/' + b.dataset.id, { method: 'PATCH', body: JSON.stringify({ status: b.dataset.s, note }) });
    document.activeElement?.blur(); await load();
  } catch (err) { toast('操作失敗', err.message, 'm'); b.disabled = false; }
});

/* ---------- 列表 ---------- */
function rows(id, a, mx, empty) {
  $(id).innerHTML = a.length ? a.map(([l, v, cls, txt]) => `<div class="row"><span>${esc(l)}</span><div class="bar"><i class="${cls || ''}" style="width:${mx ? Math.min(100, Math.max(0, v) / mx * 100) : 0}%"></i></div><span class="v">${esc(txt ?? v)}</span></div>`).join('') : `<p class="emptyMsg">${empty}</p>`;
}
function lists() {
  const tr = Object.entries(D.trades);
  rows('trades', tr.map(([k, v]) => [k, v]), Math.max(1, ...tr.map(t => t[1])), '尚無門禁工種資料');
  rows('equip', D.equipment.map(e => [e.name, e.util || 0, e.status === 'running' ? 'g' : e.status === 'stopped' ? 'r' : '', (e.util || 0) + (e.status === 'stopped' ? ' 停' : '')]), 100, '尚無機具資料');
  rows('mats', D.materials.map(m => [m.name, m.days ?? 0, m.days == null ? '' : m.days < 3 ? 'r' : m.days >= 7 ? 'g' : '', m.days ?? '—']), 14, '尚無材料資料');
  rows('byCam', D.risk_by_camera.map(c => [c.camera, c.count, c.count >= 5 ? 'r' : '', c.count]), Math.max(5, ...D.risk_by_camera.map(c => c.count)), '尚無鏡頭');
  const lc = { bad: 'var(--red)', warn: 'var(--acc)', ok: 'var(--grn)', info: 'var(--blu)' };
  $('log').innerHTML = D.events.map(e => `<li><time>${hm(e.ts)}</time><span><i class="dot" style="background:${lc[e.level] || lc.info}"></i>${esc(e.message)}</span></li>`).join('') || '<li class="emptyMsg">尚無事件</li>';
}

/* ---------- 鏡頭設定（管理員） ---------- */
async function loadCams() {
  camsAdmin = await api('/api/cameras');
  $('camT').innerHTML = camsAdmin.map(c => `<tr data-id="${c.id}"><td>${esc(c.code)}</td><td><input type="text" id="cn${c.id}" data-k="name" value="${esc(c.name)}" aria-label="${esc(c.code)} 名稱"></td><td><input type="text" id="cu${c.id}" data-k="rtsp_url" value="${esc(c.rtsp_url)}" placeholder="rtsp://帳號:密碼@IP:554/..." aria-label="${esc(c.code)} 串流位址"></td><td><input type="checkbox" id="ca${c.id}" data-k="ai_enabled" ${c.ai_enabled ? 'checked' : ''} aria-label="${esc(c.code)} AI 判識"></td><td><input type="checkbox" id="ce${c.id}" data-k="enabled" ${c.enabled ? 'checked' : ''} aria-label="${esc(c.code)} 啟用"></td><td><button class="btn o" data-del="${c.id}">移除</button></td></tr>`).join('');
  const site = await api('/api/site');
  $('camInfo').textContent = `已設定 ${camsAdmin.length} / ${site.max_cameras} 路；修改後自動儲存，邊緣主機 30 秒內套用。`;
  $('addCam').disabled = camsAdmin.length >= site.max_cameras;
}
$('camT').addEventListener('change', async e => {
  const t = e.target, id = t.closest('tr')?.dataset.id;
  if (!t.dataset.k || !id) return;
  try {
    await api('/api/cameras/' + id, { method: 'PUT', body: JSON.stringify({ [t.dataset.k]: t.type === 'checkbox' ? t.checked : t.value.trim() }) });
    toast('已儲存', `${t.closest('tr').cells[0].textContent} 設定已更新`, 'ok'); lastKey = ''; load();
  } catch (err) { toast('儲存失敗', err.message, 'm'); }
});
$('camT').addEventListener('click', async e => {
  const b = e.target.closest('[data-del]');
  if (!b || !confirm('確定移除這支鏡頭？歷史判識資料會一併刪除。')) return;
  try { await api('/api/cameras/' + b.dataset.del, { method: 'DELETE' }); await loadCams(); lastKey = ''; load(); }
  catch (err) { toast('移除失敗', err.message, 'm'); }
});
$('addCam').addEventListener('click', async () => {
  try { await api('/api/cameras', { method: 'POST', body: '{}' }); await loadCams(); lastKey = ''; load(); }
  catch (err) { toast('新增失敗', err.message, 'm'); }
});
$('mode').value = mode;
$('mode').addEventListener('change', e => { mode = e.target.value; LS.set('sd_mode', mode); lastKey = ''; if (D) { layout(); updateCams(); } });
$('setBtn').addEventListener('click', () => { const p = $('setp'), o = p.hidden; p.hidden = !o; $('setBtn').setAttribute('aria-expanded', o); });
$('fsBtn').addEventListener('click', () => {
  const q = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.();
  q?.catch?.(() => toast('無法全螢幕', '此瀏覽器不支援全螢幕', 'm'));
});
let rsT;
addEventListener('resize', () => { clearTimeout(rsT); rsT = setTimeout(() => { if (D) { layout(); updateCams(); } }, 150); });

/* ---------- 對話框：施工日誌、帳號管理 ---------- */
const dlg = $('dlg');
$('dlgX').addEventListener('click', () => dlg.close());
function openDlg(title, html) { $('dlgT').textContent = title; $('dlgB').innerHTML = html; if (!dlg.open) dlg.showModal(); }
async function report(day) {
  try {
    const r = await api('/api/reports/daily' + (day ? '?day=' + day : ''));
    openDlg('施工日誌草稿', `<div class="srow"><label for="rd">日期</label><input type="date" id="rd" value="${esc(r.date)}" style="width:auto"><button class="btn" id="cp">複製全文</button></div><pre id="rt"></pre>`);
    $('rt').textContent = r.text;
    $('rd').addEventListener('change', e => report(e.target.value));
    $('cp').addEventListener('click', async () => { try { await navigator.clipboard.writeText(r.text); $('cp').textContent = '已複製'; } catch (e) { $('cp').textContent = '請手動選取複製'; } });
  } catch (err) { toast('無法產生日誌', err.message, 'm'); }
}
$('reportBtn').addEventListener('click', () => report());
async function users() {
  const list = await api('/api/users');
  const opt = r => Object.entries(ROLE_NAME).map(([k, v]) => `<option value="${k}" ${k === r ? 'selected' : ''}>${v}</option>`).join('');
  openDlg('帳號管理', `<div class="scroll"><table class="stack"><thead><tr><th>帳號</th><th>名稱</th><th>角色</th><th>啟用</th></tr></thead><tbody>${list.map(u => `<tr data-uid="${u.id}"><td>${esc(u.username)}</td><td>${esc(u.display_name)}</td><td><select data-k="role" aria-label="角色">${opt(u.role)}</select></td><td><input type="checkbox" data-k="active" ${u.active ? 'checked' : ''} ${u.id === me.id ? 'disabled' : ''} aria-label="啟用"></td></tr>`).join('')}</tbody></table></div>
  <form id="uf"><div><label for="nu">帳號</label><input id="nu" required minlength="2"></div><div><label for="nd">名稱</label><input id="nd"></div><div><label for="nr">角色</label><select id="nr">${opt('viewer')}</select></div><div><label for="np">密碼（至少 8 碼）</label><input id="np" type="password" required minlength="8" autocomplete="new-password"></div><button class="btn">新增帳號</button></form>
  <p class="small">管理員：系統與鏡頭設定；工地主管：處置風險、更新進度；唯讀：業主、監造、分包商。</p>`);
  $('dlgB').querySelector('tbody').addEventListener('change', async e => {
    const t = e.target, id = t.closest('tr').dataset.uid;
    try { await api('/api/users/' + id, { method: 'PATCH', body: JSON.stringify({ [t.dataset.k]: t.type === 'checkbox' ? t.checked : t.value }) }); toast('已更新', '帳號設定已儲存', 'ok'); }
    catch (err) { toast('更新失敗', err.message, 'm'); }
  });
  $('uf').addEventListener('submit', async e => {
    e.preventDefault();
    try { await api('/api/users', { method: 'POST', body: JSON.stringify({ username: $('nu').value.trim(), display_name: $('nd').value.trim(), role: $('nr').value, password: $('np').value }) }); users(); }
    catch (err) { toast('新增失敗', err.message, 'm'); }
  });
}
$('usersBtn').addEventListener('click', () => users().catch(err => toast('無法讀取帳號', err.message, 'm')));
if (!('Notification' in window)) $('notifBtn').hidden = true;
else if (Notification.permission === 'granted') $('notifBtn').textContent = '通知已開啟';
$('notifBtn').addEventListener('click', async () => {
  const p = await Notification.requestPermission();
  $('notifBtn').textContent = p === 'granted' ? '通知已開啟' : '通知被封鎖';
});

/* ---------- 時鐘、PWA、啟動 ---------- */
function tick() {
  const d = new Date();
  $('clk').textContent = d.toLocaleTimeString('zh-TW', { hour12: false });
  $('dt').textContent = d.toLocaleDateString('zh-TW', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'long' });
}
tick(); setInterval(tick, 1000);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
if (token) start(); else showLogin();
}
