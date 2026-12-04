"""TAGO(국가대중교통정보센터) 버스 도착 정보 연동.

TAGO 는 **정류장 단위 실시간 도착 정보**를 준다. 출발지→도착지 문간 소요시간을
주는 API 가 아니므로, 이 앱에서는 "지금 출발하면 다음 버스까지 몇 분"을 보여 주는
보조 정보로 쓴다. 구간 소요시간 자체는 `services.estimates` 의 추정값을 쓴다.

키: TAGO_SERVICE_KEY (공공데이터포털 일반 인증키, Decoding 키를 넣는다)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://apis.data.go.kr/1613000"
TIMEOUT_SECONDS = 5.0


class ProviderError(RuntimeError):
    """TAGO 호출 실패."""


@dataclass
class BusArrival:
    route_no: str
    route_id: str
    minutes: int | None  # 도착까지 남은 분. 정보가 없으면 None
    stops_away: int | None
    destination: str


def _as_int(value: object) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def fetch_bus_arrivals(
    *,
    service_key: str,
    city_code: str,
    node_id: str,
    base_url: str = DEFAULT_BASE_URL,
    rows: int = 10,
) -> list[BusArrival]:
    """정류장(node_id)에 곧 도착하는 버스 목록. 실패하면 ProviderError."""

    params = {
        "serviceKey": service_key,
        "cityCode": city_code,
        "nodeId": node_id,
        "numOfRows": rows,
        "pageNo": 1,
        "_type": "json",
    }
    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/BusSttnInfoInqireService/getSttnAcctoArrvlTisList",
            params=params,
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as error:
        status = error.response.status_code if error.response is not None else "?"
        raise ProviderError(f"TAGO 응답 오류 {status}") from error
    except (httpx.HTTPError, ValueError) as error:
        raise ProviderError(f"TAGO 호출 실패: {error}") from error

    body = payload.get("response") if isinstance(payload, dict) else None
    if body is None:
        raise ProviderError("TAGO 응답 형식이 예상과 달라요.")
    header = body.get("header") or {}
    if str(header.get("resultCode", "00")) not in ("00", "0"):
        raise ProviderError(f"TAGO 결과 코드 {header.get('resultCode')}: {header.get('resultMsg', '')}")

    items = ((body.get("body") or {}).get("items") or {}).get("item") or []
    if isinstance(items, dict):
        items = [items]

    arrivals: list[BusArrival] = []
    for item in items:
        arrivals.append(
            BusArrival(
                route_no=str(item.get("routeno", "")),
                route_id=str(item.get("routeid", "")),
                minutes=_as_int(item.get("arrtime")),
                stops_away=_as_int(item.get("arrprevstationcnt")),
                destination=str(item.get("routedestNm", "")),
            )
        )
    arrivals.sort(key=lambda arrival: (arrival.minutes is None, arrival.minutes or 0))
    return arrivals
