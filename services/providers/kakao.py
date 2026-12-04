"""카카오모빌리티 자동차 길찾기 연동.

키가 없으면 이 모듈은 호출되지 않는다(`services.providers.route_legs` 참고).
경유지가 있어도 **입력한 순서 그대로** 한 번에 조회하며, 카카오는 경유지 최대 5곳을 받는다.
이 앱은 MVP 규칙상 3곳까지만 보낸다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://apis-navi.kakaomobility.com"
TIMEOUT_SECONDS = 6.0


class ProviderError(RuntimeError):
    """외부 API 호출 실패. 호출부는 추정값으로 폴백한다."""


@dataclass
class KakaoLeg:
    minutes: int
    distance_km: float | None


def _format_point(point: dict) -> str:
    lat, lng = point.get("lat"), point.get("lng")
    if lat is None or lng is None:
        raise ProviderError("좌표가 없는 장소는 카카오 길찾기에 넣을 수 없어요.")
    return f"{lng},{lat}"


def fetch_driving_legs(
    *,
    api_key: str,
    places: list[dict],
    base_url: str = DEFAULT_BASE_URL,
) -> list[KakaoLeg]:
    """출발지 → (경유지…) → 도착지 구간별 소요 시간을 초 단위 응답에서 분으로 바꾼다."""

    if len(places) < 2:
        raise ProviderError("출발지와 도착지가 모두 필요해요.")

    params = {
        "origin": _format_point(places[0]),
        "destination": _format_point(places[-1]),
        "priority": "RECOMMEND",
        "alternatives": "false",
        "road_details": "false",
        "summary": "false",
    }
    if len(places) > 2:
        params["waypoints"] = "|".join(_format_point(point) for point in places[1:-1])

    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/v1/directions",
            params=params,
            headers={"Authorization": f"KakaoAK {api_key}", "Content-Type": "application/json"},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as error:
        detail = error.response.text[:200] if error.response is not None else ""
        raise ProviderError(f"카카오 길찾기 응답 오류 {error.response.status_code if error.response else '?'} {detail}") from error
    except (httpx.HTTPError, ValueError) as error:
        raise ProviderError(f"카카오 길찾기 호출 실패: {error}") from error

    routes = payload.get("routes") or []
    if not routes:
        raise ProviderError("카카오 길찾기 응답에 경로가 없어요.")

    route = routes[0]
    result_code = route.get("result_code", 0)
    if result_code not in (0, "0"):
        raise ProviderError(f"카카오 길찾기 실패 코드 {result_code}: {route.get('result_msg', '')}")

    legs_needed = len(places) - 1
    sections = route.get("sections") or []

    if len(sections) == legs_needed:
        legs = []
        for section in sections:
            seconds = float(section.get("duration") or 0)
            distance_m = section.get("distance")
            legs.append(
                KakaoLeg(
                    minutes=max(1, int(round(seconds / 60))),
                    distance_km=round(distance_m / 1000, 1) if distance_m else None,
                )
            )
        return legs

    # 구간 정보가 없으면 전체 시간을 거리 비중으로 나눈다(sections 미제공 응답 대비).
    summary = route.get("summary") or {}
    total_seconds = float(summary.get("duration") or 0)
    if total_seconds <= 0:
        raise ProviderError("카카오 길찾기 응답에 소요 시간이 없어요.")

    total_minutes = max(legs_needed, int(round(total_seconds / 60)))
    per_leg = max(1, total_minutes // legs_needed)
    legs = [KakaoLeg(minutes=per_leg, distance_km=None) for _ in range(legs_needed)]
    legs[0] = KakaoLeg(minutes=total_minutes - per_leg * (legs_needed - 1), distance_km=None)
    logger.debug("카카오 sections 없음 — 전체 %s분을 %s구간으로 나눔", total_minutes, legs_needed)
    return legs
