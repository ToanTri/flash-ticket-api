from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

import httpx
from app.core.observability import telemetry

_WEBHOOK_CONFIG: dict[str, Any] = {
    "target_url": os.getenv("WORKFLOW_WEBHOOK_URL", "").strip(),
    "secret": os.getenv("WORKFLOW_WEBHOOK_SECRET", "flashticket-ops-secret-2026"),
    "enabled": True,
}
_DELIVERY_HISTORY: deque[dict[str, Any]] = deque(maxlen=40)


def get_webhook_config() -> dict[str, Any]:
    return {
        "target_url": _WEBHOOK_CONFIG["target_url"],
        "enabled": _WEBHOOK_CONFIG["enabled"],
        "secret_configured": bool(_WEBHOOK_CONFIG["secret"]),
    }


def update_webhook_config(target_url: str, enabled: bool = True, secret: str | None = None) -> dict[str, Any]:
    _WEBHOOK_CONFIG["target_url"] = target_url.strip()
    _WEBHOOK_CONFIG["enabled"] = enabled
    if secret:
        _WEBHOOK_CONFIG["secret"] = secret.strip()
    return get_webhook_config()


def list_webhook_deliveries() -> list[dict[str, Any]]:
    return list(_DELIVERY_HISTORY)


def sign_webhook_payload(raw_body: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def dispatch_workflow_event(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    delivery_id = f"wh-{uuid.uuid4().hex[:10]}"
    timestamp = datetime.now(timezone.utc).isoformat()
    envelope = {
        "delivery_id": delivery_id,
        "event": event_type,
        "timestamp": timestamp,
        "source": "flash-ticket-ai-ops",
        "data": data,
    }
    raw_body = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
    signature = sign_webhook_payload(raw_body, _WEBHOOK_CONFIG["secret"])

    target_url = _WEBHOOK_CONFIG["target_url"]
    status_label = "DELIVERED_LOCAL_SINK"
    http_status = 200
    error_detail = None
    start = time.perf_counter()

    if _WEBHOOK_CONFIG["enabled"] and target_url:
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Event": event_type,
            "X-Webhook-Delivery-Id": delivery_id,
            "X-Webhook-Timestamp": timestamp,
            "X-Webhook-Signature": signature,
        }
        delivered = False
        async with httpx.AsyncClient(timeout=4.0) as client:
            for _attempt in range(2):
                try:
                    resp = await client.post(target_url, content=raw_body.encode("utf-8"), headers=headers)
                    http_status = resp.status_code
                    if 200 <= resp.status_code < 300:
                        status_label = "DELIVERED_EXTERNAL"
                        delivered = True
                        break
                    error_detail = f"HTTP {resp.status_code}"
                except Exception as exc:
                    http_status = 502
                    error_detail = str(exc)
        if not delivered:
            status_label = "FAILED_EXTERNAL"
            telemetry.webhooks_failed += 1
        else:
            telemetry.webhooks_sent += 1
    else:
        telemetry.webhooks_sent += 1

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    record = {
        "delivery_id": delivery_id,
        "event": event_type,
        "timestamp": timestamp,
        "target_url": target_url or "internal://workflow-event-bus",
        "status": status_label,
        "http_status": http_status,
        "latency_ms": latency_ms,
        "signature": signature,
        "error": error_detail,
        "payload": envelope,
    }
    _DELIVERY_HISTORY.appendleft(record)
    return record
