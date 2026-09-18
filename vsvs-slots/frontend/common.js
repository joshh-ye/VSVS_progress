/* Shared helpers for all three pages (student, teacher, control). */
const API = window.API_BASE_URL || `${location.protocol}//${location.hostname}:8000`;
const AUTH_KEY = "vsvs_auth";

let auth = null;
try { auth = JSON.parse(localStorage.getItem(AUTH_KEY) || "null"); } catch (e) { auth = null; }

function setAuth(a) {
  auth = a;
  try { a ? localStorage.setItem(AUTH_KEY, JSON.stringify(a)) : localStorage.removeItem(AUTH_KEY); } catch (e) {}
}

// Turn FastAPI error bodies (string detail, or a list of validation errors)
// into one friendly sentence.
const FIELD_LABELS = { email: "Email", password: "Password", confirm_password: "Confirm password", name: "Name", passcode: "Passcode",
  school: "School", day: "Date", start_time: "Start time", end_time: "End time", capacity: "Capacity" };
function errorText(body, fallback) {
  const d = body && body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d.map(e => {
      const field = e.loc ? e.loc[e.loc.length - 1] : "";
      const label = FIELD_LABELS[field] || field;
      let msg = e.msg || "invalid value";
      if (field === "email") msg = "please enter a valid email address";
      else if (msg.startsWith("Value error, ")) msg = msg.slice(13);
      else if (msg.startsWith("String should have at least")) msg = msg.replace("String should have at least", "must be at least");
      else if (msg.startsWith("Input should be")) msg = "please fill this in";
      else if (msg === "Field required") msg = "is required";
      return label ? `${label}: ${msg}` : msg;
    }).join(". ");
  }
  return fallback || "Something went wrong. Please try again.";
}

async function api(path, opts = {}) {
  opts.headers = Object.assign(
    opts.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    auth ? { Authorization: "Bearer " + auth.token } : {},
    opts.headers || {}
  );
  if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  let r;
  try { r = await fetch(API + path, opts); }
  catch (e) { throw new Error("Can't reach the server. Is it running?"); }
  if (r.status === 204) return null;
  const body = await r.json().catch(() => ({}));
  if (r.status === 401 && auth) { setAuth(null); location.hash = ""; location.reload(); }
  if (!r.ok) throw new Error(errorText(body, r.statusText));
  return body;
}

function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

// ---- date/time formatting (all times are naive local, as stored)
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
function parseDate(s) { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); }
function parseDT(s) { const d = parseDate(s); const t = s.slice(11, 16); if (t) { const [h, m] = t.split(":").map(Number); d.setHours(h, m, 0, 0); } return d; }
function fmtDate(s, opts) { const d = typeof s === "string" ? parseDate(s) : s; return d.toLocaleDateString(undefined, opts || { weekday: "short", month: "short", day: "numeric" }); }
function fmtLongDate(s) { return fmtDate(s, { weekday: "long", month: "long", day: "numeric" }); }
function fmtTime(t) { // "10:00:00" -> "10:00 AM"
  const [h, m] = t.split(":").map(Number); const ap = h < 12 ? "AM" : "PM"; const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, "0")} ${ap}`;
}
function fmtRange(a, b) { return `${fmtTime(a)} – ${fmtTime(b)}`; }
function fmtStamp(iso) { // UTC timestamp from the server -> local "September 15, 2026 at 8:14 AM"
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  return d.toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" }) + " at " +
    d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}
function isoDate(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function minsLabel(min) { const h = Math.floor(min / 60), m = min % 60; const ap = h < 12 ? "AM" : "PM"; const h12 = h % 12 === 0 ? 12 : h % 12; return m ? `${h12}:${String(m).padStart(2, "0")} ${ap}` : `${h12} ${ap}`; }

// ---- status vocabulary shown to people
const STATUS_LABEL = { available: "Available", conflict: "Conflict", assigned: "Assigned", waitlisted: "Waitlisted", full: "Full · waitlist", unknown: "Import calendar to check", requested: "Requested" };
function statusBadge(s) { return `<span class="badge ${s}">${STATUS_LABEL[s] || s}</span>`; }

// ---- toast
let toastTimer;
function toast(msg, bad) {
  let el = document.getElementById("toast");
  if (!el) { el = document.createElement("div"); el.id = "toast"; el.className = "toast"; document.body.appendChild(el); }
  el.textContent = msg; el.className = "toast show" + (bad ? " bad" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("show"), bad ? 6000 : 3500);
}

// Send each role to its own app.
const ROLE_HOME = { student: "/index.html", teacher: "/teacher.html", control: "/control.html" };
function redirectToRoleHome(role) { const p = ROLE_HOME[role]; if (p && !location.pathname.endsWith(p) && !(p === "/index.html" && location.pathname === "/")) location.href = p; }
function logout() { setAuth(null); location.hash = ""; location.reload(); }
