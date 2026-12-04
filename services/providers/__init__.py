"""이동 구간 조회 오케스트레이션.

1. 자동차 + 카카오 키 + 모든 좌표 → 카카오모빌리티 실호출 (5분 캐시)
2. 그 밖의 경우(대중교통, 키 없음, 좌표 없음, 호출 실패) → 추정값

어떤 경우에도 **응답은 즉시 나간다.** 추정값을 쓸 때는 `source` 를 `estimate` 로,
실호출 실패는 `warnings` 에 사유를 남겨 화면에서 "추정" 배지로 보이게 한다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from services.cache import TTLCache
from services.estimates import estimate_leg_minutes
from services.providers import kakao
from services.reverse import LegInput

SOURCE_KAKAO = "kakao"
SOURCE_ESTIMATE = "estimate"


@dataclass
class RouteResult:
    legs: list[LegInput]
    source: str
    warnings: list[str] = field(default_factory=list)
    cached: bool = False


def _cache_key(mode: str, places: list[dict]) -> str:
    bucket = int(time.time() // 300)
    points = "|".join(f"{round(p.get('lat'), 4)},{round(p.get('lng'), 4)}" for p in places)
    return f"{mode}:{points}:{bucket}"


def _all_have_coords(places: list[dict]) -> bool:
    return all(p.get("lat") is not None and p.get("lng") is not None for p in places)


def _estimate_legs(mode: str, places: list[dict]) -> tuple[list[LegInput], list[str]]:
    legs: list[LegInput] = []
    warnings: list[str] = []
    missing_coords = False

    for index in range(len(places) - 1):
        start, end = places[index], places[index + 1]
        start_point = (start["lat"], start["lng"]) if start.get("lat") is not None else None
        end_point = (end["lat"], end["lng"]) if end.get("lat") is not None else None
        if start_point is None or end_point is None:
            missing_coords = True
        minutes, distance_km = estimate_leg_minutes(
            mode=mode, origin=start_point, destination=end_point
        )
        legs.append(
            LegInput(
                minutes=minutes,
                source=SOURCE_ESTIMATE,
                from_name=start.get("name", ""),
                to_name=end.get("name", ""),
                distance_km=distance_km,
            )
        )

    if missing_coords:
        warnings.append("좌표가 없는 장소가 있어 이동 시간을 기본값으로 잡았어요. 장소를 검색해 고르면 더 정확해져요.")
    else:
        warnings.append("실시간 교통 정보가 없어 평균 속도로 계산했어요.")
    return legs, warnings


def route_legs(
    *,
    mode: str,
    places: list[dict],
    kakao_api_key: str | None,
    cache: TTLCache,
) -> RouteResult:
    if len(places) < 2:
        raise ValueError("출발지와 도착지가 모두 필요해요.")

    use_kakao = mode == "driving" and bool(kakao_api_key) and _all_have_coords(places)

    if use_kakao:
        key = _cache_key(mode, places)
        cached = cache.get(key)
        if cached is not None:
            return RouteResult(legs=[LegInput(**leg) for leg in cached], source=SOURCE_KAKAO, cached=True)

        try:
            kakao_legs = kakao.fetch_driving_legs(api_key=kakao_api_key or "", places=places)
        except kakao.ProviderError as error:
            estimated, warnings = _estimate_legs(mode, places)
            warnings.insert(0, f"카카오 교통 정보를 못 받아 추정값으로 계산했어요. ({error})")
            return RouteResult(legs=estimated, source=SOURCE_ESTIMATE, warnings=warnings)

        legs: list[LegInput] = []
        for index, kakao_leg in enumerate(kakao_legs):
            legs.append(
                LegInput(
                    minutes=kakao_leg.minutes,
                    source=SOURCE_KAKAO,
                    from_name=places[index].get("name", ""),
                    to_name=places[index + 1].get("name", ""),
                    distance_km=kakao_leg.distance_km,
                )
            )
        cache.set(
            key,
            [
                {
                    "minutes": leg.minutes,
                    "source": leg.source,
                    "from_name": leg.from_name,
                    "to_name": leg.to_name,
                    "distance_km": leg.distance_km,
                }
                for leg in legs
            ],
        )
        return RouteResult(legs=legs, source=SOURCE_KAKAO)

    estimated, warnings = _estimate_legs(mode, places)
    if mode == "transit":
        warnings.insert(0, "대중교통은 구간별 실시간 경로 API가 없어 평균 속도로 계산했어요. 환승 대기 시간이 더 걸릴 수 있어요.")
    elif mode == "driving" and kakao_api_key and not _all_have_coords(places):
        warnings.insert(0, "출발지·도착지 좌표가 없어 카카오 길찾기를 부르지 못했어요.")
    return RouteResult(legs=estimated, source=SOURCE_ESTIMATE, warnings=warnings)
