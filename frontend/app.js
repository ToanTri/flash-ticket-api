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

async function loadOpsMetrics() {
  try {
    const res = await fetch(`${API_BASE}/ops/metrics`);
    if (!res.ok) return;
    const data = await res.json();
    const pgOk = data.dependencies?.postgresql?.status === "healthy";
    const rdOk = data.dependencies?.redis?.status === "healthy";
    document.getElementById("kpiDeps").textContent = pgOk && rdOk ? "PG + Redis Healthy" : "Degraded Mode";
    document.getElementById("kpiDeps").className = `text-sm font-bold mt-1 ${pgOk && rdOk ? "text-emerald-600" : "text-amber-600"}`;

    const ai = data.ai_model || {};
    const tel = data.telemetry || {};
    document.getElementById("kpiAiAcc").textContent = ai.cv_accuracy ? `${(ai.cv_accuracy * 100).toFixed(1)}%` : "--";
    document.getElementById("kpiAiF1").textContent = ai.cv_macro_f1 ? `${(ai.cv_macro_f1 * 100).toFixed(1)}%` : "--";
    document.getElementById("kpiAiLatency").textContent = `${tel.ai_avg_inference_ms || 0} ms`;
    document.getElementById("kpiQuotes").textContent = `${tel.ai_quotes_generated || 0} bảng`;
    document.getElementById("kpiWebhooks").textContent = `${tel.webhooks_dispatched || 0} đã gửi`;

    const badge = document.getElementById("aiMetricsBadge");
    if (badge && ai.total_samples) {
      badge.innerHTML = `
        <span class="px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold">CV Accuracy: ${(ai.cv_accuracy * 100).toFixed(1)}%</span>
        <span class="px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-800 border border-indigo-200 font-bold">F1-Score: ${(ai.cv_macro_f1 * 100).toFixed(1)}%</span>
        <span class="px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 font-semibold">${ai.total_samples} mẫu · ${ai.knowledge_chunks_count} RAG chunks</span>
      `;
    }
    const whInput = document.getElementById("webhookTargetUrl");
    if (whInput && !whInput.dataset.edited && data.workflow_webhook?.target_url) {
      whInput.value = data.workflow_webhook.target_url;
    }
  } catch (e) {}
}

async function loadWebhookDeliveries() {
  try {
    const res = await fetch(`${API_BASE}/ops/webhooks/deliveries`);
    if (!res.ok) return;
    const items = await res.json();
    const box = document.getElementById("webhookDeliveriesList");
    if (!items.length) {
      box.innerHTML = `<p class="text-xs text-slate-400">Chưa có sự kiện Webhook nào được gửi đi.</p>`;
      return;
    }
    box.innerHTML = items.slice(0, 8).map((d) => {
      const ok = d.status.startsWith("DELIVERED");
      return `
        <div class="p-3 rounded-xl border ${ok ? "border-emerald-200 bg-emerald-50/40" : "border-rose-200 bg-rose-50/40"} text-xs space-y-1">
          <div class="flex items-center justify-between gap-2">
            <span class="font-bold text-slate-900">${d.event}</span>
            <span class="px-2 py-0.5 rounded text-[10px] font-bold ${ok ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}">${d.status} (${d.http_status})</span>
          </div>
          <div class="text-[11px] text-slate-500 truncate">Đích: ${d.target_url} · ${d.latency_ms}ms</div>
          <div class="text-[10px] font-mono text-slate-600 truncate">X-Webhook-Signature: ${d.signature}</div>
        </div>
      `;
    }).join("");
  } catch (e) {}
}

async function saveWebhookSettings(e) {
  e.preventDefault();
  const input = document.getElementById("webhookTargetUrl");
  input.dataset.edited = "1";
  const res = await fetch(`${API_BASE}/ops/webhooks/config`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_url: input.value.trim(), enabled: true }),
  });
  const data = await res.json();
  if (res.ok) {
    showToast("Đã cập nhật cấu hình Outbound Webhook!", "success");
    appendLog("POST /ops/webhooks/config", "200 Saved", data);
  }
}

async function triggerTestWebhook() {
  const res = await fetch(`${API_BASE}/ops/webhooks/trigger`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      event_type: "workflow.manual_test",
      data: { operator: userEmail || "ops@flashticket.vn", workflow: "n8n / Google Sheets / Telegram Sync" },
    }),
  });
  const data = await res.json();
  showToast(`Đã bắn sự kiện ${data.delivery_id} (${data.status})`, "success");
  appendLog("POST /ops/webhooks/trigger (HMAC-SHA256)", data.status, data, "bg-amber-500/20 text-amber-300 border-amber-500/40");
  await Promise.all([loadWebhookDeliveries(), loadOpsMetrics()]);
}

