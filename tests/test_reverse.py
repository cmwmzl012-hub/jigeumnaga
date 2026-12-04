"""역산 엔진 단위 테스트 — PRD 4.4 의 계산 예시를 그대로 고정한다."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from services.reverse import (
    LegInput,
    PrepStageInput,
    ReverseInputError,
    WaypointInput,
    calculate_plan,
)

KST = ZoneInfo("Asia/Seoul")


def at(hour: int, minute: int = 0, day: int = 5) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=KST)


def test_prd_example_without_waypoint() -> None:
    """토 13:00 약속 · 도착여유 11분 · 자동차 57분 · 현관문 10분 · 준비 60분."""

    plan = calculate_plan(
        appointment_at=at(13, 0),
        origin_name="평택 팽성",
        destination_name="동탄 롯데백화점",
        legs=[LegInput(minutes=57, source="kakao", from_name="평택 팽성", to_name="동탄 롯데백화점")],
        prep_stages=[PrepStageInput(label="일어나기·씻기·준비", minutes=60)],
        door_buffer_minutes=10,
        arrive_buffer_minutes=11,
    )

    assert plan.arrive_at == at(12, 49)
    assert plan.move_start_at == at(11, 52)
    assert plan.door_at == at(11, 42)
    assert plan.wake_at == at(10, 42)
    assert plan.prep_minutes == 60
    assert plan.travel_minutes == 57
    assert plan.total_minutes == 138


def test_prd_example_with_waypoint() -> None:
    """경유지(약국 10분), 구간 52분 + 8분."""

    plan = calculate_plan(
        appointment_at=at(13, 0),
        origin_name="평택 팽성",
        destination_name="동탄 롯데백화점",
        waypoints=[WaypointInput(name="약국", dwell_minutes=10)],
        legs=[
            LegInput(minutes=52, source="kakao", from_name="평택 팽성", to_name="약국"),
            LegInput(minutes=8, source="kakao", from_name="약국", to_name="동탄 롯데백화점"),
        ],
        prep_stages=[PrepStageInput(label="일어나기·씻기·준비", minutes=60)],
        door_buffer_minutes=10,
        arrive_buffer_minutes=11,
    )

    assert plan.travel_minutes == 60
    assert plan.dwell_minutes == 10
    assert plan.move_start_at == at(11, 39)
    assert plan.door_at == at(11, 29)
    assert plan.wake_at == at(10, 29)

    waypoint_step = next(step for step in plan.steps if step.kind == "waypoint")
    dwell_step = next(step for step in plan.steps if step.kind == "dwell")
    assert waypoint_step.at == at(12, 31)  # 11:39 + 52분
    assert dwell_step.at == at(12, 31)
    assert dwell_step.minutes == 10


def test_steps_are_ordered_and_complete() -> None:
    plan = calculate_plan(
        appointment_at=at(10, 30),
        origin_name="집",
        destination_name="언주역",
        waypoints=[WaypointInput(name="편의점", dwell_minutes=5)],
        legs=[LegInput(minutes=20), LegInput(minutes=40)],
        prep_stages=[
            PrepStageInput(label="일어나기", minutes=5),
            PrepStageInput(label="씻기", minutes=20),
            PrepStageInput(label="외출 준비", minutes=15),
        ],
        door_buffer_minutes=10,
        arrive_buffer_minutes=5,
    )

    times = [step.at for step in plan.steps]
    assert times == sorted(times)
    kinds = [step.kind for step in plan.steps]
    assert kinds == [
        "prep",
        "prep",
        "prep",
        "door",
        "travel",
        "waypoint",
        "dwell",
        "travel",
        "arrive",
        "appointment",
    ]
    assert plan.steps[-1].at == at(10, 30)
    assert plan.steps[0].at == plan.wake_at


def test_disabled_and_zero_stages_are_ignored() -> None:
    plan = calculate_plan(
        appointment_at=at(9, 0),
        origin_name="집",
        destination_name="역",
        legs=[LegInput(minutes=25)],
        prep_stages=[
            PrepStageInput(label="일어나기", minutes=5, enabled=False),
            PrepStageInput(label="씻기", minutes=20, enabled=True),
            PrepStageInput(label="바로 나가기", minutes=0, enabled=True),
        ],
        door_buffer_minutes=0,
        arrive_buffer_minutes=0,
    )

    assert plan.prep_minutes == 20
    assert [step.label for step in plan.steps if step.kind == "prep"] == ["씻기"]
    assert plan.door_at == plan.move_start_at
    assert plan.wake_at == at(8, 15)


def test_rejects_wrong_number_of_legs() -> None:
    with pytest.raises(ReverseInputError):
        calculate_plan(
            appointment_at=at(9, 0),
            origin_name="집",
            destination_name="역",
            waypoints=[WaypointInput(name="카페", dwell_minutes=5)],
            legs=[LegInput(minutes=20)],
        )


def test_rejects_too_many_waypoints() -> None:
    with pytest.raises(ReverseInputError):
        calculate_plan(
            appointment_at=at(9, 0),
            origin_name="집",
            destination_name="역",
            waypoints=[WaypointInput(name=f"경유{i}") for i in range(4)],
            legs=[LegInput(minutes=10) for _ in range(5)],
        )


def test_rejects_zero_minute_leg() -> None:
    with pytest.raises(ReverseInputError):
        calculate_plan(
            appointment_at=at(9, 0),
            origin_name="집",
            destination_name="역",
            legs=[LegInput(minutes=0)],
        )
