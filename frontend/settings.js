'use strict';
/* 系統設定（管理員）：工地資料、AI 模型、推播通知、即時影片、進度工項、門禁 / IoT、帳號 */
{
const SD = window.SD;
const { api, toast, esc } = SD;
const $ = id => document.getElementById(id);
const dlg = $('dlg');
const TABS = [['site', '工地資料'], ['ai', 'AI 模型'], ['notify', '推播通知'], ['live', '即時影片'], ['wbs', '進度工項'], ['data', '門禁 / IoT'], ['users', '帳號']];
const SYS = { person: '人員', helmet: '安全帽', head: '頭部（未戴帽）', vest: '反光背心', excavator: '怪手', truck: '卡車', mixer: '預拌車', forklift: '堆高機', crane_load: '吊物', lift: '高空工作車', rebar: '鋼筋', formwork: '模板', fire: '火焰', smoke: '煙霧' };
let S = null, tab = 'site';

const val = id => $(id).value.trim();
const num = id => parseFloat($(id).value);
const chk = id => $(id).checked;
const ok = t => toast('已儲存', t, 'ok');
const fail = e => toast('儲存失敗', e.message, 'm');
const when = iso => iso ? new Date(iso).toLocaleString('zh-TW', { hour12: false }) : '—';
const origin = () => (S.general.public_url || location.origin).replace(/\/$/, '');

async function open(t) {
  tab = t || tab;
  S = await api('/api/settings');
  dlg.classList.add('wide');
  SD.openDlg('系統設定', `<div class="tabs" role="tablist">${TABS.map(([k, n]) => `<button role="tab" data-tab="${k}" aria-selected="${k === tab}">${n}</button>`).join('')}</div><div id="tabBody"></div>`);
  $('dlgB').querySelector('.tabs').addEventListener('click', e => { const b = e.target.closest('[data-tab]'); if (b) open(b.dataset.tab).catch(fail); });
  ({ site, ai, notify, live, wbs, data, users })[tab]();
}
dlg.addEventListener('close', () => dlg.classList.remove('wide'));
$('settingsBtn').addEventListener('click', () => open().catch(e => toast('無法開啟設定', e.message, 'm')));
const body = html => { $('tabBody').innerHTML = html; };

/* ---------- 工地資料 ---------- */
async function site() {
  const s = await api('/api/site');
  const g = S.general, w = S.weather;
  body(`<div class="box"><h4>工地基本資料</h4><div class="fgrid">
   <div><label for="sName">工程名稱</label><input id="sName" value="${esc(s.name)}"></div>
   <div><label for="sAddr">地址</label><input id="sAddr" value="${esc(s.address)}"></div>
   <div><label for="sStart">開工月份</label><input id="sStart" type="month" value="${esc(s.start_month)}"></div>
   <div><label for="sMonths">工期（月）</label><input id="sMonths" type="number" min="1" max="120" value="${s.months}"></div>
   <div><label for="sInc">上次職災日期（無事故天數起算）</label><input id="sInc" type="date" value="${esc(s.last_incident || '')}"></div>
   <div><label for="sWind">塔吊停機風速（m/s）</label><input id="sWind" type="number" step="0.5" min="1" max="40" value="${s.wind_limit}"></div>
   <div><label for="sMax">監視器上限（路）</label><input id="sMax" type="number" min="1" max="64" value="${s.max_cameras}"></div>
   </div><div class="bar2"><button class="btn" id="sSave">儲存</button></div></div>
   <div class="box"><h4>工地座標與天氣（Open-Meteo）</h4>
   <label for="wQ" style="font-weight:700">查詢地名或定位</label>
   <div class="srow" style="margin:4px 0 8px"><input id="wQ" style="flex:1 1 14em;max-width:26em" placeholder="例如：新北市板橋區、台中市西屯區"><button class="btn o" id="wFind">查詢</button><button class="btn o" id="wGps">使用這台裝置目前位置</button></div>
   <div id="wHits" class="srow" style="flex-wrap:wrap"></div>
   <div class="fgrid">
    <div><label for="wLat">緯度</label><input id="wLat" type="number" step="0.0001" min="-90" max="90" value="${s.lat ?? ''}" placeholder="25.0143"></div>
    <div><label for="wLon">經度</label><input id="wLon" type="number" step="0.0001" min="-180" max="180" value="${s.lon ?? ''}" placeholder="121.4672"></div>
    <div><label for="wInt">更新間隔（分鐘）</label><input id="wInt" type="number" min="5" max="120" value="${w.interval_min}"></div>
    <div><label for="wRain">豪雨警戒（時雨量 mm）</label><input id="wRain" type="number" step="1" min="1" max="200" value="${w.rain_alert_mm}"></div>
    <div><label for="wKey">Open-Meteo 商業方案金鑰（選填）</label><input id="wKey" type="password" autocomplete="off" placeholder="${w.api_key_set ? '已設定（留空表示不修改）' : '空白＝免費版（限非商業使用）'}"></div>
   </div>
   <p class="hint"><a id="wMap" target="_blank" rel="noopener">在地圖上確認位置 ↗</a></p>
   <div class="srow"><label class="chk"><input type="checkbox" id="wOn" ${w.enabled ? 'checked' : ''}>啟用天氣資料</label>
    <label class="chk"><input type="checkbox" id="wAl" ${w.alerts ? 'checked' : ''}>依預報開強風、豪雨風險</label>
    ${w.api_key_set ? '<label class="chk"><input type="checkbox" id="wKeyClr">清除金鑰</label>' : ''}</div>
   <div class="bar2"><button class="btn" id="wSave">儲存</button><button class="btn o" id="wNow">立即更新</button></div>
   <p class="hint" id="wMsg">座標可在工地現場用手機按「使用這台裝置目前位置」取得（需 HTTPS），或在 Google 地圖對工地按右鍵複製經緯度。強風判斷使用上方的「塔吊停機風速」；未來 3 小時預報陣風或時雨量達標時各開一筆中風險，條件解除後自動結案。</p></div>
   <div class="box"><h4>網址與聯絡資訊</h4><div class="fgrid">
   <div><label for="gUrl">對外網址（HTTPS）</label><input id="gUrl" placeholder="https://dashboard.example.com" value="${esc(g.public_url)}"></div>
   <div><label for="gMail">管理者聯絡信箱</label><input id="gMail" type="email" placeholder="admin@example.com" value="${esc(g.contact_email)}"></div>
   </div><p class="hint">對外網址用於推播通知的連結與 LINE Webhook 網址；手機加入主畫面與推播都需要 HTTPS。網域與憑證的設定方式見《安裝操作說明書》第 4 章。</p>
   <p class="hint">目前連線：${esc(location.origin)}　${window.isSecureContext ? '（安全連線）' : '<b class="dn">（非 HTTPS，手機推播無法使用）</b>'}</p>
   <div class="bar2"><button class="btn" id="gSave">儲存</button></div></div>`);
  $('sSave').addEventListener('click', async () => {
    try {
      await api('/api/site', { method: 'PUT', body: JSON.stringify({ name: val('sName'), address: val('sAddr'), start_month: val('sStart'), months: +val('sMonths'),
        last_incident: val('sInc') || null, wind_limit: num('sWind'), max_cameras: +val('sMax') }) });
      ok('工地資料已更新'); SD.load();
    } catch (e) { fail(e); }
  });
  const wMsg = t => { $('wMsg').textContent = t; };
  const mapLink = () => { const la = $('wLat').value, lo = $('wLon').value; const a = $('wMap'); a.hidden = la === '' || lo === ''; a.href = `https://www.openstreetmap.org/?mlat=${la}&mlon=${lo}#map=16/${la}/${lo}`; };
  const setLL = (la, lo) => { $('wLat').value = (+la).toFixed(4); $('wLon').value = (+lo).toFixed(4); mapLink(); };
  $('wLat').addEventListener('input', mapLink); $('wLon').addEventListener('input', mapLink); mapLink();
  $('wFind').addEventListener('click', async () => {
    const q = val('wQ'); if (!q) return;
    $('wHits').textContent = '查詢中…';
    try {
      const r = await api('/api/geocode?q=' + encodeURIComponent(q));
      const cty = (q.replace(/臺/g, '台').match(/^(.{2,3}?[市縣])./) || [])[1];
      const miss = cty && r.length && !r.some(x => x.area.replace(/臺/g, '台').includes(cty));
      $('wHits').innerHTML = (miss ? `<span class="hint" style="width:100%">查無「${esc(cty)}」的結果，以下是其他地區的同名地點，請確認或改用手機定位、手動填經緯度。</span>` : '') + (r.length ? r.map((x, i) => `<button class="btn o" data-i="${i}">${esc(x.name)}<small>（${esc(x.area)}）</small></button>`).join('') : '查無結果（地名資料不完整），請改用手機定位，或在 Google 地圖對工地按右鍵複製經緯度後填入。');
      $('wHits').querySelectorAll('[data-i]').forEach(b => b.addEventListener('click', () => { const x = r[b.dataset.i]; setLL(x.lat, x.lon); wMsg(`已帶入「${x.name}」座標，按「儲存」生效。`); }));
    } catch (e) { $('wHits').textContent = e.message; }
  });
  $('wQ').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('wFind').click(); } });
  $('wGps').addEventListener('click', () => {
    if (!navigator.geolocation) return wMsg('這個瀏覽器不支援定位。');
    if (!window.isSecureContext) return wMsg('定位需要 HTTPS 網址，請改用查詢地名或手動填經緯度。');
    wMsg('定位中…');
    navigator.geolocation.getCurrentPosition(p => { setLL(p.coords.latitude, p.coords.longitude); wMsg(`已取得目前位置（誤差約 ${Math.round(p.coords.accuracy)} 公尺），按「儲存」生效。`); },
      e => wMsg('無法取得位置：' + (e.code === 1 ? '定位權限被拒絕' : e.message)), { enableHighAccuracy: true, timeout: 15000 });
  });
  $('wSave').addEventListener('click', async () => {
    try {
      const la = $('wLat').value, lo = $('wLon').value;
      if ((la === '') !== (lo === '')) throw new Error('緯度與經度需同時填寫');
      await api('/api/site', { method: 'PUT', body: JSON.stringify({ lat: la === '' ? null : +la, lon: lo === '' ? null : +lo }) });
      const p = { enabled: chk('wOn'), alerts: chk('wAl'), interval_min: +val('wInt'), rain_alert_mm: num('wRain') };
      if (val('wKey')) p.api_key = val('wKey');
      else if ($('wKeyClr')?.checked) p.api_key = '';
      await api('/api/settings/weather', { method: 'PUT', body: JSON.stringify(p) });
      S = await api('/api/settings'); ok('天氣設定已更新，數秒內取得最新天氣'); setTimeout(() => SD.load(), 4000);
    } catch (e) { fail(e); }
  });
  $('wNow').addEventListener('click', async () => {
    wMsg('更新中…');
    try { const r = await api('/api/weather/refresh', { method: 'POST' }); wMsg(`更新成功：${r.current.desc} ${r.current.temp}°C，陣風 ${r.current.gust} m/s。`); SD.load(); }
    catch (e) { wMsg('更新失敗：' + e.message); }
  });
  $('gSave').addEventListener('click', async () => {
    try { await api('/api/settings/general', { method: 'PUT', body: JSON.stringify({ public_url: val('gUrl'), contact_email: val('gMail') }) }); ok('網址設定已更新'); S = await api('/api/settings'); }
    catch (e) { fail(e); }
  });
}

