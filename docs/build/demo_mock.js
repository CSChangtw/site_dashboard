/* 示範版模擬層：取代 fetch 與 WebSocket，以錄製的真實系統資料循環播放（每 4 秒一格）。
 * 時間戳記一律平移到「現在」；處置風險、修改設定只保存在這次開啟的記憶體中。
 * 由 build/build_demo.py 內嵌到 demo/index.html，SD_FIXTURE 為錄製的資料。 */
(() => {
  'use strict';
  const FX = window.SD_FIXTURE, frames = FX.frames, S = JSON.parse(JSON.stringify(FX.static));
  const FRAME_MS = 4000, T0 = Date.now();
  const fi = () => Math.floor((Date.now() - T0) / FRAME_MS) % frames.length;
  const pad = n => String(n).padStart(2, '0');
  const local = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  const ISO = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d/;
  const parse = s => new Date(s.slice(0, 19));  // 伺服器時間不帶時區；去掉微秒，Safari 才解析得了
  const clone = o => JSON.parse(JSON.stringify(o));
  function shift(o, delta) {  // 遞迴平移所有日期時間字串
    if (typeof o === 'string') { if (!ISO.test(o)) return o; const d = parse(o); return isNaN(d) ? o : local(new Date(d.getTime() + delta)); }
    if (Array.isArray(o)) return o.map(x => shift(x, delta));
    if (o && typeof o === 'object') { const r = {}; for (const k in o) r[k] = shift(o[k], delta); return r; }
    return o;
  }

  /* ---------- 動態：處置、模擬新風險、天氣時間 ---------- */
  const resolved = new Map();  // 風險 id → 處置資訊
  const injected = [];  // 模擬新增的風險
  const extraEvents = [];
  let nextId = 9001;
  const TEMPLATES = [
    { kind: 'no_helmet', level: 'm', title: '人員未戴安全帽', detail: '1 人未戴安全帽', fix: '推播該區領班現場糾正並廣播提醒；累計 3 次列入承包商考核。', owner: '工區領班', cam: 0 },
    { kind: 'under_load', level: 'h', title: '吊物下方有人員', detail: '吊物下方 1 人', fix: '立即廣播淨空、塔吊暫停下放；信號手確認淨空後續吊，檢討吊運路線避開通道。', owner: '工地主任', cam: 1 },
    { kind: 'near_machine', level: 'h', title: '人員進入機具作業半徑', detail: '怪手周邊 2 人', fix: '機具停止作業並鳴笛警示；設置指揮人員與警戒線後再復工。', owner: '機具操作手', cam: 1 },
    { kind: 'no_helmet', level: 'm', title: '人員未戴安全帽', detail: '2 人未戴安全帽', fix: '推播該區領班現場糾正並廣播提醒；累計 3 次列入承包商考核。', owner: '工區領班', cam: 3 },
  ];
  let tIdx = 0;
  function injectRisk() {
    const t = TEMPLATES[tIdx++ % TEMPLATES.length], cams = frames[0].dash.cameras, c = cams[t.cam % cams.length];
    const base = frames[0].dash.risks[0] || {};
    const now = local(new Date());
    const r = { ...clone(base), id: nextId++, kind: t.kind, level: t.level, title: t.title, detail: t.detail, fix: t.fix, owner: t.owner,
      camera_id: c.id, camera: `${c.code} ${c.name}`, created_at: now, updated_at: now, hits: 1, status: 'open', note: '', resolved_at: null, resolved_by: '' };
    injected.unshift(r);
    if (injected.filter(x => !resolved.has(x.id)).length > 3) injected.pop();
    extraEvents.unshift({ ts: now, level: t.level === 'h' ? 'bad' : 'warn', message: `${c.code} ${c.name}：${t.title}（${t.detail}）` });
    extraEvents.length = Math.min(extraEvents.length, 20);
    return { type: 'risk', id: r.id, level: r.level, title: r.title, where: r.camera, detail: r.detail };
  }
  function meteo(m) {
    if (!m || !m.current) return m;
    const now = new Date(), h0 = new Date(now); h0.setMinutes(0, 0, 0);
    const q = new Date(now); q.setMinutes(Math.floor(now.getMinutes() / 15) * 15, 0, 0);
    const hourly = m.hourly.map((h, i) => ({ ...h, time: local(new Date(h0.getTime() + i * 3600e3)).slice(0, 13) + ':00' }));
    return { ...m, hourly, current: { ...m.current, time: local(q).slice(0, 16) }, fetched_at: local(new Date(now.getTime() - 180e3)), stale: false, error: '' };
  }
  function dashboard() {
    const f = frames[fi()], delta = Date.now() - parse(f.dash.now).getTime();
    const d = shift(clone(f.dash), delta);
    const all = [...injected.map(clone), ...d.risks];
    d.risks = all.filter(r => !resolved.has(r.id));
    const done = all.filter(r => resolved.has(r.id)).map(r => ({ ...r, ...resolved.get(r.id), status: 'resolved' }));
    d.resolved_today = [...done, ...d.resolved_today.filter(r => !resolved.has(r.id))];
    d.events = [...extraEvents, ...d.events].slice(0, 40);
    d.meteo = meteo(d.meteo);
    d.live_enabled = false;
    d.site = { ...d.site, ...pick(S.site, ['name', 'address', 'wind_limit']) };
    return d;
  }
  const pick = (o, ks) => Object.fromEntries(ks.filter(k => o && o[k] !== undefined).map(k => [k, o[k]]));

  /* ---------- 模擬 API ---------- */
  const NO = msg => ({ status: 400, body: { detail: msg || '示範版不提供此功能（資料為模擬）' } });
  let savedNote = false;
  const saved = body => {
    if (!savedNote) { savedNote = true; setTimeout(() => window.SD?.toast('示範版', '變更只保留到重新整理頁面為止', 'ok'), 400); }
    return { status: 200, body };
  };
  function route(method, path, body) {
    const p = path.split('?')[0], seg = p.split('/').filter(Boolean);  // ['api', ...]
    const key = method + ' ' + p;
    switch (key) {
      case 'POST /api/auth/login': return { status: 200, body: { token: 'demo', user: S.me } };
      case 'GET /api/me': return { status: 200, body: S.me };
      case 'GET /api/dashboard': return { status: 200, body: dashboard() };
      case 'GET /api/site': return { status: 200, body: S.site };
      case 'PUT /api/site': Object.assign(S.site, Object.fromEntries(Object.entries(body || {}).filter(([, v]) => v !== null))); return saved({ ok: true });
      case 'GET /api/cameras': return { status: 200, body: S.cameras };
      case 'GET /api/settings': return { status: 200, body: S.settings };
      case 'GET /api/wbs': return { status: 200, body: S.wbs };
      case 'PUT /api/wbs': return saved(S.wbs);
      case 'GET /api/users': return { status: 200, body: S.users };
      case 'GET /api/geocode': return { status: 200, body: S.geocode || [] };
      case 'POST /api/weather/refresh': return { status: 200, body: dashboard().meteo };
      case 'GET /api/reports/daily': {
        const t = new Date(), r = clone(S.report);
        r.date = local(t).slice(0, 10);
        r.text = r.text.replace(/（\d{4}\/\d\d\/\d\d）/, `（${t.getFullYear()}/${pad(t.getMonth() + 1)}/${pad(t.getDate())}）`);
        return { status: 200, body: r };
      }
      case 'POST /api/push/subscribe': case 'GET /api/push/key': case 'POST /api/push/test': case 'POST /api/notify/test':
        return NO('示範版不提供推播通知；正式系統可在「我的通知」開啟');
      case 'POST /api/push/unsubscribe': return { status: 200, body: { ok: true } };
    }
    if (method === 'PATCH' && seg[1] === 'risks') {
      const id = +seg[2], b = body || {};
      if (b.status === 'resolved') resolved.set(id, { resolved_at: local(new Date()), resolved_by: S.me.display_name || S.me.username, note: b.note || '' });
      else resolved.delete(id);
      return { status: 200, body: { ok: true } };
    }
    if (method === 'PUT' && seg[1] === 'settings' && seg[2] && S.settings[seg[2]]) { Object.assign(S.settings[seg[2]], body); return saved(S.settings[seg[2]]); }
    if (method === 'PATCH' && seg[1] === 'wbs') {
      const it = S.wbs.items.find(x => x.id === +seg[2]);
      if (it && body) { it.done_qty = body.done_qty; it.qty = body.done_qty; it.pct = Math.min(100, Math.round(body.done_qty / it.plan_qty * 1000) / 10); it.how = '人工回報'; }
      return saved(S.wbs);
    }
    if (seg[1] === 'cameras' && seg[3] === 'live') return NO('示範版不提供即時影片；正式系統以 WebRTC 播放，延遲約 1 秒');
    if (seg[1] === 'cameras' || seg[1] === 'users' || seg[1] === 'line') return NO('示範版不儲存鏡頭、帳號與 LINE 設定');
    return { status: 404, body: { detail: '示範版不支援此功能' } };
  }
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, opt = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    const u = new URL(url, location.href);
    if (!u.pathname.includes('/api/')) return realFetch(input, opt);
    const path = u.pathname.slice(u.pathname.indexOf('/api/')) + u.search;
    let body = null;
    try { body = opt.body ? JSON.parse(opt.body) : null; } catch (e) { body = null; }
    await new Promise(r => setTimeout(r, 60));
    const r = route((opt.method || 'GET').toUpperCase(), path, body);
    return new Response(JSON.stringify(r.body), { status: r.status, headers: { 'Content-Type': 'application/json' } });
  };

  /* ---------- 模擬即時連線：每格通知一次，約每 45 秒出現一筆新風險 ---------- */
  class FakeWS {
    constructor() {
      this.readyState = 0;
      this.timers = [
        setTimeout(() => { this.readyState = 1; this.onopen?.(); }, 150),
        setInterval(() => this.emit({ type: 'tick' }), FRAME_MS),
        setTimeout(() => { this.emit(injectRisk()); this.timers.push(setInterval(() => this.emit(injectRisk()), 45000)); }, 12000),
      ];
    }
    emit(m) { if (this.readyState === 1) this.onmessage?.({ data: JSON.stringify(m) }); }
    send() {}
    close() { this.readyState = 3; this.timers.forEach(t => { clearTimeout(t); clearInterval(t); }); this.onclose?.(); }
  }
  window.WebSocket = FakeWS;

  /* ---------- 掛鉤與畫面 ---------- */
  window.SD_DEMO = { snap: c => frames[fi()].snaps[c.id] || '' };
  try { if (!localStorage.getItem('sd_token')) localStorage.setItem('sd_token', JSON.stringify('demo')); } catch (e) { /* 無痕模式：顯示登入畫面，任何帳密皆可 */ }
  const lnk = document.getElementById('manualLnk');
  if (lnk) lnk.href = '../安裝操作說明書.html';
  const tag = document.createElement('div');
  tag.className = 'demoTag';
  tag.innerHTML = '示範版 · 模擬資料<small>任何帳號密碼皆可登入</small>';
  document.body.append(tag);
  const lf = document.getElementById('loginForm');
  if (lf) lf.insertAdjacentHTML('beforeend', '<p class="hint" style="margin-top:8px">示範版：輸入任意帳號密碼即可登入</p>');
})();