async function loadUnansweredLogs() {
  try {
    const res = await fetch(`${API_BASE}/ai/unanswered`);
    if (!res.ok) return;
    const logs = await res.json();
    const box = document.getElementById("unansweredList");
    if (!logs.length) {
      box.innerHTML = `<p class="text-slate-500 text-[11px]">Chưa có câu hỏi tồn đọng.</p>`;
      return;
    }
    box.innerHTML = logs.map((item) => `
      <div class="p-2.5 rounded-xl bg-slate-800 border border-slate-700 space-y-1.5">
        <div class="flex items-center justify-between gap-2">
          <span class="text-slate-200 font-medium">"${item.query_text}"</span>
          <span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${item.status === "LABELED" ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"}">${item.status} (${(item.confidence * 100).toFixed(0)}%)</span>
        </div>
        ${item.status === "PENDING" ? `
          <div class="flex items-center gap-1.5">
            <select id="label-select-${item.id}" class="flex-1 px-2 py-1 rounded bg-slate-900 border border-slate-600 text-[11px] text-slate-200">
              <option value="check_inventory">check_inventory (Tồn kho)</option>
              <option value="auto_quote">auto_quote (Báo giá)</option>
              <option value="refund_policy">refund_policy (Hoàn hủy)</option>
              <option value="vat_invoice">vat_invoice (Hóa đơn VAT)</option>
              <option value="booking_guide">booking_guide (Hướng dẫn)</option>
            </select>
            <button onclick="submitLabel(${item.id})" class="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-semibold cursor-pointer">Gán nhãn</button>
          </div>
        ` : `<div class="text-[10px] text-emerald-400">Đã gán nhãn: ${item.assigned_intent}</div>`}
      </div>
    `).join("");
  } catch (e) {}
}

async function submitLabel(logId) {
  const assigned_intent = document.getElementById(`label-select-${logId}`).value;
  const res = await fetch(`${API_BASE}/ai/unanswered/${logId}/label`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ assigned_intent }),
  });
  if (res.ok) {
    showToast(`Đã gán nhãn '${assigned_intent}' cho câu #${logId}. Bấm Retrain Model!`, "success");
    await loadUnansweredLogs();
  }
}

async function retrainAIModel() {
  const res = await fetch(`${API_BASE}/ai/retrain`, { method: "POST" });
  const data = await res.json();
  if (res.ok) {
    showToast("Đã tái huấn luyện mô hình AI thành công!", "success");
    appendLog("POST /ai/retrain (ML Pipeline)", "200 Retrained", data.metrics, "bg-amber-500/20 text-amber-300 border-amber-500/40");
    await loadOpsMetrics();
  }
}

function appendChatBubble(sender, text, meta = "", quoteObj = null) {
  const container = document.getElementById("chatMessages");
  const isUser = sender === "user";
  const div = document.createElement("div");
  div.className = `p-3 rounded-xl text-xs leading-relaxed ${isUser ? "bg-indigo-600 text-white ml-8" : "bg-white border border-slate-200 text-slate-800 mr-6"}`;

  let quoteCardHtml = "";
  if (quoteObj) {
    quoteCardHtml = `
      <div class="mt-2.5 p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-slate-800 space-y-1">
        <div class="font-bold text-emerald-900">BẢNG BÁO GIÁ: ${quoteObj.quote_code}</div>
        <div>Sự kiện: <span class="font-semibold">${quoteObj.event_title}</span> (${quoteObj.quantity} vé)</div>
        <div>Chiết khấu (${quoteObj.discount_percent}%): -${Number(quoteObj.discount_amount).toLocaleString("vi-VN")} đ · VAT (${quoteObj.vat_percent}%): +${Number(quoteObj.vat_amount).toLocaleString("vi-VN")} đ</div>
        <div class="font-bold text-sm text-emerald-800">Tổng thanh toán: ${Number(quoteObj.total_amount).toLocaleString("vi-VN")} VNĐ</div>
        <div class="text-[11px] text-slate-600">${quoteObj.stock_note}</div>
      </div>
    `;
  }

  div.innerHTML = `
    <div class="flex items-center justify-between gap-2 mb-1">
      <span class="font-bold ${isUser ? "text-indigo-100" : "text-indigo-600"}">${isUser ? "Bạn" : "Flash-Ticket AI Bot"}</span>
      ${meta ? `<span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-mono">${meta}</span>` : ""}
    </div>
    <div class="whitespace-pre-line">${text}</div>
    ${quoteCardHtml}
  `;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

async function sendChatMessage(message) {
  appendChatBubble("user", message);
  const res = await fetch(`${API_BASE}/ai/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });
  const reqId = res.headers.get("X-Request-ID") || "";
  const procMs = res.headers.get("X-Process-Time-Ms") || "";
  const data = await res.json();
  if (!res.ok) { showToast(data.detail || "Lỗi gọi AI Bot", "error"); return; }
  const meta = `${data.intent} · ${(data.confidence * 100).toFixed(1)}% · ${procMs}ms`;
  appendChatBubble("bot", data.reply, meta, data.quote);
  appendLog(`POST /ai/chat (${reqId})`, meta, data, "bg-indigo-500/20 text-indigo-300 border-indigo-500/40");
  await Promise.all([loadOpsMetrics(), loadWebhookDeliveries(), loadUnansweredLogs()]);
}