/* ---------- AI 模型 ---------- */
function ai() {
  const a = S.ai;
  const rows = Object.entries(a.class_map || {});
  const rowHtml = ([k, v]) => `<tr><td><input value="${esc(k)}" aria-label="模型類別名稱"></td><td><select aria-label="系統類別">${Object.entries(SYS).map(([s, n]) => `<option value="${s}" ${s === v ? 'selected' : ''}>${n}（${s}）</option>`).join('')}</select></td><td><button class="btn o" data-rm>刪除</button></td></tr>`;
  body(`<div class="box"><h4>模型檔案</h4>
   <p>${a.model_name ? `目前模型：<b>${esc(a.model_name)}</b>（${(a.model_size / 1e6).toFixed(1)} MB，${when(a.model_uploaded_at)} 上傳，校驗碼 <code class="k">${esc(a.model_sha.slice(0, 12))}</code>）` : '<b class="dn">尚未上傳模型</b>：邊緣主機只會上傳畫面，不做 AI 判識。'}</p>
   <div class="fgrid"><div><label for="mFile">上傳新模型（.pt / .onnx / .engine，1 GB 以下）</label><input id="mFile" type="file" accept=".pt,.onnx,.engine"></div><div><button class="btn" id="mUp">上傳</button></div></div>
   <progress id="mProg" value="0" max="100" hidden></progress>
   <p class="hint">上傳後，各工地的邊緣主機會在 30 秒內自動下載並套用；新模型載入失敗時會繼續使用舊模型。最近一次收到 AI 畫面：${when(S.edge.last_detection)}</p></div>
   <div class="box"><h4>判識參數</h4><div class="fgrid">
   <div><label for="aConf">信心門檻：<span id="aConfV">${a.conf}</span></label><input id="aConf" type="range" min="0.1" max="0.9" step="0.05" value="${a.conf}"></div>
   <div><label for="aInt">推論間隔（秒／每支鏡頭）</label><input id="aInt" type="number" min="0.5" max="60" step="0.5" value="${a.interval}"></div>
   <div><label for="aW">上傳畫面寬度</label><select id="aW">${[640, 960, 1280, 1920].map(w => `<option ${w === a.max_width ? 'selected' : ''}>${w}</option>`).join('')}</select></div>
   <label class="chk"><input type="checkbox" id="aBlur" ${a.blur_faces ? 'checked' : ''}>人員頭部模糊後才上傳（個資保護）</label>
   </div><p class="hint">門檻越高誤報越少、但漏報越多；建議 0.35–0.5。鏡頭多或主機效能不足時，把推論間隔調高。</p></div>
   <div class="box"><h4>類別對應</h4><p class="hint">模型的類別名稱與系統預設不同時，在此對應（預設已涵蓋 person、helmet、head、no-helmet、vest、excavator、truck 等常見名稱）。</p>
   <div class="scroll"><table><thead><tr><th>模型類別名稱</th><th>系統類別</th><th></th></tr></thead><tbody id="cmT">${rows.map(rowHtml).join('')}</tbody></table></div>
   <div class="bar2"><button class="btn o" id="cmAdd">新增對應</button></div></div>
   <div class="bar2"><button class="btn" id="aSave">儲存判識參數與類別對應</button></div>`);
  $('aConf').addEventListener('input', e => { $('aConfV').textContent = e.target.value; });
  $('cmAdd').addEventListener('click', () => $('cmT').insertAdjacentHTML('beforeend', rowHtml(['', 'person'])));
  $('cmT').addEventListener('click', e => { if (e.target.closest('[data-rm]')) e.target.closest('tr').remove(); });
  $('aSave').addEventListener('click', async () => {
    const cm = {};
    for (const tr of $('cmT').rows) { const k = tr.querySelector('input').value.trim(); if (k) cm[k] = tr.querySelector('select').value; }
    try {
      S.ai = await api('/api/settings/ai', { method: 'PUT', body: JSON.stringify({ conf: num('aConf'), interval: num('aInt'), max_width: +val('aW'), blur_faces: chk('aBlur'), class_map: cm }) });
      ok('邊緣主機 30 秒內套用');
    } catch (e) { fail(e); }
  });
  $('mUp').addEventListener('click', () => {
    const f = $('mFile').files[0];
    if (!f) return toast('請選擇檔案', '請先選擇模型檔', 'm');
    const fd = new FormData(); fd.append('file', f);
    const x = new XMLHttpRequest();
    x.open('POST', '/api/settings/ai/model');
    x.setRequestHeader('Authorization', 'Bearer ' + JSON.parse(localStorage.getItem('sd_token') || '""'));
    $('mProg').hidden = false;
    x.upload.onprogress = e => { if (e.lengthComputable) $('mProg').value = e.loaded / e.total * 100; };
    x.onload = () => {
      if (x.status === 200) { ok('模型已上傳，邊緣主機將自動更新'); open('ai'); }
      else { let m = '上傳失敗'; try { m = JSON.parse(x.responseText).detail; } catch (e) { /* 非 JSON */ } toast('上傳失敗', m, 'm'); }
    };
    x.onerror = () => toast('上傳失敗', '網路中斷', 'm');
    x.send(fd);
  });
}

