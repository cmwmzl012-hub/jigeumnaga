"""ADHD 역산 타이머 백엔드 (FastAPI).

실행:
    cd backend
    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    uvicorn main:app --reload --host 0.0.0.0 --port 8000

문서: http://localhost:8000/docs
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import APP_VERSION, settings
from routers import calculate, transit
from schemas import HealthResponse, ProviderStatus

app = FastAPI(
    title="ADHD 역산 타이머 API",
    description=(
        "약속 시각에서 기상·현관문 출발 시각을 거꾸로 계산합니다. "
        "카카오모빌리티 키가 있으면 실시간 자동차 소요시간을, 없으면 추정값을 씁니다."
    ),
    version=APP_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(calculate.router)
app.include_router(transit.router)


@app.get("/health", response_model=HealthResponse, tags=["meta"])
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=APP_VERSION,
        kakao_configured=settings.kakao_configured,
        tago_configured=settings.tago_configured,
        server_time=datetime.now(timezone.utc),
    )


@app.get("/api/v1/config", response_model=ProviderStatus, tags=["meta"])
def provider_config() -> ProviderStatus:
    return ProviderStatus(
        kakao_configured=settings.kakao_configured,
        tago_configured=settings.tago_configured,
        travel_mode_default=settings.travel_mode_default,
        demo_mode=not settings.kakao_configured,
        version=APP_VERSION,
    )


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "service": "adhd-timer-api",
        "version": APP_VERSION,
        "docs": "/docs",
        "health": "/health",
    }