async function handleChatSubmit(e) {
  e.preventDefault();
  const input = document.getElementById("chatInput");
  const msg = input.value.trim();
  if (!msg) return;
  input.value = "";
  await sendChatMessage(msg);
}

async function sendQuickPrompt(text) { await sendChatMessage(text); }

async function handleQuoteForm(e) {
  e.preventDefault();
  const event_id = Number(document.getElementById("quoteEventSelect").value);
  const quantity = Number(document.getElementById("quoteQty").value);
  const company_name = document.getElementById("quoteCompany").value.trim() || null;
  const include_vat = document.getElementById("quoteVat").checked;

  const res = await fetch(`${API_BASE}/ai/quote`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event_id, quantity, include_vat, company_name }),
  });
  const q = await res.json();
  if (!res.ok) { showToast(q.detail || "Không thể lập báo giá", "error"); return; }
  const box = document.getElementById("quoteResultBox");
  box.classList.remove("hidden");
  box.innerHTML = `
    <div class="font-bold text-emerald-900">Mã báo giá: ${q.quote_code}</div>
    <div>Sự kiện: <b>${q.event_title}</b> · SL: <b>${q.quantity} vé</b></div>
    <div>Tạm tính: ${Number(q.subtotal).toLocaleString("vi-VN")} đ | Chiết khấu (${q.discount_percent}%): -${Number(q.discount_amount).toLocaleString("vi-VN")} đ</div>
    <div>Thuế VAT (${q.vat_percent}%): +${Number(q.vat_amount).toLocaleString("vi-VN")} đ</div>
    <div class="text-sm font-bold text-emerald-800 pt-1">TỔNG CỘNG: ${Number(q.total_amount).toLocaleString("vi-VN")} VNĐ</div>
    <div class="text-[11px] text-slate-600">${q.stock_note}</div>
  `;
  appendLog("POST /ai/quote (Auto-Quotation + Webhook)", q.quote_code, q);
  showToast(`Đã xuất báo giá ${q.quote_code} & đẩy Webhook!`, "success");
  await Promise.all([loadOpsMetrics(), loadWebhookDeliveries()]);
}

function updateUserUI() {
  const badge = document.getElementById("userBadgeArea");
  const adminPanel = document.getElementById("adminPanel");
  if (!token) { badge.innerHTML = `<span class="text-slate-500">Chưa đăng nhập</span>`; adminPanel.classList.add("hidden"); return; }
  const isAdmin = userEmail === "admin@flashticket.vn";
  badge.innerHTML = `
    <span class="px-2.5 py-1 rounded-lg ${isAdmin ? "bg-indigo-100 text-indigo-800" : "bg-emerald-100 text-emerald-800"} text-xs font-bold">${isAdmin ? "ADMIN" : "CUSTOMER"}</span>
    <span class="font-medium text-slate-700">${userEmail}</span>
    <button onclick="logout()" class="px-3 py-1 rounded-lg bg-slate-100 hover:bg-rose-100 hover:text-rose-700 text-slate-600 text-xs font-semibold cursor-pointer">Đăng xuất</button>
  `;
  if (isAdmin) adminPanel.classList.remove("hidden"); else adminPanel.classList.add("hidden");
}

function logout() {
  token = ""; userEmail = "";
  localStorage.removeItem("ft_token"); localStorage.removeItem("ft_email");
  cachedBookings = []; updateUserUI(); renderBookings(); showToast("Đã đăng xuất", "info");
}