/* ---------- 推播通知 ---------- */
function notify() {
  const n = S.notify;
  const hook = origin() + '/api/line/webhook';
  body(`<div class="box"><h4>推播哪些等級</h4><div class="fgrid">${[['h', '高風險'], ['m', '中風險'], ['l', '低風險']].map(([k, t]) => `<label class="chk"><input type="checkbox" id="nl${k}" ${n.levels.includes(k) ? 'checked' : ''}>${t}</label>`).join('')}</div>
   <p class="hint">此設定控制 LINE 與 Webhook；手機推播另外依每個人在「我的通知」勾選的等級送出（但不會超出這裡勾選的等級）。</p></div>
   <div class="box"><h4>手機 / 電腦推播（Web Push）</h4><label class="chk"><input type="checkbox" id="nPush" ${n.push_enabled ? 'checked' : ''}>啟用</label>
   <p class="hint">目前已開啟通知的裝置：${S.push_devices} 台。每位使用者在自己的手機點「我的通知」即可開啟。</p></div>
   <div class="box"><h4>LINE 官方帳號</h4><label class="chk"><input type="checkbox" id="nLine" ${n.line_enabled ? 'checked' : ''}>啟用</label>
   <div class="fgrid">
    <div><label for="nTok">Channel access token</label><input id="nTok" type="password" autocomplete="off" placeholder="${n.line_token_set ? '已設定（留空表示不修改）' : '尚未設定'}"></div>
    <div><label for="nSec">Channel secret</label><input id="nSec" type="password" autocomplete="off" placeholder="${n.line_secret_set ? '已設定（留空表示不修改）' : '尚未設定'}"></div>
   </div>
   <p class="hint">Webhook 網址（貼到 LINE Developers › Messaging API › Webhook URL，並開啟 Use webhook）：<br><code class="k" id="hookUrl">${esc(hook)}</code> <button class="btn o" id="cpHook">複製</button></p>
   <p class="hint">把官方帳號加入工地 LINE 群組（或請同仁加好友）後，群組會自動出現在下表，勾選即可接收告警。</p>
   <div class="scroll"><table class="stack"><thead><tr><th>接收</th><th>名稱</th><th>類型</th><th>最近活動</th><th></th></tr></thead><tbody id="ltT">${S.line_targets.map(t => `<tr data-id="${t.id}"><td><input type="checkbox" data-k="selected" ${t.selected ? 'checked' : ''} aria-label="接收"></td><td><input data-k="name" value="${esc(t.name)}" placeholder="${esc(t.target_id.slice(0, 10))}…" aria-label="名稱"></td><td>${{ group: '群組', room: '聊天室', user: '個人' }[t.kind] || esc(t.kind)}</td><td>${when(t.last_seen)}</td><td><button class="btn o" data-del="${t.id}">移除</button></td></tr>`).join('') || '<tr><td colspan="5" class="emptyMsg">尚未收到任何群組或使用者。請確認 Webhook 已設定，並把官方帳號加入群組。</td></tr>'}</tbody></table></div></div>
   <div class="box"><h4>通用 Webhook（Teams、Slack、簡訊閘道）</h4><label class="chk"><input type="checkbox" id="nHook" ${n.webhook_enabled ? 'checked' : ''}>啟用</label>
   <div class="fgrid"><div><label for="nUrl">Webhook 網址</label><input id="nUrl" value="${esc(n.webhook_url)}" placeholder="https://…"></div></div>
   <p class="hint">系統以 POST 送出 JSON：<code class="k">{"text": "訊息內容", "risk_id": 12, "camera": "CAM-03 東側吊掛區"}</code></p></div>
   <div class="bar2"><button class="btn" id="nSave">儲存</button><button class="btn o" id="nTest">傳送測試通知（所有通道）</button><span class="hint" id="nRes"></span></div>`);
  $('cpHook').addEventListener('click', async () => { try { await navigator.clipboard.writeText(hook); $('cpHook').textContent = '已複製'; } catch (e) { $('cpHook').textContent = '請手動複製'; } });
  $('nSave').addEventListener('click', async () => {
    const p = { levels: ['h', 'm', 'l'].filter(k => chk('nl' + k)), push_enabled: chk('nPush'), line_enabled: chk('nLine'), webhook_enabled: chk('nHook'), webhook_url: val('nUrl') };
    if (val('nTok')) p.line_token = val('nTok');
    if (val('nSec')) p.line_secret = val('nSec');
    try { S.notify = await api('/api/settings/notify', { method: 'PUT', body: JSON.stringify(p) }); ok('推播設定已更新'); notify(); }
    catch (e) { fail(e); }
  });
  $('nTest').addEventListener('click', async () => {
    $('nRes').textContent = '送出中…';
    try {
      const r = await api('/api/notify/test', { method: 'POST' });
      const name = { push: '手機推播', line: 'LINE', webhook: 'Webhook', error: '錯誤' };
      $('nRes').textContent = Object.entries(r).map(([k, v]) => `${name[k] || k}：${v}`).join('；') || '沒有啟用任何通道';
    } catch (e) { $('nRes').textContent = e.message; }
  });
  $('ltT').addEventListener('change', async e => {
    const t = e.target, id = t.closest('tr')?.dataset.id;
    if (!id || !t.dataset.k) return;
    try { await api('/api/line/targets/' + id, { method: 'PATCH', body: JSON.stringify({ [t.dataset.k]: t.type === 'checkbox' ? t.checked : t.value.trim() }) }); ok('接收對象已更新'); }
    catch (err) { fail(err); }
  });
  $('ltT').addEventListener('click', async e => {
    const b = e.target.closest('[data-del]');
    if (!b) return;
    try { await api('/api/line/targets/' + b.dataset.del, { method: 'DELETE' }); open('notify'); } catch (err) { fail(err); }
  });
}

