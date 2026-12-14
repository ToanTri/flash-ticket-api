const API_BASE = "http://localhost:8000/api/v1";
let token = localStorage.getItem("ft_token") || "";
let userEmail = localStorage.getItem("ft_email") || "";
let toastTimer = null;
let cachedBookings = [];
let lastIdemState = {};

function showToast(msg, type = "info") {
  const el = document.getElementById("toast");
  const styles = {
    success: "bg-emerald-600 text-white border-emerald-500",
    warn: "bg-amber-500 text-white border-amber-400",
    error: "bg-rose-600 text-white border-rose-500",
    info: "bg-slate-800 text-white border-slate-700",
  };
  el.className = `fixed top-5 right-5 z-50 max-w-md px-4 py-3 rounded-xl shadow-lg border text-sm font-medium ${styles[type] || styles.info}`;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 4000);
}

function appendLog(title, status, detailObj, badgeColor = "bg-emerald-500/20 text-emerald-300 border-emerald-500/40") {
  const container = document.getElementById("apiLogs");
  const timeStr = new Date().toLocaleTimeString("vi-VN");
  const card = document.createElement("div");
  card.className = "p-3 rounded-xl bg-slate-800/90 border border-slate-700 space-y-1.5";
  card.innerHTML = `
    <div class="flex items-center justify-between gap-2">
      <span class="font-semibold text-white">${title}</span>
      <span class="px-2 py-0.5 rounded border text-[11px] font-bold ${badgeColor}">${status}</span>
    </div>
    <div class="text-[11px] text-slate-400">${timeStr}</div>
    <pre class="text-[11px] text-slate-200 whitespace-pre-wrap break-all bg-slate-950/70 p-2 rounded-lg border border-slate-800">${JSON.stringify(detailObj, null, 2)}</pre>
  `;
  container.prepend(card);
}

function clearLogs() {
  document.getElementById("apiLogs").innerHTML = "";
}

function authHeaders(extra = {}) {
  return token ? { Authorization: `Bearer ${token}`, ...extra } : { ...extra };
}

function updateUserUI() {
  const badge = document.getElementById("userBadgeArea");
  const adminPanel = document.getElementById("adminPanel");
  if (!token) {
    badge.innerHTML = `<span class="text-slate-500">Chưa đăng nhập</span>`;
    adminPanel.classList.add("hidden");
    return;
  }
  const isAdmin = userEmail === "admin@flashticket.vn";
  badge.innerHTML = `
    <span class="px-2.5 py-1 rounded-lg ${isAdmin ? "bg-indigo-100 text-indigo-800" : "bg-emerald-100 text-emerald-800"} text-xs font-bold">
      ${isAdmin ? "ADMIN" : "CUSTOMER"}
    </span>
    <span class="font-medium text-slate-700">${userEmail}</span>
    <button onclick="logout()" class="px-3 py-1 rounded-lg bg-slate-100 hover:bg-rose-100 hover:text-rose-700 text-slate-600 text-xs font-semibold transition cursor-pointer">
      Đăng xuất
    </button>
  `;
  if (isAdmin) {
    adminPanel.classList.remove("hidden");
  } else {
    adminPanel.classList.add("hidden");
  }
}

function logout() {
  token = "";
  userEmail = "";
  localStorage.removeItem("ft_token");
  localStorage.removeItem("ft_email");
  cachedBookings = [];
  updateUserUI();
  renderBookings();
  showToast("Đã đăng xuất", "info");
}

async function loginWithCredentials(email, password) {
  const form = new URLSearchParams();
  form.append("username", email);
  form.append("password", password);
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form,
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.detail || "Đăng nhập thất bại", "error");
    return false;
  }
  token = data.access_token;
  userEmail = email;
  localStorage.setItem("ft_token", token);
  localStorage.setItem("ft_email", userEmail);
  updateUserUI();
  showToast(`Xin chào ${email}`, "success");
  appendLog("POST /auth/login", "200 OK", { email, role: email === "admin@flashticket.vn" ? "ADMIN" : "CUSTOMER" });
  await refreshAll();
  return true;
}

async function quickLoginAdmin() {
  await loginWithCredentials("admin@flashticket.vn", "Admin@123");
}

async function quickRegisterCustomer() {
  const rand = Math.random().toString(36).substring(2, 7);
  const email = `khach_${rand}@flashticket.vn`;
  const password = "Password@123";
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (res.ok) {
    appendLog("POST /auth/register", "201 Created", { email });
    await loginWithCredentials(email, password);
  } else {
    const err = await res.json();
    showToast(err.detail || "Lỗi tạo tài khoản", "error");
  }
}

