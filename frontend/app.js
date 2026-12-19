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
const nf = v => v == null ? '—' : (+v).toLocaleString('zh-TW', { maximumFractionDigits: 2 });

let cachedAt = '';  // 儀表板資料來自離線快取時，記錄當時取得的時間
async function api(path, opt = {}) {
  const r = await fetch(path, { ...opt, headers: { 'Content-Type': 'application/json', ...(opt.headers || {}), Authorization: 'Bearer ' + token } });
  if (path === '/api/dashboard') cachedAt = r.headers.get('X-SD-Cached') || '';  // 只有 Service Worker 的離線備份帶這個標頭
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
  if (typeof stopLive === 'function') stopLive();
  if (dlg.open) dlg.close();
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
// 登出：先取消這台裝置的推播，避免共用手機繼續收到上一位使用者的通知
$('logoutBtn').addEventListener('click', async () => {
  try {
    const s = await currentSub();
    if (s) { await api('/api/push/unsubscribe', { method: 'POST', body: JSON.stringify({ endpoint: s.endpoint }) }).catch(() => {}); await s.unsubscribe(); }
  } catch (e) { /* 無推播或離線時照常登出 */ }
  pushOn = false; LS.set('sd_push_user', 0);
  navigator.serviceWorker?.controller?.postMessage({ type: 'CLEAR_DATA' });  // 清除離線用的儀表板資料
  showLogin();
});

/* ---------- 資料載入與即時連線 ---------- */
async function load() {
  if (loading) { pending = true; return; }
  loading = true;
  try { D = await api('/api/dashboard'); render(); PWA.offline(cachedAt); }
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
      if (m.level === 'h' && !pushOn && 'Notification' in window && Notification.permission === 'granted') {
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
  // 換人登入（例如上一位登入逾期未登出）：這台裝置原本的推播屬於別人，先取消，需要時由新使用者重新開啟
  currentSub().then(async s => {
    const owner = LS.get('sd_push_user', null);  // null：舊版沒有紀錄，視為本人
    if (s && owner !== null && owner !== me.id) { await s.unsubscribe(); pushOn = false; }
    LS.set('sd_push_user', me.id);
  }).catch(() => {});
  $('settingsBtn').hidden = !can('admin');
  $('camAdmin').hidden = !can('admin'); $('camViewer').hidden = can('admin');
  if (can('admin')) loadCams().catch(() => {});  // 離線時略過
  await load();
  connect();
  PWA.shortcut();
}

/* ---------- 天氣（現場風速計 + Open-Meteo） ---------- */
const DIRS = ['北', '東北', '東', '東南', '南', '西南', '西', '西北'];
const dirName = d => d == null ? '' : DIRS[Math.round(d / 45) % 8] + '風';
function wxHead() {
  const s = D.weather || {}, c = D.meteo?.current;
  const parts = [];
  const ds = s.desc || c?.desc, tp = s.temp ?? c?.temp;
  if (ds || tp != null) parts.push(`${ds || ''} ${tp != null ? fmt(tp) + '°C' : ''}`.trim());
  if (s.wind != null) parts.push(`現場陣風 ${fmt(s.wind)} m/s`);
  else if (c?.gust != null) parts.push(`陣風 ${fmt(c.gust)} m/s（預估）`);
  return parts.join('　') || '—';
}
function wxPanel() {
  const m = D.meteo, lim = D.site.wind_limit, s = D.weather || {};
  $('wxBand').hidden = !m && !D.site.located && !can('admin');
  if (!m) {
    $('wxAt').textContent = '';
    $('wx').innerHTML = `<p class="note">${D.site.located ? '天氣資料已停用（系統設定 › 工地資料 › 天氣）。' : '尚未設定工地座標：請管理員到「系統設定 › 工地資料」查詢地名或使用手機定位，即可顯示 Open-Meteo 即時天氣與預報。'}</p>`;
    return;
  }
  const c = m.current;
  $('wxAt').textContent = m.fetched_at ? `Open-Meteo · ${c?.time ? c.time.slice(11, 16) + ' 觀測' : ''} · ${hm(m.fetched_at)} 更新` : '';
  if (!c) { $('wx').innerHTML = `<p class="note">${esc(m.error || '更新中…')}</p>`; return; }
  const sensor = s.wind != null ? `<dt>現場風速計</dt><dd class="${s.wind >= lim ? 'dn' : ''}">${fmt(s.wind)} m/s</dd>` : '';
  const now = `<div class="wxNow"><div class="big num">${fmt(c.temp)}<small>°C</small></div><div class="ds">${esc(c.desc)}</div><dl>
    <dt>體感</dt><dd>${fmt(c.feels)}°C</dd><dt>濕度</dt><dd>${fmt(c.humidity, 0)}%</dd>
    <dt>風</dt><dd>${dirName(c.dir)} ${fmt(c.wind)} m/s</dd>
    <dt>陣風</dt><dd class="${c.gust >= lim ? 'dn' : ''}">${fmt(c.gust)} m/s（10 m 高預估）</dd>${sensor}
    <dt>時雨量</dt><dd>${fmt(c.rain)} mm</dd></dl></div>`;
  const hrs = m.hourly.map(h => `<div class="${h.rain >= 1 ? 'rain' : ''}"><div class="t">${h.time.slice(11, 13)} 時</div><div>${esc(h.desc)}</div>
    <div class="tp">${fmt(h.temp, 0)}°</div><div class="pp">降雨 ${fmt(h.pop, 0)}%</div>${h.rain ? `<div>${fmt(h.rain)} mm</div>` : ''}
    <div class="${h.gust >= lim ? 'over' : ''}">陣風 ${fmt(h.gust, 0)}</div><div class="bar" style="width:${Math.min(100, (h.pop || 0))}%"></div></div>`).join('');
  const warn = [m.stale ? '<b>天氣資料已逾時未更新</b>' + (m.error ? `（${esc(m.error)}）` : '') : '',
    `陣風紅字＝達塔吊停機值 ${fmt(lim)} m/s。Open-Meteo 為地面 10 公尺高的模式預估值，塔吊是否停機以現場風速計為準。`].filter(Boolean).join('　');
  $('wx').innerHTML = now + `<div class="wxH" role="list" aria-label="未來 12 小時預報">${hrs}</div><p class="note">${warn}</p>`;
}

/* ---------- 畫面 ---------- */
function render() {
  const pg = D.progress || {}, open = D.risks, hi = open.filter(r => r.level === 'h').length;
  const p1 = pg.gap == null ? '尚未建立進度資料' : pg.gap < 0 ? `進度落後計畫 ${fmt(-pg.gap)}%` : pg.gap > 0 ? `進度超前計畫 ${fmt(pg.gap)}%` : '進度符合計畫';
  const p2 = hi ? `${hi} 項高風險待處置` : open.length ? `${open.length} 項風險處理中` : '目前沒有待處置風險';
  $('finding').textContent = p1 + '，' + p2;
  document.title = (hi ? `(${hi}) ` : '') + '工地即時資訊儀表板';
  $('siteName').textContent = D.site.name + (D.site.address ? '（' + D.site.address + '）' : '');
  $('siteMonth').textContent = pg.elapsed != null ? `第 ${Math.floor(pg.elapsed) + 1} / ${D.site.months} 月` : `共 ${D.site.months} 月`;
  $('weather').textContent = wxHead();
  wxPanel();
  $('metAt').textContent = D.metrics_at ? '門禁 / IoT 更新 ' + hm(D.metrics_at) : '尚未收到門禁 / IoT 數據';
  kpis(pg); layout(); updateCams(); drawS(); risks(); lists(); wbsPanel();
  $('liveBtn').hidden = !D.live_enabled || !D.cameras.length;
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
    if (c.last_seen && el.dataset.seen !== c.last_seen) { // 畫面有更新才重新下載，節省手機流量
      el.dataset.seen = c.last_seen;
      const img = el.querySelector('img'), src = window.SD_DEMO ? SD_DEMO.snap(c) : `/api/cameras/${c.id}/snapshot?token=${encodeURIComponent(token)}&t=${encodeURIComponent(c.last_seen)}`;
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
  const tt = (p, i) => p.t ?? i + 1;
  const N = Math.max(...pts.map(tt)), tmax = Math.max(N, ...(pg.forecast || []).map(p => p[0]));
  const X = t => L + t / tmax * (W - L - Rm), Y = v => T + (1 - v / 100) * (H - T - B);
  const path = a => a.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
  let s = '';
  for (const v of [0, 25, 50, 75, 100]) s += `<path d="M${L} ${Y(v)}H${W - Rm}" stroke="var(--line)"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v}%</text>`;
  const step = W < 520 ? 6 : W < 800 ? 4 : 3;
  pts.forEach((p, i) => { if (i % step === 0) s += `<text x="${X(tt(p, i) - 0.5)}" y="${H - 8}" text-anchor="middle">${esc(W < 520 ? p.month.slice(5) + '月' : p.month.slice(2).replace('-', '/'))}</text>`; });
  const plan = [[0, 0], ...pts.map((p, i) => [tt(p, i), p.plan])];
  s += `<path d="${path(plan)}" fill="none" stroke="var(--mut)" stroke-width="2" stroke-dasharray="6 5"/>`;
  if (pg.elapsed != null) s += `<path d="M${X(pg.elapsed)} ${T}V${H - B}" stroke="var(--mut)" stroke-dasharray="3 4"/><text x="${X(pg.elapsed) + 5}" y="${T + 12}">今天</text>`;
  if (pg.forecast && pg.forecast.length) s += `<path d="${path(pg.forecast)}" fill="none" stroke="var(--acc)" stroke-width="3"/>`;
  const act = [[0, 0]];
  pts.forEach((p, i) => { if (p.actual != null) act.push([Math.min(tt(p, i), pg.elapsed ?? tt(p, i)), p.actual]); });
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
  $('camT').innerHTML = camsAdmin.map(c => `<tr data-id="${c.id}"><td>${esc(c.code)}</td><td><input type="text" id="cn${c.id}" data-k="name" value="${esc(c.name)}" aria-label="${esc(c.code)} 名稱"></td><td><input type="text" id="cu${c.id}" data-k="rtsp_url" value="${esc(c.rtsp_url)}" placeholder="rtsp://帳號:密碼@IP:554/..." aria-label="${esc(c.code)} 串流位址"></td><td><input type="text" id="cl${c.id}" data-k="live_url" value="${esc(c.live_url)}" placeholder="空白＝使用主碼流" aria-label="${esc(c.code)} 即時影片子碼流"></td><td><input type="checkbox" id="ca${c.id}" data-k="ai_enabled" ${c.ai_enabled ? 'checked' : ''} aria-label="${esc(c.code)} AI 判識"></td><td><input type="checkbox" id="ce${c.id}" data-k="enabled" ${c.enabled ? 'checked' : ''} aria-label="${esc(c.code)} 啟用"></td><td><button class="btn o" data-del="${c.id}">移除</button></td></tr>`).join('');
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
/* ---------- 我的通知（Web Push：關閉網頁、鎖定螢幕也收得到） ---------- */
let pushOn = false;
const b64u = s => { const p = '='.repeat((4 - s.length % 4) % 4), b = atob((s + p).replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from(b, c => c.charCodeAt(0)); };
const pushSupported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
async function currentSub() {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.ready;
  return reg.pushManager.getSubscription();
}
async function subscribe(levels) {
  if (!pushSupported()) throw new Error(isIOS ? 'iPhone / iPad 需先用 Safari「分享 › 加入主畫面」，再從主畫面圖示開啟本系統，才能開啟通知（iOS 16.4 以上）。' : '這個瀏覽器不支援推播通知，請改用 Chrome、Edge 或 Safari。');
  if (!window.isSecureContext) throw new Error('推播通知需要 HTTPS 網址，請管理員完成網域與憑證設定。');
  const perm = await Notification.requestPermission();
  if (perm !== 'granted') throw new Error('通知權限被封鎖，請到瀏覽器或手機設定中允許本網站通知。');
  const { public_key, enabled } = await api('/api/push/key');
  if (!enabled) throw new Error('管理員已關閉手機推播');
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64u(public_key) });
  await api('/api/push/subscribe', { method: 'POST', body: JSON.stringify({ ...sub.toJSON(), levels, device: navigator.userAgent.slice(0, 120) }) });
  pushOn = true;
}
async function myNotify() {
  const sub = await currentSub().catch(() => null);
  pushOn = !!sub;
  const lv = LS.get('sd_push_levels', ['h', 'm']);
  openDlg('我的通知', `<p>開啟後，即使關閉網頁或手機鎖定，也會收到工地風險通知。每台手機、電腦需各自開啟一次。</p>
   <div class="box"><h4>這台裝置：<span id="pst">${sub ? '已開啟' : '未開啟'}</span></h4>
   <div class="fgrid">${[['h', '高風險（立即響鈴）'], ['m', '中風險'], ['l', '低風險']].map(([k, t]) => `<label class="chk"><input type="checkbox" id="pl${k}" ${lv.includes(k) ? 'checked' : ''}>${t}</label>`).join('')}</div>
   <div class="bar2"><button class="btn" id="pOn">${sub ? '更新設定' : '開啟這台裝置的通知'}</button><button class="btn o" id="pTest" ${sub ? '' : 'disabled'}>傳送測試通知</button><button class="btn o" id="pOff" ${sub ? '' : 'disabled'}>關閉</button></div>
   <p class="hint" id="pMsg"></p></div>
   <p class="hint">${isIOS ? 'iPhone / iPad：請先用 Safari 的「分享 › 加入主畫面」，再從主畫面圖示開啟本系統後開啟通知（需 iOS 16.4 以上）。' : 'Android 建議先在 Chrome 選單「加入主畫面」安裝成 App，通知較穩定。'}</p>`);
  const msg = t => { $('pMsg').textContent = t; };
  $('pOn').addEventListener('click', async () => {
    const levels = ['h', 'm', 'l'].filter(k => $('pl' + k).checked);
    if (!levels.length) return msg('請至少勾選一種等級');
    LS.set('sd_push_levels', levels);
    try { await subscribe(levels); msg('已開啟，可按「傳送測試通知」確認。'); $('pst').textContent = '已開啟'; $('pTest').disabled = $('pOff').disabled = false; }
    catch (e) { msg(e.message); }
  });
  $('pTest').addEventListener('click', async () => { try { await api('/api/push/test', { method: 'POST' }); msg('已送出，幾秒內應收到通知。'); } catch (e) { msg(e.message); } });
  $('pOff').addEventListener('click', async () => {
    try {
      const s2 = await currentSub();
      if (s2) { await api('/api/push/unsubscribe', { method: 'POST', body: JSON.stringify({ endpoint: s2.endpoint }) }); await s2.unsubscribe(); }
      pushOn = false; msg('已關閉這台裝置的通知。'); $('pst').textContent = '未開啟';
    } catch (e) { msg(e.message); }
  });
}
$('notifBtn').addEventListener('click', () => myNotify().catch(e => toast('無法開啟', e.message, 'm')));
currentSub().then(s => { pushOn = !!s; }).catch(() => {});

/* ---------- 即時影片（WebRTC / WHEP） ---------- */
let live = null;
function stopLive() {
  if (!live) return;
  live.stopped = true; clearInterval(live.timer);
  try { if (live.pc) live.pc.close(); } catch (e) { /* 已關閉 */ }
  if (live.session) fetch(live.session, { method: 'DELETE' }).catch(() => {});
  live = null;
}
function sessionUrl(whep, loc) {
  // MediaMTX 回傳的 Location 不含反向代理前綴（如 /live），需補上
  if (!loc) return '';
  if (/^https?:/.test(loc)) return loc;
  const prefix = whep.split('/').slice(0, -2).join('/'); // /live/cam1/whep → /live
  return loc.startsWith(prefix + '/') ? loc : prefix + loc;
}
async function startLive(c) {
  stopLive();
  openDlg(`即時影片 · ${c.code} ${c.name}`, `<div class="live"><video id="lv" autoplay muted playsinline></video><div class="empty" id="lvMsg">連線中…</div></div><p class="hint">無人觀看 90 秒後自動停止推流，以節省工地網路頻寬。</p>`);
  const L = live = { stopped: false };
  const say = t => { const m = $('lvMsg'); if (m) { m.textContent = t; m.hidden = !t; } };
  let r;
  try { r = await api(`/api/cameras/${c.id}/live`, { method: 'POST' }); }
  catch (e) { say(e.message); return; }
  if (L.stopped) return; // 等待期間已關閉視窗：不再續約，讓邊緣主機 90 秒後停止推流
  L.timer = setInterval(() => api(`/api/cameras/${c.id}/live`, { method: 'POST' }).catch(() => {}), 30000);
  const pc = L.pc = new RTCPeerConnection();
  pc.addTransceiver('video', { direction: 'recvonly' });
  pc.ontrack = e => { if ($('lv')) $('lv').srcObject = e.streams[0]; };
  pc.onconnectionstatechange = () => {
    if (pc.connectionState === 'connected') say('');
    if (pc.connectionState === 'failed') say('影像連線失敗：請管理員確認防火牆已開放 8189（UDP/TCP）。');
  };
  await pc.setLocalDescription(await pc.createOffer());
  if (L.stopped) return;
  await new Promise(res => {
    if (pc.iceGatheringState === 'complete') return res();
    const t = setTimeout(res, 2500);
    pc.onicegatheringstatechange = () => { if (pc.iceGatheringState === 'complete') { clearTimeout(t); res(); } };
  });
  const url = r.whep + '?token=' + encodeURIComponent(token);
  for (let i = 0; i < 12 && !L.stopped; i++) { // 邊緣主機收到請求後約 2–6 秒開始推流
    let resp;
    try { resp = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/sdp' }, body: pc.localDescription.sdp }); }
    catch (e) { say('無法連到影像伺服器'); return; }
    if (resp.status === 201) {
      L.session = sessionUrl(r.whep, resp.headers.get('Location'));
      if (L.stopped) { fetch(L.session, { method: 'DELETE' }).catch(() => {}); return; }
      await pc.setRemoteDescription({ type: 'answer', sdp: await resp.text() });
      say('接收影像中…');
      return;
    }
    if (resp.status === 401) { say('沒有觀看權限，請重新登入'); return; }
    say(`等待工地主機開始推流…（${i + 1}）`);
    await new Promise(res => setTimeout(res, 2000));
  }
  if (!L.stopped) say('工地主機沒有回應：請確認邊緣主機在線，且鏡頭串流位址正確。');
}
$('liveBtn').addEventListener('click', () => { const c = D && D.cameras[cur]; if (c) startLive(c); });
dlg.addEventListener('close', stopLive);

/* ---------- 工項進度概估 ---------- */
const SRC = { manual: '人工回報', concrete: '混凝土澆置累計', ai: 'AI 作業人時' };
function wbsPanel() {
  const W = D.wbs;
  if (!W || !W.items.length) {
    $('wbsTitle').textContent = '工項進度概估';
    $('wbs').innerHTML = `<p class="emptyMsg">尚未設定工項。${can('admin') ? '請到「系統設定 › 進度工項」建立工項與權重，系統會自動產生計畫曲線並概估實際進度。' : ''}</p>`;
    return;
  }
  if (document.activeElement && document.activeElement.id.startsWith('wq')) return; // 正在輸入時不重繪
  const behind = W.items.filter(i => i.gap <= -5).sort((a, b) => a.gap - b.gap);
  $('wbsTitle').textContent = `工項進度概估：整體 ${fmt(W.actual)}%，計畫 ${fmt(W.plan)}%` + (behind.length ? `，落後最多為「${behind[0].name}」` : '');
  $('wbs').innerHTML = W.items.map(i => `<div class="wi"><span class="nm">${esc(i.name)}</span><div class="wbar" title="概估 ${i.pct}% / 計畫 ${i.plan_pct}%"><i style="width:${i.pct}%"></i><b style="left:calc(${i.plan_pct}% - 1px)"></b></div>
   <span class="pc ${i.gap <= -5 ? 'dn' : ''}">${fmt(i.pct)}%<small style="color:var(--mut)"> / ${fmt(i.plan_pct)}%</small></span>
   <div class="how"><span>權重 ${nf(i.weight)} · ${i.source === 'manual' ? '人工回報' : esc(SRC[i.source]) + '：' + esc(i.how)} · 完成 ${nf(i.qty)} / ${nf(i.plan_qty)} ${esc(i.unit)}</span>
   ${can('manager') ? `<input type="number" id="wq${i.id}" min="0" step="any" value="${i.done_qty}" aria-label="${esc(i.name)} ${i.source === 'manual' ? '完成量' : '起算量'}"><button class="btn o" data-wq="${i.id}">${i.source === 'manual' ? '回報完成量' : '更新起算量'}</button>` : ''}</div></div>`).join('');
}
$('wbs').addEventListener('click', async e => {
  const b = e.target.closest('[data-wq]');
  if (!b) return;
  const v = parseFloat($('wq' + b.dataset.wq).value);
  if (!(v >= 0)) return toast('數量錯誤', '請輸入 0 以上的數字', 'm');
  try { await api('/api/wbs/' + b.dataset.wq, { method: 'PATCH', body: JSON.stringify({ done_qty: v }) }); document.activeElement.blur(); toast('已回報', '進度已重新概估', 'ok'); load(); }
  catch (err) { toast('回報失敗', err.message, 'm'); }
});

window.SD = { api, toast, esc, openDlg, load, fmt, hm, ROLE_NAME, get me() { return me; }, get D() { return D; }, reloadCams: () => loadCams() };

/* ---------- 時鐘、PWA、啟動 ---------- */
function tick() {
  const d = new Date();
  $('clk').textContent = d.toLocaleTimeString('zh-TW', { hour12: false });
  $('dt').textContent = d.toLocaleDateString('zh-TW', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'long' });
}
tick(); setInterval(tick, 1000);
/* ---------- PWA：安裝、離線、更新 ---------- */
const PWA = (() => {
  const bar = $('pwaBar'), msg = $('pwaMsg'), act = $('pwaAct');
  let deferred = null, barKind = '', dismissed = {};
  const standalone = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  function show(kind, text, btn, onClick, off) {
    if (dismissed[kind]) return;
    barKind = kind; msg.textContent = text; bar.hidden = false; bar.classList.toggle('isOff', !!off);
    act.hidden = !btn; act.textContent = btn || ''; act.onclick = onClick || null;
  }
  function hide(kind) { if (!kind || barKind === kind) { bar.hidden = true; barKind = ''; } }
  $('pwaX').addEventListener('click', () => { dismissed[barKind] = true; hide(); });

  // 安裝：Android / 桌機 Chrome、Edge 用系統安裝視窗；iPhone 說明「加入主畫面」
  function installUI() {
    const can = !standalone() && (deferred || isIOS);
    $('installBtn').hidden = !can;
  }
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferred = e; installUI(); });
  addEventListener('appinstalled', () => { deferred = null; installUI(); toast('已安裝', '可從主畫面或桌面圖示開啟工地儀表板', 'ok'); });
  $('installBtn').addEventListener('click', async () => {
    if (deferred) { deferred.prompt(); await deferred.userChoice.catch(() => {}); deferred = null; installUI(); return; }
    openDlg('安裝到 iPhone / iPad 主畫面', `<ol class="steps"><li>請用 <b>Safari</b> 開啟本網址（其他瀏覽器無法加入主畫面）</li><li>點下方工具列的「分享」按鈕 <span aria-hidden="true">⬆︎</span></li><li>選「加入主畫面」，再點「新增」</li><li>之後從主畫面的「工地儀表板」圖示開啟，即可全螢幕使用並接收推播通知（iOS 16.4 以上）</li></ol>`);
  });

  // 離線：顯示最後一次取得資料的時間；恢復連線自動重新整理
  function offline(at) {
    if (at) show('off', `目前離線，顯示 ${new Date(at).toLocaleString('zh-TW', { hour12: false, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })} 的資料`, '重試', () => load(), true);
    else hide('off');
  }
  addEventListener('offline', () => { dismissed.off = false; show('off', '網路已中斷，恢復連線後會自動更新', '', null, true); });
  addEventListener('online', () => { hide('off'); load(); if (!ws && token) connect(); });

  // 版本更新：新版準備好時詢問
  function watch(reg) {
    const ask = w => show('upd', '有新版本可以使用', '立即更新', () => { act.disabled = true; w.postMessage({ type: 'SKIP_WAITING' }); });
    if (reg.waiting && navigator.serviceWorker.controller) ask(reg.waiting);
    reg.addEventListener('updatefound', () => {
      const w = reg.installing;
      w?.addEventListener('statechange', () => { if (w.state === 'installed' && navigator.serviceWorker.controller) ask(w); });
    });
    setInterval(() => reg.update().catch(() => {}), 60 * 60 * 1000);  // 長時間開著的電視牆每小時檢查一次
  }
  function init() {
    installUI();
    if (!('serviceWorker' in navigator)) return;
    let reloading = false;
    navigator.serviceWorker.addEventListener('controllerchange', () => { if (!reloading && barKind === 'upd') { reloading = true; location.reload(); } });
    navigator.serviceWorker.register('sw.js').then(watch).catch(() => {});
  }
  // 主畫面捷徑：?open=report / ?open=notify
  function shortcut() {
    const p = new URLSearchParams(location.search), o = p.get('open');
    if (!o) return;
    history.replaceState(null, '', location.pathname);
    if (o === 'report') report();
    if (o === 'notify') myNotify().catch(() => {});
  }
  return { init, offline, shortcut, standalone };
})();
PWA.init();
if (token) start(); else showLogin();
}
