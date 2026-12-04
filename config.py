"""환경변수 설정.

키는 **서버 환경변수에만** 둔다. 앱에는 절대 넣지 않는다(추출되면 한도가 소진된다).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_VERSION = "0.1.0"


def _split_origins(value: str) -> list[str]:
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    kakao_rest_api_key: str | None = field(default_factory=lambda: os.getenv("KAKAO_REST_API_KEY") or None)
    kakao_base_url: str = field(default_factory=lambda: os.getenv("KAKAO_BASE_URL") or "https://apis-navi.kakaomobility.com")
    tago_service_key: str | None = field(default_factory=lambda: os.getenv("TAGO_SERVICE_KEY") or None)
    tago_base_url: str = field(default_factory=lambda: os.getenv("TAGO_BASE_URL") or "http://apis.data.go.kr/1613000")
    travel_mode_default: str = field(default_factory=lambda: os.getenv("TRAVEL_MODE_DEFAULT") or "driving")
    cors_origins: list[str] = field(
        default_factory=lambda: _split_origins(os.getenv("CORS_ORIGINS") or "*")
    )
    route_cache_ttl_seconds: int = field(default_factory=lambda: int(os.getenv("ROUTE_CACHE_TTL_SECONDS") or 300))

    @property
    def kakao_configured(self) -> bool:
        return bool(self.kakao_rest_api_key)

    @property
    def tago_configured(self) -> bool:
        return bool(self.tago_service_key)


settings = Settings()