async function handleManualAuth(e) {
  e.preventDefault();
  const action = e.target.dataset.action || "login";
  const email = document.getElementById("authEmail").value.trim();
  const password = document.getElementById("authPassword").value;
  if (action === "register") {
    const res = await fetch(`${API_BASE}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Đăng ký thất bại", "error");
      return;
    }
    showToast("Đăng ký thành công, đang đăng nhập...", "success");
  }
  await loginWithCredentials(email, password);
}

async function handleCreateEvent(e) {
  e.preventDefault();
  const title = document.getElementById("evTitle").value.trim();
  const total_tickets = Number(document.getElementById("evTickets").value);
  const price = Number(document.getElementById("evPrice").value);

  const res = await fetch(`${API_BASE}/events`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ title, total_tickets, price }),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.detail || "Không thể tạo sự kiện", "error");
    return;
  }
  document.getElementById("evTitle").value = "";
  showToast(`Đã mở bán: ${data.title}`, "success");
  appendLog("POST /events (Admin)", "201 Created", data);
  await loadEvents();
}

async function loadEvents() {
  const res = await fetch(`${API_BASE}/events`);
  const events = await res.json();
  const container = document.getElementById("eventsList");
  if (!events.length) {
    container.innerHTML = `<p class="text-sm text-slate-400">Chưa có sự kiện nào.</p>`;
    return;
  }

  container.innerHTML = events.map((ev) => {
    const pct = ev.total_tickets > 0 ? Math.round((ev.available_tickets / ev.total_tickets) * 100) : 0;
    const soldOut = ev.available_tickets <= 0;
    const savedKey = lastIdemState[ev.id]?.key || `idem-ev${ev.id}-${Math.random().toString(36).substring(2, 7)}`;
    lastIdemState[ev.id] = { key: savedKey };

    return `
      <div class="p-4 rounded-2xl border ${soldOut ? "border-rose-200 bg-rose-50/30" : "border-slate-200 bg-slate-50/50"} space-y-3.5">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <span class="text-[11px] font-bold uppercase tracking-wider text-indigo-600">Sự kiện #${ev.id}</span>
            <h3 class="text-base font-bold text-slate-900">${ev.title}</h3>
            <p class="text-xs text-slate-600 mt-0.5">Giá vé: <span class="font-semibold text-slate-900">${Number(ev.price).toLocaleString("vi-VN")} đ</span></p>
          </div>
          <div class="text-right">
            <span class="px-2.5 py-1 rounded-lg text-xs font-bold ${soldOut ? "bg-rose-100 text-rose-700" : "bg-emerald-100 text-emerald-800"}">
              Còn ${ev.available_tickets} / ${ev.total_tickets} vé
            </span>
          </div>
        </div>

        <div class="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
          <div class="h-full ${soldOut ? "bg-rose-500" : "bg-emerald-500"} transition-all" style="width: ${pct}%"></div>
        </div>

        <!-- Controls Grid -->
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Số lượng vé (1-5)</label>
            <input id="qty-${ev.id}" type="number" min="1" max="5" value="1" class="w-full px-3 py-1.5 text-sm bg-white rounded-xl border border-slate-300" />
          </div>
          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">[Bài 1] Thời gian giữ chỗ (TTL)</label>
            <select id="ttl-${ev.id}" class="w-full px-3 py-1.5 text-sm bg-white rounded-xl border border-slate-300">
              <option value="15">15 giây (Test tự nhả vé nhanh)</option>
              <option value="300" selected>5 phút (300s - Chuẩn Production)</option>
            </select>
          </div>
        </div>

        <!-- Action Buttons: Bai 1 & Bai 3 -->
        <div class="flex flex-wrap gap-2">
          <button onclick="bookStandard(${ev.id})" class="flex-1 min-w-[170px] px-3.5 py-2 rounded-xl bg-amber-500 hover:bg-amber-600 text-white text-xs font-bold transition cursor-pointer">
            [Bài 1] Giữ vé (PENDING_PAYMENT)
          </button>
          <button onclick="bookFastTrack(${ev.id})" class="flex-1 min-w-[170px] px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold transition cursor-pointer">
            [Bài 3] Fast-Track (Redis Lua + Streams)
          </button>
        </div>

        <!-- Bai 2: Idempotency-Key Box -->
        <div class="p-3 rounded-xl bg-white border border-slate-200 space-y-2">
          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] font-bold text-slate-700">[Bài 2] Kiểm thử Idempotency-Key (Chống đặt trùng đơn)</span>
            <button onclick="regenerateIdemKey(${ev.id})" class="text-[11px] text-indigo-600 hover:underline font-semibold cursor-pointer">Đổi mã Key mới</button>
          </div>
          <input id="idem-${ev.id}" type="text" value="${savedKey}" class="w-full px-2.5 py-1 text-xs font-mono bg-slate-50 rounded-lg border border-slate-300" />
          <div class="flex flex-wrap gap-2">
            <button onclick="testIdempotencyRetry(${ev.id})" class="flex-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 text-white text-[11px] font-semibold transition cursor-pointer">
              Bắn 2 Request trùng Key (Retry)
            </button>
            <button onclick="testIdempotencyConflict(${ev.id})" class="flex-1 px-3 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[11px] font-semibold transition cursor-pointer">
              Test sai Payload cùng Key (409)
            </button>
          </div>
        </div>
      </div>
    `;
  }).join("");
}

function regenerateIdemKey(eventId) {
  const newKey = `idem-ev${eventId}-${Math.random().toString(36).substring(2, 8)}`;
  lastIdemState[eventId] = { key: newKey };
  const input = document.getElementById(`idem-${eventId}`);
  if (input) input.value = newKey;
}

function requireLogin() {
  if (!token) {
    showToast("Vui lòng bấm đăng nhập ở mục 1 trước!", "warn");
    return false;
  }
  return true;
}

async function bookStandard(eventId) {
  if (!requireLogin()) return;
  const quantity = Number(document.getElementById(`qty-${eventId}`).value || 1);
  const hold_seconds = Number(document.getElementById(`ttl-${eventId}`).value || 300);

  const res = await fetch(`${API_BASE}/bookings`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ event_id: eventId, quantity, hold_seconds, auto_confirm: false }),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.detail || "Đặt vé thất bại", "error");
    appendLog("POST /bookings (Bài 1)", `${res.status} Error`, data, "bg-rose-500/20 text-rose-300 border-rose-500/40");
    return;
  }
  showToast(`Đã giữ chỗ đơn #${data.id} (${hold_seconds}s)! Hãy thanh toán trước khi hết hạn.`, "success");
  appendLog(`POST /bookings (Giữ chỗ ${hold_seconds}s)`, "201 Created", data);
  await refreshAll();
}

async function bookFastTrack(eventId) {
  if (!requireLogin()) return;
  const quantity = Number(document.getElementById(`qty-${eventId}`).value || 1);
  const hold_seconds = Number(document.getElementById(`ttl-${eventId}`).value || 300);

  const res = await fetch(`${API_BASE}/bookings/fast-track`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ event_id: eventId, quantity, hold_seconds }),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.detail || "Hết vé trên Redis RAM!", "error");
    appendLog("POST /bookings/fast-track (Bài 3)", `${res.status} Blocked on RAM`, data, "bg-rose-500/20 text-rose-300 border-rose-500/40");
    return;
  }
  showToast(`Fast-Track 202 Accepted! RAM còn ${data.remaining_ram_stock} vé. Worker đang ghi DB...`, "success");
  appendLog("POST /bookings/fast-track (Lua + Streams)", "202 Accepted", data, "bg-indigo-500/20 text-indigo-300 border-indigo-500/40");
  setTimeout(refreshAll, 1300);
}

