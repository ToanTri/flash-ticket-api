const API_BASE = "http://localhost:8000/api/v1";
let token = localStorage.getItem("ft_token") || "";
let currentUser = null;
let toastTimer = null;

function showToast(msg, type = "info") {
  const el = document.getElementById("toast");
  const styles = {
    success: "bg-emerald-600 text-white border-emerald-500",
    warn: "bg-amber-500 text-white border-amber-400",
    error: "bg-rose-600 text-white border-rose-500",
    info: "bg-slate-900 text-white border-slate-700",
  };
  el.className = `fixed bottom-5 right-5 z-50 flex items-center gap-2 px-4 py-3 rounded-xl shadow-lg border text-xs font-semibold ${styles[type] || styles.info}`;
  el.textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3000);
}

function logApi(method, path, status, ms, detail) {
  const box = document.getElementById("apiLogs");
  const badge =
    status >= 200 && status < 300
      ? "bg-emerald-100 text-emerald-700 border-emerald-200"
      : status === 429
      ? "bg-amber-100 text-amber-800 border-amber-200"
      : "bg-rose-100 text-rose-700 border-rose-200";
  const line = document.createElement("div");
  line.className = "bg-white border border-slate-200/80 rounded-lg p-2.5 shadow-2xs";
  line.innerHTML = `
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-1.5">
        <span class="px-1.5 py-0.5 rounded border text-[10px] font-bold ${badge}">${status}</span>
        <span class="font-semibold text-slate-800">${method} ${path}</span>
      </div>
      <span class="text-[10px] text-slate-400">${ms}ms</span>
    </div>
    <div class="text-slate-500 text-[11px] mt-1 truncate">${detail}</div>
  `;
  box.prepend(line);
}

function clearLogs() {
  document.getElementById("apiLogs").innerHTML = "";
}

