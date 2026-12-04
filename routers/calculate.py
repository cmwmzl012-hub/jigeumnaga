"""역산 계산 API.

`POST /api/v1/calculate`
    출발지·경유지(최대 3곳)·도착지·약속 시각·준비 단계를 받아
    구간별 이동시간과 역산 타임라인을 돌려준다.
    카카오 키가 있으면 실호출, 없으면 추정값으로 **즉시** 답한다.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from config import settings
from schemas import (
    CalculateRequest,
    CalculateResponse,
    LegOut,
    StepOut,
)
from services import providers
from services.cache import TTLCache
from services.estimates import split_minutes
from services.reverse import LegInput, PrepStageInput, ReverseInputError, WaypointInput, calculate_plan

router = APIRouter(prefix="/api/v1", tags=["calculate"])

# 프로세스 메모리 캐시. 서버를 여러 대로 늘릴 때는 Redis 로 바꾼다.
route_cache = TTLCache(ttl_seconds=settings.route_cache_ttl_seconds)


@router.post("/calculate", response_model=CalculateResponse, summary="역산 타임라인 계산")
def calculate(payload: CalculateRequest) -> CalculateResponse:
    places = [
        {"name": payload.origin.name, "lat": payload.origin.lat, "lng": payload.origin.lng},
        *[
            {
                "name": waypoint.place.name,
                "lat": waypoint.place.lat,
                "lng": waypoint.place.lng,
            }
            for waypoint in payload.waypoints
        ],
        {
            "name": payload.destination.name,
            "lat": payload.destination.lat,
            "lng": payload.destination.lng,
        },
    ]

    route = providers.route_legs(
        mode=payload.travel_mode,
        places=places,
        kakao_api_key=settings.kakao_rest_api_key,
        cache=route_cache,
    )

    warnings = list(route.warnings)
    legs = list(route.legs)

    # 사용자가 총 이동 시간을 직접 넣었으면 구간 비중대로 나눠 덮어쓴다.
    if payload.travel_minutes_override is not None:
        minutes = split_minutes(
            payload.travel_minutes_override,
            weights=[float(leg.minutes) for leg in legs],
        )
        legs = [
            LegInput(
                minutes=minutes[index],
                source="manual",
                from_name=leg.from_name,
                to_name=leg.to_name,
                distance_km=leg.distance_km,
            )
            for index, leg in enumerate(legs)
        ]
        warnings.append("이동 시간을 직접 입력한 값으로 계산했어요.")

    waypoints = [
        WaypointInput(name=waypoint.place.name, dwell_minutes=waypoint.dwell_minutes)
        for waypoint in payload.waypoints
    ]
    prep_stages = [
        PrepStageInput(label=stage.label, minutes=stage.minutes, enabled=stage.enabled)
        for stage in payload.prep_stages
    ]

    try:
        plan = calculate_plan(
            appointment_at=payload.appointment_at,
            origin_name=payload.origin.name,
            destination_name=payload.destination.name,
            waypoints=waypoints,
            legs=legs,
            prep_stages=prep_stages,
            door_buffer_minutes=payload.door_buffer_minutes,
            arrive_buffer_minutes=payload.arrive_buffer_minutes,
        )
    except ReverseInputError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    generated_at = datetime.now(timezone.utc)
    response = CalculateResponse(
        request_id=uuid4().hex[:12],
        title=payload.title,
        appointment_at=plan.appointment_at,
        wake_at=plan.wake_at,
        prep_start_at=plan.prep_start_at,
        leave_home_at=plan.door_at,
        move_start_at=plan.move_start_at,
        arrive_at=plan.arrive_at,
        prep_minutes=plan.prep_minutes,
        travel_minutes=plan.travel_minutes,
        dwell_minutes=plan.dwell_minutes,
        door_buffer_minutes=plan.door_buffer_minutes,
        arrive_buffer_minutes=plan.arrive_buffer_minutes,
        total_minutes=plan.total_minutes,
        legs=[
            LegOut(
                id=f"leg-{index + 1}",
                from_name=leg.from_name or payload.origin.name,
                to_name=leg.to_name or payload.destination.name,
                minutes=leg.minutes,
                source=leg.source,
                distance_km=leg.distance_km,
            )
            for index, leg in enumerate(plan.legs)
        ],
        steps=[
            StepOut(
                id=step.id,
                kind=step.kind,
                label=step.label,
                at=step.at,
                minutes=step.minutes,
                note=step.note,
            )
            for step in plan.steps
        ],
        warnings=warnings,
        source=route.source,
        cached=route.cached,
        generated_at=generated_at,
    )
    return response