async function testIdempotencyRetry(eventId) {
  if (!requireLogin()) return;
  const quantity = Number(document.getElementById(`qty-${eventId}`).value || 1);
  const idemKey = document.getElementById(`idem-${eventId}`).value.trim();
  const payload = { event_id: eventId, quantity, hold_seconds: 300, auto_confirm: false };

  const headers = authHeaders({ "Content-Type": "application/json", "Idempotency-Key": idemKey });
  const r1 = await fetch(`${API_BASE}/bookings`, { method: "POST", headers, body: JSON.stringify(payload) });
  const d1 = await r1.json();

  const r2 = await fetch(`${API_BASE}/bookings`, { method: "POST", headers, body: JSON.stringify(payload) });
  const d2 = await r2.json();

  if (r1.ok && r2.ok && d1.id === d2.id) {
    showToast(`Idempotency OK! Cả 2 lần gọi đều trả về đúng đơn #${d1.id}, không trừ trùng vé.`, "success");
    appendLog(`Bài 2 Retry (Key: ${idemKey})`, "201 + 201 (Same ID)", {
      first_call_booking_id: d1.id,
      retry_call_booking_id: d2.id,
      result: "Chống trùng đơn thành công — chỉ trừ tồn kho 1 lần",
    });
  } else {
    showToast(d1.detail || d2.detail || "Lỗi kiểm thử Idempotency", "error");
    appendLog(`Bài 2 Retry (Key: ${idemKey})`, `${r1.status} / ${r2.status}`, { d1, d2 }, "bg-rose-500/20 text-rose-300 border-rose-500/40");
  }
  await refreshAll();
}

