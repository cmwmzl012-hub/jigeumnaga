"""대중교통 보조 API — TAGO 버스 도착 정보.

`GET /api/v1/transit/arrivals?cityCode=25&nodeId=...`
    정류장에 곧 오는 버스 목록. TAGO 키가 없으면 503 으로 이유를 알려 준다.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from config import settings
from schemas import BusArrivalOut, BusArrivalsResponse
from services.providers import tago

router = APIRouter(prefix="/api/v1/transit", tags=["transit"])


@router.get("/arrivals", response_model=BusArrivalsResponse, summary="정류장 버스 도착 정보")
def bus_arrivals(
    city_code: str = Query(..., alias="cityCode", min_length=1, max_length=10, description="TAGO 도시코드 (예: 25 서울)"),
    node_id: str = Query(..., alias="nodeId", min_length=1, max_length=20, description="정류장 ID"),
) -> BusArrivalsResponse:
    if not settings.tago_configured:
        raise HTTPException(
            status_code=503,
            detail="TAGO_SERVICE_KEY 가 설정되지 않았어요. .env 에 키를 넣으면 실시간 버스 도착을 조회해요.",
        )

    try:
        arrivals = tago.fetch_bus_arrivals(
            service_key=settings.tago_service_key or "",
            city_code=city_code,
            node_id=node_id,
            base_url=settings.tago_base_url,
        )
    except tago.ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    return BusArrivalsResponse(
        node_id=node_id,
        city_code=city_code,
        arrivals=[
            BusArrivalOut(
                route_no=arrival.route_no,
                route_id=arrival.route_id,
                minutes=arrival.minutes,
                stops_away=arrival.stops_away,
                destination=arrival.destination,
            )
            for arrival in arrivals
        ],
    )
