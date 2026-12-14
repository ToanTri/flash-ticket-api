from __future__ import annotations

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.ai_log import BotUnansweredLog
from app.services.ai_service import (
    append_active_learning_sample,
    ensure_bot_model_loaded,
    generate_automated_quote,
    get_model_metrics,
    process_chat_message,
)

router = APIRouter(prefix="/api/v1/ai", tags=["AI Operations & Auto-Quotation"])


async def get_session():
    async with AsyncSessionLocal() as session:
        yield session


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    event_id: int | None = None


class QuoteRequest(BaseModel):
    event_id: int | None = None
    quantity: int = Field(..., ge=1, le=500)
    include_vat: bool = True
    customer_name: str | None = None
    company_name: str | None = None


class LabelLogRequest(BaseModel):
    assigned_intent: str = Field(..., min_length=2, max_length=64)


@router.post("/chat")
async def chat_with_bot(payload: ChatRequest, session: AsyncSession = Depends(get_session)):
    return await process_chat_message(session=session, message=payload.message, preferred_event_id=payload.event_id)


@router.post("/quote")
async def create_auto_quote(payload: QuoteRequest, session: AsyncSession = Depends(get_session)):
    try:
        return await generate_automated_quote(
            session=session,
            event_id=payload.event_id,
            quantity=payload.quantity,
            include_vat=payload.include_vat,
            customer_name=payload.customer_name,
            company_name=payload.company_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/metrics")
async def ai_model_metrics(session: AsyncSession = Depends(get_session)):
    metrics = get_model_metrics()
    res = await session.execute(select(BotUnansweredLog).where(BotUnansweredLog.status == "PENDING"))
    return {**metrics, "pending_unanswered_count": len(res.scalars().all())}


@router.get("/unanswered")
async def list_unanswered_logs(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(BotUnansweredLog).order_by(BotUnansweredLog.id.desc()).limit(20))
    return [
        {
            "id": item.id,
            "query_text": item.query_text,
            "predicted_intent": item.predicted_intent,
            "confidence": item.confidence,
            "assigned_intent": item.assigned_intent,
            "status": item.status,
            "created_at": item.created_at.isoformat(),
        }
        for item in res.scalars().all()
    ]


@router.post("/unanswered/{log_id}/label")
async def label_unanswered_log(log_id: int, payload: LabelLogRequest, session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(BotUnansweredLog).where(BotUnansweredLog.id == log_id))
    item = res.scalars().first()
    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi câu hỏi.")
    item.assigned_intent = payload.assigned_intent
    item.status = "LABELED"
    append_active_learning_sample(item.query_text, payload.assigned_intent)
    await session.commit()
    return {"id": item.id, "status": item.status, "assigned_intent": item.assigned_intent}


@router.post("/retrain")
async def retrain_bot_model():
    ensure_bot_model_loaded(force_retrain=True)
    return {"status": "retrained", "metrics": get_model_metrics()}