async function testIdempotencyConflict(eventId) {
  if (!requireLogin()) return;
  const quantity = Number(document.getElementById(`qty-${eventId}`).value || 1);
  const alteredQty = quantity < 5 ? quantity + 1 : 1;
  const idemKey = document.getElementById(`idem-${eventId}`).value.trim();

  const res = await fetch(`${API_BASE}/bookings`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json", "Idempotency-Key": idemKey }),
    body: JSON.stringify({ event_id: eventId, quantity: alteredQty, hold_seconds: 300 }),
  });
  const data = await res.json();
  if (res.status === 409) {
    showToast("Hệ thống đã chặn 409 Conflict do tái sử dụng Key với nội dung khác!", "warn");
    appendLog(`Bài 2 Payload Mismatch (Key: ${idemKey})`, "409 Conflict (Blocked)", data, "bg-amber-500/20 text-amber-300 border-amber-500/40");
  } else {
    showToast("Hãy bấm 'Bắn 2 Request trùng Key' trước để khóa Key này, rồi mới bấm nút sai Payload.", "info");
    appendLog(`Bài 2 Payload Check (Key: ${idemKey})`, `${res.status}`, data);
  }
  await refreshAll();
}

async function confirmBooking(bookingId) {
  if (!requireLogin()) return;
  const res = await fetch(`${API_BASE}/bookings/${bookingId}/confirm`, {
    method: "POST",
    headers: authHeaders(),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.detail || "Không thể xác nhận thanh toán", "error");
    appendLog(`POST /bookings/${bookingId}/confirm`, `${res.status} Conflict`, data, "bg-rose-500/20 text-rose-300 border-rose-500/40");
    await refreshAll();
    return;
  }
  showToast(`Đơn #${bookingId} đã thanh toán thành công (CONFIRMED)!`, "success");
  appendLog(`POST /bookings/${bookingId}/confirm`, "200 OK (CONFIRMED)", data);
  await refreshAll();
}

async function forceReleaseExpired() {
  const res = await fetch(`${API_BASE}/bookings/release-expired`, { method: "POST" });
  const data = await res.json();
  showToast(`Đã thu hồi ${data.released_bookings} đơn quá hạn về kho`, "info");
  appendLog("POST /bookings/release-expired", "200 OK", data);
  await refreshAll();
}

async function loadBookings() {
  if (!token) {
    cachedBookings = [];
    renderBookings();
    return;
  }
  const res = await fetch(`${API_BASE}/bookings`, { headers: authHeaders() });
  if (res.ok) {
    cachedBookings = await res.json();
    renderBookings();
  }
}

function renderBookings() {
  const container = document.getElementById("bookingsList");
  if (!token) {
    container.innerHTML = `<p class="text-sm text-slate-400">Đăng nhập để xem danh sách đơn đặt vé.</p>`;
    return;
  }
  if (!cachedBookings.length) {
    container.innerHTML = `<p class="text-sm text-slate-400">Chưa có đơn đặt vé nào.</p>`;
    return;
  }

  const nowMs = Date.now();
  container.innerHTML = cachedBookings.slice(0, 15).map((b) => {
    let badge = "";
    let actionHtml = "";

    if (b.status === "CONFIRMED") {
      badge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800">CONFIRMED (Đã thanh toán)</span>`;
    } else if (b.status === "EXPIRED") {
      badge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-100 text-rose-700">EXPIRED (Hết hạn — Đã hoàn vé)</span>`;
    } else {
      const expMs = b.expires_at ? new Date(b.expires_at).getTime() : 0;
      const remainSec = Math.max(0, Math.ceil((expMs - nowMs) / 1000));
      badge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-800">PENDING_PAYMENT · Còn ${remainSec}s</span>`;
      actionHtml = `
        <button onclick="confirmBooking(${b.id})" class="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition cursor-pointer">
          Thanh toán ngay (Confirm)
        </button>
      `;
    }

    return `
      <div class="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-3">
        <div class="space-y-1">
          <div class="flex items-center gap-2">
            <span class="text-sm font-bold text-slate-900">Đơn #${b.id}</span>
            <span class="text-xs text-slate-500">· Sự kiện #${b.event_id} · SL: ${b.quantity}</span>
          </div>
          <div>${badge}</div>
          <div class="text-[11px] text-slate-400">${b.user_email}</div>
        </div>
        <div>${actionHtml}</div>
      </div>
    `;
  }).join("");
}

async function refreshAll() {
  await Promise.all([loadEvents(), loadBookings()]);
}

setInterval(() => {
  if (!cachedBookings.length) return;
  const hasPending = cachedBookings.some((b) => b.status === "PENDING_PAYMENT");
  if (hasPending) {
    renderBookings();
    const justExpired = cachedBookings.some(
      (b) => b.status === "PENDING_PAYMENT" && b.expires_at && new Date(b.expires_at).getTime() <= Date.now()
    );
    if (justExpired) {
      setTimeout(refreshAll, 1200);
    }
  }
}, 1000);

updateUserUI();
refreshAll();