async function loginWithCredentials(email, password) {
  const form = new URLSearchParams();
  form.append("username", email); form.append("password", password);
  const res = await fetch(`${API_BASE}/auth/login`, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: form });
  const data = await res.json();
  if (!res.ok) { showToast(data.detail || "Đăng nhập thất bại", "error"); return false; }
  token = data.access_token; userEmail = email;
  localStorage.setItem("ft_token", token); localStorage.setItem("ft_email", userEmail);
  updateUserUI(); showToast(`Xin chào ${email}`, "success");
  appendLog("POST /auth/login", "200 OK", { email });
  await refreshAll(); return true;
}

async function quickLoginAdmin() { await loginWithCredentials("admin@flashticket.vn", "Admin@123"); }

async function quickRegisterCustomer() {
  const rand = Math.random().toString(36).substring(2, 7);
  const email = `khach_${rand}@flashticket.vn`; const password = "Password@123";
  const res = await fetch(`${API_BASE}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
  if (res.ok) await loginWithCredentials(email, password);
}

async function handleManualAuth(e) {
  e.preventDefault();
  const action = e.target.dataset.action || "login";
  const email = document.getElementById("authEmail").value.trim();
  const password = document.getElementById("authPassword").value;
  if (action === "register") {
    const res = await fetch(`${API_BASE}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
    if (!res.ok) return showToast("Đăng ký thất bại", "error");
  }
  await loginWithCredentials(email, password);
}

async function handleCreateEvent(e) {
  e.preventDefault();
  const title = document.getElementById("evTitle").value.trim();
  const total_tickets = Number(document.getElementById("evTickets").value);
  const price = Number(document.getElementById("evPrice").value);
  const res = await fetch(`${API_BASE}/events`, { method: "POST", headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ title, total_tickets, price }) });
  if (res.ok) { document.getElementById("evTitle").value = ""; showToast("Đã mở bán sự kiện mới!", "success"); await loadEvents(); }
}

async function loadEvents() {
  const res = await fetch(`${API_BASE}/events`);
  const events = await res.json();
  const quoteSel = document.getElementById("quoteEventSelect");
  if (quoteSel) quoteSel.innerHTML = events.map((ev) => `<option value="${ev.id}">#${ev.id} ${ev.title} (${Number(ev.price).toLocaleString("vi-VN")}đ)</option>`).join("");
  const container = document.getElementById("eventsList");
  container.innerHTML = events.map((ev) => {
    const pct = ev.total_tickets > 0 ? Math.round((ev.available_tickets / ev.total_tickets) * 100) : 0;
    const soldOut = ev.available_tickets <= 0;
    return `
      <div class="p-4 rounded-2xl border ${soldOut ? "border-rose-200 bg-rose-50/30" : "border-slate-200 bg-slate-50/50"} space-y-3">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <span class="text-[11px] font-bold uppercase text-indigo-600">Sự kiện #${ev.id}</span>
            <h3 class="text-base font-bold text-slate-900">${ev.title}</h3>
            <p class="text-xs text-slate-600">Giá vé: <b>${Number(ev.price).toLocaleString("vi-VN")} đ</b></p>
          </div>
          <span class="px-2.5 py-1 rounded-lg text-xs font-bold ${soldOut ? "bg-rose-100 text-rose-700" : "bg-emerald-100 text-emerald-800"}">Còn ${ev.available_tickets} / ${ev.total_tickets} vé</span>
        </div>
        <div class="w-full h-2 bg-slate-200 rounded-full overflow-hidden"><div class="h-full ${soldOut ? "bg-rose-500" : "bg-emerald-500"}" style="width: ${pct}%"></div></div>
        <div class="grid grid-cols-2 gap-2">
          <input id="qty-${ev.id}" type="number" min="1" max="5" value="1" class="px-3 py-1.5 text-sm bg-white rounded-xl border border-slate-300" />
          <select id="ttl-${ev.id}" class="px-3 py-1.5 text-sm bg-white rounded-xl border border-slate-300">
            <option value="15">15 giây (Test nhả vé)</option>
            <option value="300" selected>5 phút (300s)</option>
          </select>
        </div>
        <div class="flex flex-wrap gap-2">
          <button onclick="bookStandard(${ev.id})" class="flex-1 px-3 py-2 rounded-xl bg-amber-500 hover:bg-amber-600 text-white text-xs font-bold cursor-pointer">Giữ vé (PENDING)</button>
          <button onclick="bookFastTrack(${ev.id})" class="flex-1 px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold cursor-pointer">Fast-Track (Redis Lua)</button>
        </div>
      </div>
    `;
  }).join("");
}