async function fetchMe() {
  if (!token) {
    renderAuthState();
    return;
  }
  const t0 = performance.now();
  const res = await fetch(`${API_BASE}/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
  const ms = Math.round(performance.now() - t0);
  if (!res.ok) {
    token = "";
    localStorage.removeItem("ft_token");
    currentUser = null;
    renderAuthState();
    return;
  }
  currentUser = await res.json();
  logApi("GET", "/auth/me", res.status, ms, `${currentUser.email} (${currentUser.role})`);
  renderAuthState();
  loadBookings();
}

function renderAuthState() {
  const badge = document.getElementById("userBadge");
  const authSec = document.getElementById("authSection");
  const adminPanel = document.getElementById("adminPanel");
  if (currentUser) {
    badge.classList.remove("hidden");
    badge.classList.add("flex");
    document.getElementById("userEmail").textContent = currentUser.email;
    document.getElementById("userRole").textContent = currentUser.role;
    authSec.classList.add("hidden");
    if (currentUser.role === "ADMIN") adminPanel.classList.remove("hidden");
    else adminPanel.classList.add("hidden");
  } else {
    badge.classList.add("hidden");
    badge.classList.remove("flex");
    authSec.classList.remove("hidden");
    adminPanel.classList.add("hidden");
    document.getElementById("bookingsList").innerHTML = `<p class="text-slate-400 py-4 text-center">\u0110\u0103ng nh\u1eadp \u0111\u1ec3 xem v\u00e9 c\u1ee7a b\u1ea1n.</p>`;
  }
}

async function loginWithCredentials(email, password) {
  const form = new URLSearchParams({ username: email, password });
  const t0 = performance.now();
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form,
  });
  const ms = Math.round(performance.now() - t0);
  const data = await res.json();
  logApi("POST", "/auth/login", res.status, ms, res.ok ? "JWT Token issued" : JSON.stringify(data.detail));
  if (res.ok) {
    token = data.access_token;
    localStorage.setItem("ft_token", token);
    showToast("\u0110\u0103ng nh\u1eadp th\u00e0nh c\u00f4ng!", "success");
    await fetchMe();
  } else {
    showToast(data.detail || "Sai th\u00f4ng tin \u0111\u0103ng nh\u1eadp", "error");
  }
}

function login() {
  loginWithCredentials(document.getElementById("emailInput").value.trim(), document.getElementById("passwordInput").value);
}

function quickAdminLogin() {
  loginWithCredentials("admin@flashticket.vn", "Admin@123");
}

async function register() {
  const email = document.getElementById("emailInput").value.trim();
  const password = document.getElementById("passwordInput").value;
  const t0 = performance.now();
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const ms = Math.round(performance.now() - t0);
  const data = await res.json();
  logApi("POST", "/auth/register", res.status, ms, res.ok ? `Created ${data.email}` : JSON.stringify(data.detail));
  if (res.ok) await loginWithCredentials(email, password);
  else showToast(data.detail || "Kh\u00f4ng th\u1ec3 \u0111\u0103ng k\u00fd", "error");
}

function logout() {
  token = "";
  currentUser = null;
  localStorage.removeItem("ft_token");
  renderAuthState();
  showToast("\u0110\u00e3 \u0111\u0103ng xu\u1ea5t", "info");
}

async function loadEvents() {
  const t0 = performance.now();
  const res = await fetch(`${API_BASE}/events`);
  const ms = Math.round(performance.now() - t0);
  const events = await res.json();
  document.getElementById("cacheMetric").innerHTML = `Ph&#7843;n h&#7891;i trong <span class="font-mono font-bold text-indigo-600">${ms}ms</span> &middot; Redis Cache-Aside (TTL 60s)`;
  logApi("GET", "/events", res.status, ms, `Loaded ${events.length} events`);

  const container = document.getElementById("eventsList");
  container.innerHTML = events.map(ev => {
    const pct = Math.round((ev.available_tickets / ev.total_tickets) * 100);
    const soldOut = ev.available_tickets <= 0;
    const barColor = soldOut ? "bg-rose-500" : pct <= 30 ? "bg-amber-500" : "bg-emerald-500";
    const borderAccent = soldOut ? "border-l-slate-300 opacity-85" : "border-l-indigo-600";
    return `
      <div class="bg-white border border-slate-200 border-l-4 ${borderAccent} rounded-2xl p-4 sm:p-5 shadow-2xs hover:shadow-md transition-all space-y-3.5">
        <div class="flex items-start justify-between gap-3">
          <div class="space-y-1">
            <span class="inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-mono font-bold uppercase tracking-wider ${soldOut ? "bg-rose-50 text-rose-600" : "bg-indigo-50 text-indigo-700"}">
              ${soldOut ? "SOLD OUT" : `FLASH SALE #${ev.id}`}
            </span>
            <h3 class="font-bold text-base text-slate-900 leading-snug">${ev.title}</h3>
          </div>
          <div class="text-right shrink-0">
            <div class="font-mono font-extrabold text-base text-indigo-600">${ev.price.toLocaleString("vi-VN")} &#8363;</div>
            <div class="text-[11px] text-slate-400">/ 1 v&eacute;</div>
          </div>
        </div>

        <div class="space-y-1.5">
          <div class="flex justify-between text-xs">
            <span class="text-slate-500 font-medium">V&eacute; c&ograve;n l&#7841;i</span>
            <span class="font-mono font-bold ${soldOut ? "text-rose-600" : "text-slate-800"}">${ev.available_tickets} / ${ev.total_tickets} v&eacute;</span>
          </div>
          <div class="w-full bg-slate-100 rounded-full h-2 overflow-hidden">
            <div class="${barColor} h-2 rounded-full transition-all duration-300" style="width: ${pct}%"></div>
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-dashed border-slate-200">
          <button onclick="bookTicket(${ev.id})" ${soldOut ? "disabled" : ""} class="px-4 py-2 rounded-xl text-xs font-bold transition ${soldOut ? "bg-slate-100 text-slate-400 cursor-not-allowed" : "bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm shadow-indigo-600/20"}">
            ${soldOut ? "H\u1ebft v\u00e9 (409)" : "\u0110\u1eb7t 1 v\u00e9 ngay"}
          </button>
          <button onclick="spamBookings(${ev.id})" class="px-3.5 py-2 rounded-xl bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200/80 text-xs font-semibold transition">
            &#9889; Test Spam 7x (Rate Limit 429)
          </button>
        </div>
      </div>
    `;
  }).join("");
}

async function handleCreateEvent() {
  const title = document.getElementById("evTitle").value.trim();
  const total_tickets = Number(document.getElementById("evTickets").value);
  const price = Number(document.getElementById("evPrice").value);
  if (!title) return showToast("Vui l\u00f2ng nh\u1eadp t\u00ean s\u1ef1 ki\u1ec7n", "warn");

  const t0 = performance.now();
  const res = await fetch(`${API_BASE}/events`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ title, total_tickets, price }),
  });
  const ms = Math.round(performance.now() - t0);
  const data = await res.json();
  logApi("POST", "/events", res.status, ms, res.ok ? `Created "${data.title}"` : JSON.stringify(data.detail));
  if (res.ok) {
    document.getElementById("evTitle").value = "";
    showToast("\u0110\u00e3 m\u1edf b\u00e1n s\u1ef1 ki\u1ec7n m\u1edbi!", "success");
    loadEvents();
  }
}

async function bookTicket(eventId, silent = false) {
  if (!token) {
    if (!silent) showToast("Vui l\u00f2ng \u0111\u0103ng nh\u1eadp tr\u01b0\u1edbc khi \u0111\u1eb7t v\u00e9!", "warn");
    return;
  }
  const t0 = performance.now();
  const res = await fetch(`${API_BASE}/bookings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ event_id: eventId, quantity: 1 }),
  });
  const ms = Math.round(performance.now() - t0);
  const data = await res.json();
  logApi("POST", "/bookings", res.status, ms, res.ok ? `Booked ticket #${data.id}` : JSON.stringify(data.detail));
  if (!silent) {
    if (res.ok) showToast(`\u0110\u1eb7t v\u00e9 th\u00e0nh c\u00f4ng (#${data.id})!`, "success");
    else if (res.status === 429) showToast("B\u1ecb ch\u1eb7n 429: V\u01b0\u1ee3t qu\u00e1 5 l\u1ea7n/10s!", "warn");
    else showToast(data.detail || "H\u1ebft v\u00e9 (409)", "error");
  }
  loadEvents();
  if (res.ok) loadBookings();
}

