// HearU PWA: 백엔드(/api, /ws/events)와 같은 주소에서 제공된다.
"use strict";

const SOUND = {
  FIRE:     { ko: "화재경보기", icon: "🔥", vib: [800, 200, 800, 200, 800, 200, 800] },
  BABY_CRY: { ko: "아기 울음",  icon: "👶", vib: [400, 200, 400, 200, 400] },
  DOORBELL: { ko: "초인종",     icon: "🔔", vib: [200, 100, 200] },
  KNOCK:    { ko: "문 두드림",  icon: "🚪", vib: [100, 80, 100, 80, 100] },
  CALL:     { ko: "사람 호출",  icon: "🗣️", vib: [300, 150, 300] },
  UNKNOWN:  { ko: "기타",       icon: "❔", vib: [] },
};
const ALERT_LABELS = ["FIRE", "BABY_CRY", "DOORBELL", "KNOCK", "CALL"];
const $ = (s) => document.querySelector(s);

const st = { settings: null, events: [], filter: null, showing: null, queue: [] };

// ---------- 공통 ----------
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}
function time(iso, withDate = false) {
  const d = new Date(iso);
  const t = d.toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" });
  return withDate ? `${d.getMonth() + 1}월 ${d.getDate()}일 ${t}` : t;
}
function ago(iso) {
  const s = Math.round((Date.now() - new Date(iso)) / 1000);
  if (s < 60) return "방금";
  if (s < 3600) return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return time(iso, true);
}
function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), 2500);
}
function color(label) { return `var(--${label})`; }
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }

