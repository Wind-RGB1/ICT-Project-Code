/* 智慧养老守护云 · 前端公共脚本（原生 JS，无构建、无 CDN） */

const API = {
  async request(method, path, body) {
    const opts = { method, headers: {} };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { /* 非 JSON 响应 */ }
    if (!res.ok) {
      let msg = "HTTP " + res.status;
      if (data && data.detail) {
        msg = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
      throw new Error(msg);
    }
    return data;
  },
  get(path) { return this.request("GET", path); },
  post(path, body) { return this.request("POST", path, body === undefined ? {} : body); },
};

/* ---------- 小工具 ---------- */
function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function toast(msg, type) {
  let box = document.getElementById("toast");
  if (!box) {
    box = document.createElement("div");
    box.id = "toast";
    document.body.appendChild(box);
  }
  const el = document.createElement("div");
  el.className = "t" + (type ? " " + type : "");
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

function fmtTime(iso) {
  if (!iso) return "-";
  // "2026-12-01T17:40:45" → "12-01 17:40:45"
  const s = String(iso).replace("T", " ");
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})[ ](\d{2}:\d{2}:\d{2})/);
  return m ? `${m[2]}-${m[3]} ${m[4]}` : s;
}

function fmtSec(sec) {
  if (sec === null || sec === undefined) return "-";
  const n = Number(sec);
  if (Number.isNaN(n)) return "-";
  if (n < 60) return n.toFixed(1) + " 秒";
  if (n < 3600) return (n / 60).toFixed(1) + " 分钟";
  return (n / 3600).toFixed(1) + " 小时";
}

const LEVEL_TEXT = { 0: "正常", 1: "一级·提醒", 2: "二级·关注", 3: "三级·紧急" };
function levelBadge(level) {
  const lv = Number(level) || 0;
  return `<span class="badge lv${lv}">${LEVEL_TEXT[lv] || "未知"}</span>`;
}

const STATUS_TEXT = {
  pending: ["待接单", "orange"],
  accepted: ["已接单", "blue"],
  arrived: ["已到场", "blue"],
  closed: ["已关闭", "green"],
};
function statusBadge(st) {
  const p = STATUS_TEXT[st] || [st || "-", "gray"];
  return `<span class="badge ${p[1]}">${p[0]}</span>`;
}

const TYPE_TEXT = {
  fall_detected: "疑似跌倒",
  static_too_long: "长时间静止",
  no_motion: "无活动",
  night_wander: "夜间离床",
  activity: "正常活动",
};
function typeText(t) { return TYPE_TEXT[t] || t || "-"; }

const AREA_TEXT = {
  living_room: "客厅", bedroom: "卧室", bathroom: "卫生间", kitchen: "厨房", unknown: "室内",
};
function areaText(a) { return AREA_TEXT[a] || a || "-"; }

function maskName(name) {
  const s = String(name || "");
  return s ? s.slice(0, 1) + "**" : "老人";
}

function todayStr() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/* 顶栏当前页高亮 */
document.addEventListener("DOMContentLoaded", function () {
  const file = location.pathname.split("/").pop() || "index.html";
  document.querySelectorAll(".topbar nav a").forEach((a) => {
    const href = a.getAttribute("href") || "";
    if (href.endsWith(file)) a.classList.add("active");
  });
});
