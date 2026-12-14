from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

import joblib
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.observability import telemetry
from app.models.ai_log import BotUnansweredLog
from app.models.ticket import Event
from app.services.webhook_service import dispatch_workflow_event
from scripts.train_bot import ACTIVE_LEARNING_FILE, METRICS_PATH, MODEL_PATH, train_and_save_model

CONFIDENCE_THRESHOLD = 0.45
_MODEL_BUNDLE: dict[str, Any] | None = None


def _strip_accents(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def ensure_bot_model_loaded(force_retrain: bool = False) -> dict[str, Any]:
    global _MODEL_BUNDLE
    if force_retrain or not MODEL_PATH.exists():
        train_and_save_model()
    if _MODEL_BUNDLE is None or force_retrain:
        _MODEL_BUNDLE = joblib.load(MODEL_PATH)
    return _MODEL_BUNDLE


def get_model_metrics() -> dict[str, Any]:
    ensure_bot_model_loaded(force_retrain=False)
    if METRICS_PATH.exists():
        return json.loads(METRICS_PATH.read_text(encoding="utf-8-sig"))
    return {}


def retrieve_knowledge(query: str, top_k: int = 2) -> list[dict[str, Any]]:
    bundle = ensure_bot_model_loaded()
    rag_vec = bundle.get("rag_vectorizer")
    rag_mat = bundle.get("rag_matrix")
    chunks = bundle.get("rag_chunks", [])
    if rag_vec is None or rag_mat is None or not chunks:
        return []

    q_vec = rag_vec.transform([query])
    sims = cosine_similarity(q_vec, rag_mat).flatten()
    ranked_indices = sims.argsort()[::-1][:top_k]

    results = []
    for idx in ranked_indices:
        score = float(sims[idx])
        if score >= 0.08:
            results.append({
                "source": chunks[idx]["source"],
                "title": chunks[idx]["title"],
                "content": chunks[idx]["content"],
                "score": round(score, 4),
            })
    return results


def _extract_entities(message: str, events: list[Event], preferred_event_id: int | None = None) -> dict[str, Any]:
    norm_msg = _strip_accents(message)
    qty_match = re.search(r"(\d+)\s*(?:ve|cho|suat|slot)?", norm_msg)
    quantity = max(1, min(int(qty_match.group(1)) if qty_match else 1, 500))
    include_vat = any(kw in norm_msg for kw in ["vat", "hoa don", "cong ty", "doanh nghiep", "thue", "xuat hd"])

    matched_event: Event | None = None
    if preferred_event_id is not None:
        matched_event = next((e for e in events if e.id == preferred_event_id), None)

    if matched_event is None:
        id_match = re.search(r"(?:su kien|event|#)\s*(\d+)", norm_msg)
        if id_match:
            eid = int(id_match.group(1))
            matched_event = next((e for e in events if e.id == eid), None)

    if matched_event is None and events:
        msg_tokens = set(re.findall(r"[a-z0-9]+", norm_msg)) - {"bao", "gia", "ve", "su", "kien", "mua", "cho", "toi"}
        best_score = 0
        for ev in events:
            ev_tokens = set(re.findall(r"[a-z0-9]+", _strip_accents(ev.title)))
            overlap = len(msg_tokens & ev_tokens)
            if overlap > best_score:
                best_score = overlap
                matched_event = ev

    if matched_event is None and events:
        matched_event = events[0]

    return {"quantity": quantity, "include_vat": include_vat, "event": matched_event}


def _discount_rate_for_quantity(quantity: int) -> float:
    if quantity >= 50:
        return 0.20
    if quantity >= 20:
        return 0.15
    if quantity >= 10:
        return 0.10
    if quantity >= 5:
        return 0.05
    return 0.0


async def generate_automated_quote(
    session: AsyncSession,
    event_id: int | None,
    quantity: int,
    include_vat: bool = True,
    customer_name: str | None = None,
    company_name: str | None = None,
) -> dict[str, Any]:
    res = await session.execute(select(Event).order_by(Event.id.asc()))
    events = list(res.scalars().all())
    if not events:
        raise ValueError("Hệ thống hiện chưa có sự kiện nào mở bán để lập báo giá.")

    event = next((e for e in events if e.id == event_id), None) if event_id else events[0]
    if event is None:
        raise ValueError(f"Không tìm thấy sự kiện #{event_id}.")

    unit_price = float(event.price)
    subtotal = round(unit_price * quantity, 2)
    discount_rate = _discount_rate_for_quantity(quantity)
    discount_amount = round(subtotal * discount_rate, 2)
    after_discount = round(subtotal - discount_amount, 2)
    vat_rate = 0.08 if include_vat else 0.0
    vat_amount = round(after_discount * vat_rate, 2)
    total_amount = round(after_discount + vat_amount, 2)

    now = datetime.now(timezone.utc)
    quote_code = f"QT-{now.strftime('%Y%m%d')}-{event.id:02d}{quantity:02d}"
    stock_sufficient = event.available_tickets >= quantity

    quote_data = {
        "quote_code": quote_code,
        "event_id": event.id,
        "event_title": event.title,
        "available_tickets": event.available_tickets,
        "stock_sufficient": stock_sufficient,
        "stock_note": (
            f"Đủ tồn kho đáp ứng ngay ({event.available_tickets} vé khả dụng)."
            if stock_sufficient
            else f"Cảnh báo: Kho hiện chỉ còn {event.available_tickets} vé (thiếu {quantity - event.available_tickets} vé)."
        ),
        "customer_name": customer_name or "Khách hàng doanh nghiệp / Cá nhân",
        "company_name": company_name,
        "quantity": quantity,
        "unit_price": unit_price,
        "subtotal": subtotal,
        "discount_percent": int(discount_rate * 100),
        "discount_amount": discount_amount,
        "vat_percent": int(vat_rate * 100),
        "vat_amount": vat_amount,
        "total_amount": total_amount,
        "valid_until": (now + timedelta(minutes=30)).isoformat(),
    }

    telemetry.quotes_generated += 1
    await dispatch_workflow_event("quote.generated", quote_data)
    return quote_data


async def process_chat_message(
    session: AsyncSession,
    message: str,
    preferred_event_id: int | None = None,
) -> dict[str, Any]:
    bundle = ensure_bot_model_loaded()
    pipeline = bundle["intent_pipeline"]

    probs = pipeline.predict_proba([message])[0]
    classes = list(pipeline.classes_)
    best_idx = int(probs.argmax())
    intent = str(classes[best_idx])
    confidence = round(float(probs[best_idx]), 4)

    res = await session.execute(select(Event).order_by(Event.id.asc()))
    events = list(res.scalars().all())
    rag_sources = retrieve_knowledge(message, top_k=2)

    if confidence < CONFIDENCE_THRESHOLD:
        log_entry = BotUnansweredLog(
            query_text=message.strip(),
            predicted_intent=intent,
            confidence=confidence,
            status="PENDING",
        )
        session.add(log_entry)
        await session.commit()
        await session.refresh(log_entry)

        telemetry.unanswered_logged += 1
        await dispatch_workflow_event(
            "ai.unanswered_logged",
            {
                "log_id": log_entry.id,
                "query_text": log_entry.query_text,
                "predicted_intent": intent,
                "confidence": confidence,
            },
        )

        fallback_hint = ""
        if rag_sources:
            fallback_hint = f"\n\nTài liệu nội bộ liên quan gần nhất ({rag_sources[0]['source']}):\n{rag_sources[0]['content']}"

        return {
            "intent": "low_confidence_fallback",
            "predicted_intent": intent,
            "confidence": confidence,
            "logged_for_review": True,
            "log_id": log_entry.id,
            "reply": (
                f"Câu hỏi này có độ tự tin nhận diện thấp ({confidence * 100:.1f}%), tôi đã ghi nhận vào hàng đợi Active Learning (#{log_entry.id}) và bắn cảnh báo sang Workflow Vận hành AI.\n"
                "Bạn có thể hỏi trực tiếp về: Kiểm tra tồn kho vé, Lập báo giá chiết khấu/VAT, Chính sách hoàn hủy vé hoặc Hướng dẫn đặt vé."
                + fallback_hint
            ),
            "sources": rag_sources,
            "quote": None,
        }

    if intent == "greeting":
        return {
            "intent": intent,
            "confidence": confidence,
            "logged_for_review": False,
            "reply": (
                "Xin chào! Tôi là Trợ lý AI nghiệp vụ của Flash-Ticket (vận hành bằng mô hình NLU & Local RAG nội bộ).\n"
                "Tôi có thể giúp bạn:\n"
                "• Kiểm tra tồn kho & giá vé trực tiếp từ PostgreSQL\n"
                "• Lập bảng báo giá tự động kèm chiết khấu số lượng, thuế VAT 8% & đồng bộ Webhook sang CRM/Sheets\n"
                "• Tra cứu chính sách hoàn hủy vé, giữ chỗ 5 phút và xuất hóa đơn đỏ"
            ),
            "sources": [],
            "quote": None,
        }

    if intent == "check_inventory":
        if not events:
            reply = "Hiện tại hệ thống chưa có sự kiện nào mở bán."
        else:
            lines = [
                f"• Sự kiện #{ev.id}: {ev.title} — Còn {ev.available_tickets}/{ev.total_tickets} vé (Đơn giá: {int(ev.price):,} VNĐ)"
                for ev in events
            ]
            reply = "Tình trạng tồn kho trực tiếp từ hệ thống:\n" + "\n".join(lines)
        return {"intent": intent, "confidence": confidence, "logged_for_review": False, "reply": reply, "sources": [], "quote": None}

    if intent == "auto_quote":
        entities = _extract_entities(message, events, preferred_event_id=preferred_event_id)
        ev = entities["event"]
        if ev is None:
            return {"intent": intent, "confidence": confidence, "logged_for_review": False, "reply": "Hiện chưa có sự kiện nào để lập báo giá.", "sources": [], "quote": None}
        quote = await generate_automated_quote(
            session=session,
            event_id=ev.id,
            quantity=entities["quantity"],
            include_vat=entities["include_vat"],
        )
        reply = (
            f"Đã lập báo giá tự động mã {quote['quote_code']} cho sự kiện \"{quote['event_title']}\" (đã bắn sự kiện sang Workflow Webhook):\n"
            f"• Số lượng: {quote['quantity']} vé x {int(quote['unit_price']):,} đ = {int(quote['subtotal']):,} đ\n"
            f"• Chiết khấu đoàn thể ({quote['discount_percent']}%): -{int(quote['discount_amount']):,} đ\n"
            f"• Thuế VAT ({quote['vat_percent']}%): +{int(quote['vat_amount']):,} đ\n"
            f"• TỔNG THANH TOÁN: {int(quote['total_amount']):,} VNĐ\n"
            f"• Tình trạng kho: {quote['stock_note']}"
        )
        return {"intent": intent, "confidence": confidence, "logged_for_review": False, "reply": reply, "sources": rag_sources, "quote": quote}

    if rag_sources:
        top = rag_sources[0]
        reply = f"{top['content']}\n\n[Trích xuất từ tài liệu nội bộ: {top['source']} | Độ khớp: {top['score'] * 100:.1f}%]"
    else:
        reply = "Tôi đã hiểu yêu cầu của bạn nhưng chưa tìm thấy đoạn quy định khớp trong thư mục knowledge_base."

    return {"intent": intent, "confidence": confidence, "logged_for_review": False, "reply": reply, "sources": rag_sources, "quote": None}


def append_active_learning_sample(text: str, intent: str) -> None:
    existing: list[dict[str, str]] = []
    if ACTIVE_LEARNING_FILE.exists():
        existing = json.loads(ACTIVE_LEARNING_FILE.read_text(encoding="utf-8-sig"))
    existing.append({"text": text.strip(), "intent": intent.strip()})
    ACTIVE_LEARNING_FILE.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