// ---------- 탭 ----------
function showTab(name) {
  document.querySelectorAll(".bottom-nav button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== `tab-${name}`));
  if (name === "history") loadHistory();
  if (name === "settings") loadQR();
  history.replaceState(null, "", `#${name}`);
}
document.querySelectorAll(".bottom-nav button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));

// ---------- 이벤트 표시 ----------
function eventItem(e, { ackBtn = false, feedbackBtn = false } = {}) {
  const s = SOUND[e.label] || SOUND.UNKNOWN;
  const li = document.createElement("li");
  li.className = "ev"; li.style.setProperty("--c", color(e.label));
  const tags = [
    e.level === "WEAK" ? `<span class="tag weak">약한 알림</span>` : "",
    e.acknowledged ? `<span class="tag done">✓ 확인함</span>` : "",
    e.feedback_label ? `<span class="tag fb">${e.feedback_label === e.label ? "맞음" : "신고: " + esc(SOUND[e.feedback_label]?.ko)}</span>` : "",
    e.is_test ? `<span class="tag">테스트</span>` : "",
  ].join("");
  li.innerHTML = `
    <div class="icon" aria-hidden="true">${s.icon}</div>
    <div class="body">
      <div class="name">${esc(e.ko || s.ko)}</div>
      <div class="meta">${time(e.detected_at, true)} · 신뢰도 ${Math.round(e.confidence * 100)}%</div>
      <div class="tags">${tags}</div>
    </div>
    <div class="actions"></div>`;
  const act = li.querySelector(".actions");
  if (ackBtn && !e.acknowledged) {
    const b = document.createElement("button"); b.className = "btn small"; b.textContent = "확인";
    b.onclick = () => ack(e.event_id); act.append(b);
  }
  if (feedbackBtn && !e.feedback_label) {
    const b = document.createElement("button"); b.className = "btn ghost small"; b.textContent = "잘못 분류";
    b.onclick = () => feedback(e); act.append(b);
  }
  return li;
}

function renderHome() {
  const last = st.events[0];
  const box = $("#last-event");
  if (last) {
    const s = SOUND[last.label] || SOUND.UNKNOWN;
    box.style.setProperty("--c", color(last.label));
    box.innerHTML = `<div class="icon" aria-hidden="true">${s.icon}</div>
      <div><p class="name">${esc(last.ko || s.ko)}</p>
      <p class="meta">${ago(last.detected_at)} (${time(last.detected_at)}) · 신뢰도 ${Math.round(last.confidence * 100)}%</p></div>`;
  }
  $("#today-count").textContent = st.events.filter((e) => e.detected_at.startsWith(today())).length;
}

function renderAlerts() {
  const list = $("#alert-list"); list.innerHTML = "";
  const open = st.events.filter((e) => !e.acknowledged).sort((a, b) => a.priority - b.priority || b.detected_at.localeCompare(a.detected_at));
  open.forEach((e) => list.append(eventItem(e, { ackBtn: true })));
  $("#alert-empty").hidden = open.length > 0;
  const badge = $("#badge"); badge.hidden = !open.length; badge.textContent = open.length;
}

async function loadRecent() {
  st.events = await api("/api/events?limit=100");
  renderHome(); renderAlerts();
}

// ---------- 기록 ----------
function renderChips() {
  const box = $("#hist-chips"); box.innerHTML = "";
  [null, ...ALERT_LABELS].forEach((l) => {
    const b = document.createElement("button");
    b.className = "chip"; b.setAttribute("aria-pressed", st.filter === l);
    b.textContent = l ? `${SOUND[l].icon} ${SOUND[l].ko}` : "전체";
    b.onclick = () => { st.filter = l; renderChips(); loadHistory(); };
    box.append(b);
  });
}
async function loadHistory() {
  const q = new URLSearchParams({ limit: 200 });
  if ($("#hist-date").value) q.set("date", $("#hist-date").value);
  if (st.filter) q.set("label", st.filter);
  const rows = await api(`/api/events?${q}`);
  const list = $("#history-list"); list.innerHTML = "";
  rows.forEach((e) => list.append(eventItem(e, { feedbackBtn: true })));
  $("#history-empty").hidden = rows.length > 0;
}
$("#hist-date").addEventListener("change", loadHistory);

async function feedback(e) {
  const dlg = document.createElement("dialog");
  dlg.innerHTML = `<h3>실제로 무슨 소리였나요?</h3>
    <p class="muted small">알려 주시면 다음 학습에 반영해요.</p>
    <div class="opts">
      <button class="btn" value="__ok">✅ ${esc(SOUND[e.label].ko)} 맞아요</button>
      ${Object.keys(SOUND).filter((l) => l !== e.label).map((l) => `<button class="btn" value="${l}">${SOUND[l].icon} ${SOUND[l].ko}</button>`).join("")}
    </div>
    <button class="btn ghost" value="">취소</button>`;
  document.body.append(dlg); dlg.showModal();
  const v = await new Promise((res) => dlg.addEventListener("click", (ev) => ev.target.value !== undefined && res(ev.target.value)));
  dlg.remove();
  if (!v) return;
  await api(`/api/events/${e.event_id}/feedback`, { method: "POST",
    body: JSON.stringify(v === "__ok" ? { is_correct: true } : { is_correct: false, correct_label: v }) });
  toast("알려 주셔서 고마워요"); loadHistory(); loadRecent();
}

// ---------- 확인 ----------
async function ack(id) {
  await api(`/api/events/${id}/ack`, { method: "POST" });
  const e = st.events.find((x) => x.event_id === id); if (e) e.acknowledged = true;
  renderAlerts();
}

// ---------- 전체 화면 알림 ----------
function alertNow(e) {
  // 더 중요한(우선순위 숫자가 작은) 알림이 떠 있으면 덮지 않고 대기열에 넣는다 (예: 화재 중 초인종)
  if (st.showing && st.showing.priority <= e.priority) { st.queue.push(e); return; }
  if (st.showing) st.queue.unshift(st.showing);
  st.showing = e;
  const s = SOUND[e.label] || SOUND.UNKNOWN;
  const ov = $("#overlay");
  ov.style.setProperty("--c", color(e.label));
  $("#ov-icon").textContent = s.icon;
  $("#ov-name").textContent = e.ko || s.ko;
  $("#ov-meta").textContent = `${time(e.detected_at)} · 신뢰도 ${Math.round(e.confidence * 100)}%` +
    (e.level === "WEAK" ? " · 확실하지 않음" : "") + (e.is_test ? " · 테스트" : "");
  ov.hidden = false; $("#ov-ack").focus();
  if (st.settings?.vibrate && navigator.vibrate) navigator.vibrate(s.vib);
  document.title = `${s.icon} ${e.ko || s.ko} - HearU`;
  if (document.hidden && "Notification" in window && Notification.permission === "granted") {
    new Notification(`${s.icon} ${e.ko || s.ko}`, { body: `신뢰도 ${Math.round(e.confidence * 100)}%`, tag: e.label });
  }
}
$("#ov-ack").addEventListener("click", async () => {
  const e = st.showing; st.showing = null; $("#overlay").hidden = true; document.title = "HearU";
  if (navigator.vibrate) navigator.vibrate(0);
  if (e) await ack(e.event_id).catch(() => {});
  st.queue.sort((a, b) => a.priority - b.priority);
  const next = st.queue.shift(); if (next) alertNow(next);
});

// ---------- 설정 ----------
function renderSettings() {
  const s = st.settings; if (!s) return;
  const box = $("#set-labels"); box.innerHTML = "";
  ALERT_LABELS.forEach((l) => {
    const lab = document.createElement("label"); lab.className = "toggle";
    lab.innerHTML = `<span>${SOUND[l].icon} ${SOUND[l].ko}</span><input type="checkbox" ${s.enabled_labels.includes(l) ? "checked" : ""}><i></i>`;
    lab.querySelector("input").onchange = (ev) => {
      const set = new Set(st.settings.enabled_labels); ev.target.checked ? set.add(l) : set.delete(l);
      saveSettings({ enabled_labels: [...set] });
    };
    box.append(lab);
  });
  const pct = Math.round(s.confidence_threshold * 100);
  $("#set-threshold").value = pct; $("#set-threshold-val").textContent = `${pct}%`;
  $("#set-vibrate").checked = s.vibrate; $("#set-night").checked = s.night_mode;
  document.body.classList.toggle("night", s.night_mode);
}
async function saveSettings(patch) {
  st.settings = await api("/api/settings", { method: "PUT", body: JSON.stringify(patch) });
  renderSettings(); toast("저장했어요");
}
$("#set-threshold").addEventListener("input", (e) => ($("#set-threshold-val").textContent = `${e.target.value}%`));
$("#set-threshold").addEventListener("change", (e) => saveSettings({ confidence_threshold: e.target.value / 100 }));
$("#set-vibrate").addEventListener("change", (e) => saveSettings({ vibrate: e.target.checked }));
$("#set-night").addEventListener("change", (e) => saveSettings({ night_mode: e.target.checked }));

function renderTestButtons() {
  const box = $("#test-buttons");
  ALERT_LABELS.forEach((l) => {
    const b = document.createElement("button"); b.className = "btn"; b.style.setProperty("--c", color(l));
    b.textContent = `${SOUND[l].icon} ${SOUND[l].ko}`;
    b.onclick = () => api("/api/test-alert", { method: "POST", body: JSON.stringify({ label: l }) }).catch((e) => toast(e.message));
    box.append(b);
  });
}
async function loadQR() {
  const s = await api("/api/status").catch(() => null);
  const url = s?.urls?.[0] || location.origin;
  $("#qr").src = `/api/qr?url=${encodeURIComponent(url)}`;
  $("#qr-url").textContent = `${url} (같은 Wi-Fi에서 접속)`;
}

// ---------- 연결 상태 ----------
function setConn(server, ai) {
  const c = $("#conn");
  c.className = "conn " + (server && ai ? "ok" : server ? "" : "bad");
  c.querySelector(".conn-text").textContent = !server ? "서버 연결 끊김" : ai ? "듣는 중" : "장치 대기 중";
  $("#st-server").textContent = server ? "연결됨" : "끊김"; $("#st-server").className = server ? "ok" : "bad";
  $("#st-ai").textContent = ai ? "연결됨 · 듣는 중" : "연결 안 됨"; $("#st-ai").className = ai ? "ok" : "bad";
}

// ---------- WebSocket (자동 재연결) ----------
let ws, retry = 0, pingTimer;
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/events`);
  ws.onopen = () => { retry = 0; loadRecent(); pingTimer = setInterval(() => ws.readyState === 1 && ws.send("ping"), 20000); };
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.type === "hello") { st.settings = msg.settings; renderSettings(); setConn(true, msg.status.ai_connected); }
    if (msg.type === "status") setConn(true, msg.status.ai_connected);
    if (msg.type === "settings") { st.settings = msg.settings; renderSettings(); }
    if (msg.type === "ack") { const e = st.events.find((x) => x.event_id === msg.event_id); if (e) e.acknowledged = true; renderAlerts(); }
    if (msg.type === "event") {
      st.events.unshift(msg.event); renderHome(); renderAlerts(); alertNow(msg.event);
    }
  };
  ws.onclose = () => {
    clearInterval(pingTimer); setConn(false, false);
    setTimeout(connect, Math.min(1000 * 2 ** retry++, 15000));   // 1, 2, 4 … 최대 15초
  };
}

// ---------- 시작 ----------
renderChips(); renderTestButtons();
showTab((location.hash || "#home").slice(1));
connect();
setInterval(renderHome, 30000);                                      // '몇 분 전' 갱신
if ("Notification" in window && Notification.permission === "default") {
  document.addEventListener("click", () => Notification.requestPermission(), { once: true });
}
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
