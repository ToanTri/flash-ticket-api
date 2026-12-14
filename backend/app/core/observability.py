from __future__ import annotations

import time
import uuid
from collections import defaultdict
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware


class OpsTelemetryStore:
    def __init__(self) -> None:
        self.started_at = time.time()
        self.total_requests = 0
        self.status_buckets: dict[str, int] = defaultdict(int)
        self.total_latency_ms = 0.0
        self.ai_requests = 0
        self.ai_latency_ms = 0.0
        self.quotes_generated = 0
        self.unanswered_logged = 0
        self.webhooks_sent = 0
        self.webhooks_failed = 0

    def record_http(self, path: str, status_code: int, duration_ms: float) -> None:
        self.total_requests += 1
        self.total_latency_ms += duration_ms
        bucket = f"{status_code // 100}xx"
        self.status_buckets[bucket] += 1
        if path.startswith("/api/v1/ai/chat"):
            self.ai_requests += 1
            self.ai_latency_ms += duration_ms

    def snapshot(self) -> dict:
        avg_ms = round(self.total_latency_ms / self.total_requests, 2) if self.total_requests else 0.0
        ai_avg_ms = round(self.ai_latency_ms / self.ai_requests, 2) if self.ai_requests else 0.0
        return {
            "uptime_seconds": round(time.time() - self.started_at, 1),
            "http_total_requests": self.total_requests,
            "http_status_counts": dict(self.status_buckets),
            "http_avg_latency_ms": avg_ms,
            "ai_chat_requests": self.ai_requests,
            "ai_avg_inference_ms": ai_avg_ms,
            "ai_quotes_generated": self.quotes_generated,
            "ai_unanswered_logged": self.unanswered_logged,
            "webhooks_dispatched": self.webhooks_sent,
            "webhooks_failed": self.webhooks_failed,
        }


telemetry = OpsTelemetryStore()


class RequestTracingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:8]}"
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        telemetry.record_http(request.url.path, response.status_code, duration_ms)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(duration_ms)
        return response
