from __future__ import annotations

import time
from typing import Any
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.observability import telemetry
from app.core.redis import get_redis
from app.models.ai_log import BotUnansweredLog
from app.services.ai_service import get_model_metrics
from app.services.webhook_service import (
    dispatch_workflow_event,
    get_webhook_config,
    list_webhook_deliveries,
    update_webhook_config,
)

router = APIRouter(prefix="/api/v1/ops", tags=["Operations Monitoring & Workflow Webhooks"])


async def get_ops_session():
    async with AsyncSessionLocal() as session:
        yield session


class WebhookConfigRequest(BaseModel):
    target_url: str = Field(default="", max_length=500)
    enabled: bool = True
    secret: str | None = None


class WebhookTriggerRequest(BaseModel):
    event_type: str = Field(default="booking.confirmed", max_length=64)
    data: dict[str, Any] = Field(default_factory=dict)


@router.get("/metrics")
async def get_operations_metrics(session: AsyncSession = Depends(get_ops_session)):
    db_status = "healthy"
    db_latency_ms = None
    try:
        t0 = time.perf_counter()
        await session.execute(text("SELECT 1"))
        db_latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    except Exception as exc:
        db_status = f"degraded: {exc}"

    redis_status = "healthy"
    redis_latency_ms = None
    try:
        t0 = time.perf_counter()
        r_cli = get_redis()
        if r_cli is None:
            redis_status = "healthy (memory)"
        else:
            await r_cli.ping()
        redis_latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    except Exception as exc:
        redis_status = f"degraded: {exc}"

    pending_res = await session.execute(select(BotUnansweredLog).where(BotUnansweredLog.status == "PENDING"))
    return {
        "dependencies": {
            "postgresql": {"status": db_status, "latency_ms": db_latency_ms},
            "redis": {"status": redis_status, "latency_ms": redis_latency_ms},
        },
        "telemetry": telemetry.snapshot(),
        "ai_model": {**get_model_metrics(), "pending_unanswered_count": len(pending_res.scalars().all())},
        "workflow_webhook": get_webhook_config(),
    }


@router.get("/webhooks/config")
async def read_webhook_config():
    return get_webhook_config()


@router.post("/webhooks/config")
async def save_webhook_config(payload: WebhookConfigRequest):
    return update_webhook_config(target_url=payload.target_url, enabled=payload.enabled, secret=payload.secret)


@router.get("/webhooks/deliveries")
async def read_webhook_deliveries():
    return list_webhook_deliveries()


@router.post("/webhooks/trigger")
async def trigger_workflow_webhook(payload: WebhookTriggerRequest):
    sample_data = payload.data or {"sample": True, "message": "Test Workflow Webhook (n8n / Make / Sheets)"}
    return await dispatch_workflow_event(payload.event_type, sample_data)