/* ---------- 即時影片 ---------- */
function live() {
  const l = S.live;
  body(`<div class="box"><h4>即時影片</h4><label class="chk"><input type="checkbox" id="lOn" ${l.enabled ? 'checked' : ''}>啟用（儀表板會出現「即時影片」按鈕）</label>
   <div class="fgrid">
    <div><label for="lPub">推流位址（邊緣主機 → 影像伺服器）</label><input id="lPub" value="${esc(l.publish_url)}" placeholder="rtsp://dashboard.example.com:8554"></div>
    <div><label for="lPlay">播放位址前綴（瀏覽器）</label><input id="lPlay" value="${esc(l.play_base)}" placeholder="/live"></div>
    <div><label for="lEnc">影像編碼</label><select id="lEnc">${[['copy', '不轉碼（攝影機已是 H.264，最省主機資源）'], ['h264_nvenc', 'NVIDIA 顯示卡轉 H.264'], ['libx264', 'CPU 轉 H.264']].map(([k, t]) => `<option value="${k}" ${k === l.encoder ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
    <div><label for="lBr">轉碼位元率（kbps）</label><input id="lBr" type="number" min="200" max="8000" step="100" value="${l.bitrate}"></div>
    <div><label for="lMax">同時觀看路數上限</label><input id="lMax" type="number" min="1" max="64" value="${l.max_streams}"></div>
   </div>
   <p class="hint">只有在有人觀看時，邊緣主機才會把該鏡頭推流上來，無人觀看 90 秒後停止。每一路約需工地上傳頻寬 1–4 Mbps（子碼流約 0.5–1 Mbps），請依工地網路設定上限。</p>
   <p class="hint">瀏覽器的 WebRTC 只能播放 H.264（不含 B 幀）。攝影機若是 H.265，請在鏡頭設定填入 H.264 子碼流，或改用轉碼。</p>
   <div class="bar2"><button class="btn" id="lSave">儲存</button></div></div>`);
  $('lSave').addEventListener('click', async () => {
    try {
      S.live = await api('/api/settings/live', { method: 'PUT', body: JSON.stringify({ enabled: chk('lOn'), publish_url: val('lPub'), play_base: val('lPlay') || '/live', encoder: val('lEnc'), bitrate: +val('lBr'), max_streams: +val('lMax') }) });
      ok('即時影片設定已更新'); SD.load();
    } catch (e) { fail(e); }
  });
}

/* ---------- 進度工項 ---------- */
async function wbs() {
  const W = await api('/api/wbs');
  const acts = S.activity_hours;
  const SRCN = { manual: '人工回報', concrete: '混凝土澆置累計', ai: 'AI 作業人時 × 生產力' };
  const row = i => `<tr data-id="${i.id || ''}">
   <td><input data-k="name" value="${esc(i.name)}" aria-label="工項"></td><td><input data-k="weight" type="number" min="0" step="any" value="${i.weight}" aria-label="權重"></td>
   <td><input data-k="unit" value="${esc(i.unit)}" aria-label="單位"></td><td><input data-k="plan_qty" type="number" min="0" step="any" value="${i.plan_qty}" aria-label="計畫量"></td>
   <td><input data-k="done_qty" type="number" min="0" step="any" value="${i.done_qty}" aria-label="已完成／起算量"></td>
   <td><input data-k="start_month" type="month" value="${esc(i.start_month)}" aria-label="開始月"></td><td><input data-k="end_month" type="month" value="${esc(i.end_month)}" aria-label="結束月"></td>
   <td><select data-k="source" aria-label="完成量來源">${Object.entries(SRCN).map(([k, t]) => `<option value="${k}" ${k === i.source ? 'selected' : ''}>${t}</option>`).join('')}</select></td>
   <td><input data-k="activity" list="actList" value="${esc(i.activity)}" aria-label="AI 工序名稱"></td><td><input data-k="rate" type="number" min="0" step="any" value="${i.rate}" aria-label="每人時完成量"></td>
   <td><button class="btn o" data-rm>刪除</button></td></tr>`;
  const sm = (SD.D && SD.D.site.start_month) || new Date().toISOString().slice(0, 7);
  body(`<p>依工程預算或契約把工程拆成工項，填入權重（可用工程款比例）。系統依各工項的開始、結束月份<b>自動產生計畫 S 曲線</b>，並依完成量<b>概估目前實際進度</b>，每 10 分鐘更新一次。</p>
   <div class="scroll"><table class="wbsT"><thead><tr><th>工項</th><th>權重</th><th>單位</th><th>計畫量</th><th>已完成／起算量</th><th>開始月</th><th>結束月</th><th>完成量來源</th><th>AI 工序</th><th>每人時完成量</th><th></th></tr></thead><tbody id="wT">${W.items.map(row).join('')}</tbody></table></div>
   <datalist id="actList">${acts.map(a => `<option value="${esc(a.activity)}">`).join('')}</datalist>
   <div class="bar2"><button class="btn o" id="wAdd">新增工項</button><span class="hint" id="wSum"></span></div>
   <div class="box" style="margin-top:12px"><h4>完成量來源說明</h4>
   <p class="hint"><b>人工回報</b>：工地主管在儀表板直接回報累計完成量（如 %、m²、式）。<br>
   <b>混凝土澆置累計</b>：起算量 + 開始月份後每日澆置量（由門禁 / IoT 上傳的 concrete.done，例如預拌車地磅或出貨單）。<br>
   <b>AI 作業人時 × 生產力</b>：起算量 + AI 判識該工序的作業人時 × 每人時完成量。生產力可用過去估驗量 ÷ 同期人時推算。<br>
   近 7 天 AI 判識的作業人時：${acts.length ? acts.map(a => `${esc(a.activity)} ${a.hours} 人時`).join('、') : '尚無資料'}</p></div>
   <div class="bar2"><button class="btn" id="wSave">儲存並重算進度</button></div>`);
  const sum = () => { const t = [...$('wT').rows].reduce((s, r) => s + (parseFloat(r.querySelector('[data-k=weight]').value) || 0), 0); $('wSum').textContent = `共 ${$('wT').rows.length} 項，權重合計 ${+t.toFixed(2)}（不必等於 100，系統會換算比例）`; };
  sum();
  $('wT').addEventListener('input', sum);
  $('wT').addEventListener('click', e => { if (e.target.closest('[data-rm]')) { e.target.closest('tr').remove(); sum(); } });
  $('wAdd').addEventListener('click', () => { $('wT').insertAdjacentHTML('beforeend', row({ name: '', weight: 1, unit: '%', plan_qty: 100, done_qty: 0, start_month: sm, end_month: sm, source: 'manual', activity: '', rate: 0 })); sum(); });
  $('wSave').addEventListener('click', async () => {
    const items = [...$('wT').rows].map(r => {
      const g = k => r.querySelector(`[data-k=${k}]`).value.trim();
      return { id: r.dataset.id ? +r.dataset.id : null, name: g('name'), weight: +g('weight') || 0, unit: g('unit') || '式', plan_qty: +g('plan_qty'), done_qty: +g('done_qty') || 0,
        start_month: g('start_month'), end_month: g('end_month'), source: g('source'), activity: g('activity'), rate: +g('rate') || 0 };
    });
    const bad = items.find(i => !i.name || !(i.plan_qty > 0) || !i.start_month || !i.end_month);
    if (bad) return toast('資料不完整', `請確認每一列都有工項名稱、計畫量與起訖月份${bad.name ? `（${bad.name}）` : ''}`, 'm');
    try { await api('/api/wbs', { method: 'PUT', body: JSON.stringify(items) }); ok('工項已儲存，進度已重算'); SD.load(); wbs(); }
    catch (e) { fail(e); }
  });
}

/* ---------- 門禁 / IoT ---------- */
function data() {
  const sample = JSON.stringify({ workers_gate: 88, trades: { 鋼筋: 24, 模板: 21 }, equipment: [{ name: '塔吊 1', util: 88, status: 'running' }],
    materials: [{ name: '鋼筋 #8', stock: 9, unit: 't', daily_use: 3 }], concrete: { done: 126, plan: 180 }, weather: { wind: 9.2, temp: 24, desc: '多雲' },
    events: [{ level: 'info', message: '混凝土車第 18 車進場' }] }, null, 2);
  body(`<div class="box"><h4>連線狀態</h4>
   <p>最近一次收到門禁 / IoT 數據：<b>${when(S.edge.last_metrics)}</b><br>最近一次收到 AI 畫面：<b>${when(S.edge.last_detection)}</b><br>
   邊緣主機金鑰（EDGE_API_KEY）：${S.edge.key_set ? '已設定' : '<b class="dn">未設定，邊緣主機無法上傳</b>'}</p></div>
   <div class="box"><h4>上傳方式</h4>
   <p class="hint">方式一：門禁、風速計、地磅等系統的閘道程式把下列 JSON 寫成檔案，邊緣主機設定 <code class="k">METRICS_FILE</code> 後每 15 秒自動轉傳。<br>
   方式二：直接呼叫 <code class="k">POST ${esc(origin())}/api/ingest/metrics</code>，標頭 <code class="k">X-Edge-Key: 邊緣主機金鑰</code>。</p>
   <pre id="smp"></pre><div class="bar2"><button class="btn o" id="cpS">複製範例</button></div>
   <p class="hint">欄位說明：workers_gate 門禁在場人數；trades 各工種人數；equipment 機具（status：running 運轉、idle 閒置、stopped 停機；util 稼動率 %）；materials 材料（stock 庫存、daily_use 每日用量，系統計算可用天數）；concrete 當日澆置量與計畫量 m³（同時用於進度概估）；weather 天氣（wind 陣風 m/s，達停機值自動開風險）；events 自訂事件。所有欄位皆可省略。詳見《安裝操作說明書》第 8 章。</p></div>`);
  $('smp').textContent = sample;
  $('cpS').addEventListener('click', async () => { try { await navigator.clipboard.writeText(sample); $('cpS').textContent = '已複製'; } catch (e) { $('cpS').textContent = '請手動複製'; } });
}

/* ---------- 帳號 ---------- */
async function users() {
  const list = await api('/api/users');
  const me = SD.me;
  const opt = r => Object.entries(SD.ROLE_NAME).map(([k, v]) => `<option value="${k}" ${k === r ? 'selected' : ''}>${v}</option>`).join('');
  body(`<div class="scroll"><table class="stack"><thead><tr><th>帳號</th><th>名稱</th><th>角色</th><th>啟用</th><th>重設密碼</th></tr></thead><tbody id="uT">${list.map(u => `<tr data-uid="${u.id}"><td>${esc(u.username)}</td><td><input data-k="display_name" value="${esc(u.display_name)}" aria-label="名稱"></td><td><select data-k="role" aria-label="角色" ${u.id === me.id ? 'disabled' : ''}>${opt(u.role)}</select></td><td><input type="checkbox" data-k="active" ${u.active ? 'checked' : ''} ${u.id === me.id ? 'disabled' : ''} aria-label="啟用"></td><td><input type="password" data-k="password" placeholder="新密碼（8 碼以上）" autocomplete="new-password" aria-label="新密碼"></td></tr>`).join('')}</tbody></table></div>
   <div class="box" style="margin-top:12px"><h4>新增帳號</h4><form id="uf" class="fgrid"><div><label for="nu">帳號</label><input id="nu" required minlength="2"></div><div><label for="nd">名稱</label><input id="nd"></div><div><label for="nr">角色</label><select id="nr">${opt('viewer')}</select></div><div><label for="np">密碼（至少 8 碼）</label><input id="np" type="password" required minlength="8" autocomplete="new-password"></div><div><button class="btn">新增帳號</button></div></form></div>
   <p class="hint">管理員：系統設定、鏡頭設定；工地主管：處置風險、回報工項完成量；唯讀：業主、監造、分包商。</p>`);
  $('uT').addEventListener('change', async e => {
    const t = e.target, id = t.closest('tr').dataset.uid;
    const v = t.type === 'checkbox' ? t.checked : t.value;
    if (t.dataset.k === 'password' && v.length < 8) return toast('密碼太短', '至少 8 碼', 'm');
    try { await api('/api/users/' + id, { method: 'PATCH', body: JSON.stringify({ [t.dataset.k]: v }) }); ok(t.dataset.k === 'password' ? '密碼已重設' : '帳號已更新'); if (t.dataset.k === 'password') t.value = ''; }
    catch (err) { fail(err); }
  });
  $('uf').addEventListener('submit', async e => {
    e.preventDefault();
    try { await api('/api/users', { method: 'POST', body: JSON.stringify({ username: val('nu'), display_name: val('nd'), role: val('nr'), password: $('np').value }) }); ok('帳號已新增'); users(); }
    catch (err) { fail(err); }
  });
}
}
