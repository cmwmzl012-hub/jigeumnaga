"""API 통합 테스트 — FastAPI TestClient 로 실제 응답 JSON 을 확인한다."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def base_payload(**overrides) -> dict:
    payload = {
        "title": "동탄 롯데백화점",
        "appointmentAt": "2026-12-05T13:00:00+09:00",
        "origin": {"name": "평택 팽성", "lat": 36.9654, "lng": 127.0553},
        "destination": {"name": "동탄 롯데백화점", "lat": 37.2006, "lng": 127.0735},
        "waypoints": [],
        "prepStages": [
            {"id": "wake", "label": "일어나기", "minutes": 5, "enabled": True},
            {"id": "wash", "label": "씻기", "minutes": 20, "enabled": True},
            {"id": "ready", "label": "외출 준비", "minutes": 35, "enabled": True},
        ],
        "travelMode": "driving",
        "doorBufferMinutes": 10,
        "arriveBufferMinutes": 11,
    }
    payload.update(overrides)
    return payload


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "kakaoConfigured" in body


def test_config_reports_demo_mode_without_keys() -> None:
    response = client.get("/api/v1/config")
    assert response.status_code == 200
    body = response.json()
    assert body["version"]
    assert isinstance(body["kakaoConfigured"], bool)
    assert body["demoMode"] is (not body["kakaoConfigured"])


def test_calculate_returns_backward_timeline() -> None:
    response = client.post("/api/v1/calculate", json=base_payload())
    assert response.status_code == 200, response.text
    body = response.json()

    # 키가 없으므로 추정값으로 즉시 답한다.
    assert body["source"] == "estimate"
    assert all(leg["minutes"] >= 1 for leg in body["legs"])
    assert body["prepMinutes"] == 60

    kinds = [step["kind"] for step in body["steps"]]
    assert kinds[0] == "prep"
    assert "door" in kinds
    assert kinds[-2:] == ["arrive", "appointment"]
    assert body["steps"][-1]["at"] == body["appointmentAt"]

    # 역산이 맞는지: 기상 + 준비 + 현관문 + 여유 = 약속
    assert body["totalMinutes"] == (
        body["prepMinutes"]
        + body["doorBufferMinutes"]
        + body["travelMinutes"]
        + body["dwellMinutes"]
        + body["arriveBufferMinutes"]
    )


def test_naive_datetime_is_read_as_kst() -> None:
    response = client.post("/api/v1/calculate", json=base_payload(appointmentAt="2026-12-05T13:00:00"))
    assert response.status_code == 200, response.text
    assert response.json()["appointmentAt"].endswith("+09:00")


def test_three_waypoints_with_dwell() -> None:
    payload = base_payload(
        waypoints=[
            {"place": {"name": "약국", "lat": 36.99, "lng": 127.06}, "dwellMinutes": 10},
            {"place": {"name": "카페", "lat": 37.05, "lng": 127.07}, "dwellMinutes": 15},
            {"place": {"name": "은행", "lat": 37.12, "lng": 127.07}, "dwellMinutes": 0},
        ]
    )
    response = client.post("/api/v1/calculate", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["legs"]) == 4
    assert body["dwellMinutes"] == 25
    assert [step["kind"] for step in body["steps"]].count("dwell") == 2


def test_fourth_waypoint_is_rejected() -> None:
    payload = base_payload(
        waypoints=[{"place": {"name": f"경유{i}"}, "dwellMinutes": 5} for i in range(4)]
    )
    response = client.post("/api/v1/calculate", json=payload)
    assert response.status_code == 422


def test_over_long_prep_is_rejected() -> None:
    payload = base_payload(
        prepStages=[
            {"id": "a", "label": "씻기", "minutes": 120, "enabled": True},
            {"id": "b", "label": "준비", "minutes": 130, "enabled": True},
        ]
    )
    response = client.post("/api/v1/calculate", json=payload)
    assert response.status_code == 422


def test_travel_minutes_override_is_split_across_legs() -> None:
    payload = base_payload(
        travelMinutesOverride=60,
        waypoints=[{"place": {"name": "약국"}, "dwellMinutes": 0}],
    )
    response = client.post("/api/v1/calculate", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert sum(leg["minutes"] for leg in body["legs"]) == 60
    assert all(leg["source"] == "manual" for leg in body["legs"])


def test_transit_mode_warns_about_estimate() -> None:
    response = client.post("/api/v1/calculate", json=base_payload(travelMode="transit"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "estimate"
    assert any("대중교통" in warning for warning in body["warnings"])


def test_transit_arrivals_need_tago_key() -> None:
    response = client.get("/api/v1/transit/arrivals", params={"cityCode": "25", "nodeId": "02161"})
    # 키가 없으면 503 + 안내 문구. 키가 있는 환경이면 200/502.
    assert response.status_code in (200, 502, 503)


def test_openapi_schema_has_calculate_route() -> None:
    schema = client.get("/openapi.json").json()
    assert "/api/v1/calculate" in schema["paths"]
    assert "CalculateRequest" in schema["components"]["schemas"]


def test_calculate_rejects_empty_place_name() -> None:
    payload = base_payload()
    payload["origin"]["name"] = "   "
    response = client.post("/api/v1/calculate", json=payload)
    assert response.status_code == 422


def test_generated_at_is_timezone_aware() -> None:
    body = client.post("/api/v1/calculate", json=base_payload()).json()
    assert datetime.fromisoformat(body["generatedAt"]).tzinfo is not None