function requireLogin() { if (!token) { showToast("Vui lòng bấm đăng nhập ở mục 3 trước!", "warn"); return false; } return true; }

async function bookStandard(eventId) {
  if (!requireLogin()) return;
  const quantity = Number(document.getElementById(`qty-${eventId}`).value || 1);
  const hold_seconds = Number(document.getElementById(`ttl-${eventId}`).value || 300);
  const res = await fetch(`${API_BASE}/bookings`, { method: "POST", headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ event_id: eventId, quantity, hold_seconds, auto_confirm: false }) });
  const data = await res.json();
  if (!res.ok) return showToast(data.detail || "Đặt vé thất bại", "error");
  showToast(`Đã giữ chỗ đơn #${data.id}!`, "success"); appendLog("POST /bookings", "201 Created", data); await refreshAll();
}

async function bookFastTrack(eventId) {
  if (!requireLogin()) return;
  const quantity = Number(document.getElementById(`qty-${eventId}`).value || 1);
  const hold_seconds = Number(document.getElementById(`ttl-${eventId}`).value || 300);
  const res = await fetch(`${API_BASE}/bookings/fast-track`, { method: "POST", headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ event_id: eventId, quantity, hold_seconds }) });
  const data = await res.json();
  if (!res.ok) return showToast(data.detail || "Hết vé trên RAM!", "error");
  showToast(`Fast-Track 202 Accepted!`, "success"); appendLog("POST /bookings/fast-track", "202 Accepted", data); setTimeout(refreshAll, 1300);
}

async function confirmBooking(bookingId) {
  if (!requireLogin()) return;
  const res = await fetch(`${API_BASE}/bookings/${bookingId}/confirm`, { method: "POST", headers: authHeaders() });
  const data = await res.json();
  if (!res.ok) return showToast(data.detail || "Lỗi xác nhận", "error");
  await fetch(`${API_BASE}/ops/webhooks/trigger`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ event_type: "booking.confirmed", data }) });
  showToast(`Đơn #${bookingId} đã thanh toán & bắn Webhook!`, "success"); await refreshAll();
}

async function forceReleaseExpired() {
  const res = await fetch(`${API_BASE}/bookings/release-expired`, { method: "POST" });
  const data = await res.json();
  showToast(`Đã thu hồi ${data.released_bookings} đơn quá hạn`, "info"); await refreshAll();
}

async function loadBookings() {
  if (!token) { cachedBookings = []; renderBookings(); return; }
  const res = await fetch(`${API_BASE}/bookings`, { headers: authHeaders() });
  if (res.ok) { cachedBookings = await res.json(); renderBookings(); }
}

function renderBookings() {
  const container = document.getElementById("bookingsList");
  if (!token) { container.innerHTML = `<p class="text-sm text-slate-400">Đăng nhập để xem danh sách đơn.</p>`; return; }
  if (!cachedBookings.length) { container.innerHTML = `<p class="text-sm text-slate-400">Chưa có đơn đặt vé nào.</p>`; return; }
  const nowMs = Date.now();
  container.innerHTML = cachedBookings.slice(0, 15).map((b) => {
    let badge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800">CONFIRMED</span>`;
    let actionHtml = "";
    if (b.status === "EXPIRED") badge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-100 text-rose-700">EXPIRED</span>`;
    else if (b.status === "PENDING_PAYMENT") {
      const remainSec = Math.max(0, Math.ceil((new Date(b.expires_at).getTime() - nowMs) / 1000));
      badge = `<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-800">PENDING · Còn ${remainSec}s</span>`;
      actionHtml = `<button onclick="confirmBooking(${b.id})" class="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-bold cursor-pointer">Thanh toán ngay</button>`;
    }
    return `
      <div class="p-3 rounded-xl border border-slate-200 bg-slate-50 flex items-center justify-between gap-3">
        <div>
          <div class="text-sm font-bold text-slate-900">Đơn #${b.id} · Sự kiện #${b.event_id} · SL: ${b.quantity}</div>
          <div class="mt-1">${badge}</div>
        </div>
        <div>${actionHtml}</div>
      </div>
    `;
  }).join("");
}

async function refreshAll() {
  await Promise.all([loadEvents(), loadBookings(), loadOpsMetrics(), loadWebhookDeliveries(), loadUnansweredLogs()]);
}

updateUserUI();
refreshAll();