async function spamBookings(eventId) {
  if (!token) return showToast("Vui l\u00f2ng \u0111\u0103ng nh\u1eadp tr\u01b0\u1edbc!", "warn");
  await Promise.all(Array.from({ length: 7 }, () => bookTicket(eventId, true)));
  showToast("\u0110\u00e3 b\u1eafn 7 request \u0111\u1ed3ng th\u1eddi - xem k\u1ebft qu\u1ea3 201/429 \u1edf Log!", "info");
}

async function loadBookings() {
  if (!token) return;
  const res = await fetch(`${API_BASE}/bookings`, { headers: { Authorization: `Bearer ${token}` } });
  if (!res.ok) return;
  const list = await res.json();
  const box = document.getElementById("bookingsList");
  if (!list.length) {
    box.innerHTML = `<p class="text-slate-400 py-4 text-center">Ch\u01b0a c\u00f3 v\u00e9 n\u00e0o \u0111\u01b0\u1ee3c \u0111\u1eb7t.</p>`;
    return;
  }
  box.innerHTML = list.map(b => `
    <div class="bg-slate-50 border border-slate-200/90 rounded-xl p-3 flex items-center justify-between gap-2">
      <div>
        <div class="flex items-center gap-1.5">
          <span class="font-mono font-bold text-indigo-600">#${b.id}</span>
          <span class="font-semibold text-slate-800">S&#7921; ki&#7879;n #${b.event_id}</span>
          <span class="text-slate-400">&middot; ${b.quantity} v&eacute;</span>
        </div>
        <div class="text-slate-500 text-[11px] mt-0.5">${b.user_email}</div>
      </div>
      <span class="px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200 font-mono text-[10px] font-bold">${b.status}</span>
    </div>
  `).join("");
}

loadEvents();
fetchMe();

