"""좌표만 있을 때 쓰는 이동 시간 추정.

카카오모빌리티 키가 없을 때(로컬 데모)와 실호출이 실패했을 때의 폴백이다.
직선거리에 도로 보정계수를 곱하고, 이동수단별 평균 속도와 기본 대기시간을 더한다.
정확한 값이 아니라 **앱이 즉시 동작하게 하는 값**이며, 응답의 `source` 는 항상
`estimate` 로 남겨 사용자가 실측값과 구분할 수 있게 한다.

`mobile/src/utils/estimate.ts` 와 같은 상수를 쓴다.
"""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0

# (도로 보정계수, 짧은 구간 속도, 긴 구간 속도, 짧은/긴 구간 기본 분, 구간 최소 분)
# 긴 구간은 고속도로·간선도로 비중이 커서 평균 속도를 높게 잡는다.
MODE_PROFILE = {
    "driving": (1.35, 24.0, 44.0, 6, 3, 4),
    "transit": (1.25, 20.0, 34.0, 8, 9, 6),
}
SHORT_TRIP_KM = {"driving": 8.0, "transit": 12.0}

# 좌표가 없을 때 쓰는 구간 기본값(분)
FALLBACK_LEG_MINUTES = {
    "driving": 20,
    "transit": 35,
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """두 좌표 사이 직선거리(km)."""

    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def estimate_leg_minutes(
    *,
    mode: str,
    origin: tuple[float, float] | None,
    destination: tuple[float, float] | None,
) -> tuple[int, float | None]:
    """(추정 분, 직선거리 km) 을 돌려준다. 좌표가 없으면 (기본값, None)."""

    road_factor, short_speed, long_speed, short_base, long_base, minimum = MODE_PROFILE.get(
        mode, MODE_PROFILE["driving"]
    )

    if origin is None or destination is None:
        return FALLBACK_LEG_MINUTES.get(mode, 20), None

    straight_km = haversine_km(origin[0], origin[1], destination[0], destination[1])
    road_km = straight_km * road_factor
    if road_km <= SHORT_TRIP_KM.get(mode, 8.0):
        minutes = short_base + (road_km / short_speed) * 60
    else:
        minutes = long_base + (road_km / long_speed) * 60
    return max(minimum, int(round(minutes))), round(road_km, 1)


def split_minutes(total_minutes: int, weights: list[float]) -> list[int]:
    """합계를 구간 비중대로 나눈다. 합은 반드시 `total_minutes` 와 같다."""

    if not weights:
        return []
    total_minutes = max(len(weights), int(total_minutes))
    weight_sum = sum(weights) or float(len(weights))
    raw = [total_minutes * (weight / weight_sum) for weight in weights]
    minutes = [max(1, int(round(value))) for value in raw]

    # 반올림 오차를 가장 큰 구간에서 흡수해 합계를 맞춘다.
    diff = total_minutes - sum(minutes)
    if diff:
        biggest = max(range(len(minutes)), key=lambda i: minutes[i])
        minutes[biggest] = max(1, minutes[biggest] + diff)
    return minutes
