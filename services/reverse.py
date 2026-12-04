"""역산(backward) 엔진.

약속 시각에서 거꾸로 내려와 **기상 시각 · 현관문 출발 시각 · 경유지 도착/출발 시각**을
계산한다. 모바일의 `mobile/src/utils/reverseCalculator.ts` 와 같은 규칙을 쓴다.
규칙을 바꿀 때는 두 파일을 함께 고치고 `tests/test_reverse.py` 와
`mobile/tests/reverseCalculator.test.ts` 를 모두 통과시킨다.

계산식 (PRD 4.4)
    arrive_at     = appt_at   - arrive_buffer
    move_start_at = arrive_at - travel_total - dwell_total
    door_at       = move_start_at - door_buffer
    prep_start_at = door_at   - prep_minutes
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

MAX_WAYPOINTS = 3
MAX_PREP_MINUTES = 240
MAX_LEG_MINUTES = 600


class ReverseInputError(ValueError):
    """계산에 필요한 값이 규칙을 벗어났을 때."""


SOURCE_LABELS = {
    "kakao": "실시간",
    "estimate": "추정",
    "manual": "직접 입력",
    "local": "기기 계산",
}


def source_label(source: str) -> str:
    """이동 시간 출처를 화면 문구로."""

    return SOURCE_LABELS.get(source, "추정")


@dataclass(frozen=True)
class PrepStageInput:
    """기상 · 씻기 · 외출 준비처럼 현관문 전에 하는 단계."""

    label: str
    minutes: int
    enabled: bool = True


@dataclass(frozen=True)
class WaypointInput:
    """경유지. 체류 시간은 0~60분."""

    name: str
    dwell_minutes: int = 0


@dataclass(frozen=True)
class LegInput:
    """출발지 → 경유지 → 도착지 사이의 이동 구간 하나."""

    minutes: int
    source: str = "estimate"
    from_name: str = ""
    to_name: str = ""
    distance_km: float | None = None


@dataclass
class PlanStep:
    id: str
    kind: str  # prep | door | travel | waypoint | dwell | arrive | appointment
    label: str
    at: datetime
    minutes: int = 0
    note: str | None = None


@dataclass
class ReversePlan:
    appointment_at: datetime
    wake_at: datetime
    prep_start_at: datetime
    door_at: datetime
    move_start_at: datetime
    arrive_at: datetime
    prep_minutes: int
    travel_minutes: int
    dwell_minutes: int
    door_buffer_minutes: int
    arrive_buffer_minutes: int
    steps: list[PlanStep] = field(default_factory=list)
    legs: list[LegInput] = field(default_factory=list)

    @property
    def total_minutes(self) -> int:
        return _minutes_between(self.wake_at, self.appointment_at)


def _minutes_between(start: datetime, end: datetime) -> int:
    return int(round((end - start).total_seconds() / 60))


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ReverseInputError(message)


def calculate_plan(
    *,
    appointment_at: datetime,
    origin_name: str,
    destination_name: str,
    waypoints: list[WaypointInput] | None = None,
    legs: list[LegInput] | None = None,
    prep_stages: list[PrepStageInput] | None = None,
    door_buffer_minutes: int = 10,
    arrive_buffer_minutes: int = 5,
) -> ReversePlan:
    """약속 시각에서 역산한 전체 타임라인을 만든다.

    `legs` 는 `len(waypoints) + 1` 개여야 한다. 이동 시간을 모르면
    `services.providers.route_legs()` 가 추정값을 만들어 넘긴다.
    """

    waypoints = list(waypoints or [])
    legs = list(legs or [])
    stages = list(prep_stages or [])

    _check(len(waypoints) <= MAX_WAYPOINTS, f"경유지는 최대 {MAX_WAYPOINTS}곳까지 넣을 수 있어요.")
    _check(len(legs) == len(waypoints) + 1, "이동 구간 수가 경유지 수와 맞지 않아요.")
    _check(0 <= door_buffer_minutes <= 60, "현관문 여유는 0~60분 사이여야 해요.")
    _check(0 <= arrive_buffer_minutes <= 60, "도착 여유는 0~60분 사이여야 해요.")
    for leg in legs:
        _check(1 <= leg.minutes <= MAX_LEG_MINUTES, "이동 시간은 1~600분 사이여야 해요.")
    for waypoint in waypoints:
        _check(0 <= waypoint.dwell_minutes <= 60, "경유지 체류는 0~60분 사이여야 해요.")

    active_stages = [s for s in stages if s.enabled and s.minutes > 0]
    prep_minutes = sum(s.minutes for s in active_stages)
    _check(prep_minutes <= MAX_PREP_MINUTES, "준비 시간 합계가 240분을 넘어요. 단계별 시간을 줄여 주세요.")

    travel_total = sum(leg.minutes for leg in legs)
    dwell_total = sum(w.dwell_minutes for w in waypoints)

    arrive_at = appointment_at - timedelta(minutes=arrive_buffer_minutes)
    move_start_at = arrive_at - timedelta(minutes=travel_total + dwell_total)
    door_at = move_start_at - timedelta(minutes=door_buffer_minutes)
    wake_at = door_at - timedelta(minutes=prep_minutes)

    steps: list[PlanStep] = []

    cursor = wake_at
    for index, stage in enumerate(active_stages):
        steps.append(
            PlanStep(
                id=f"prep-{index}",
                kind="prep",
                label=stage.label,
                at=cursor,
                minutes=stage.minutes,
                note="지금 일어나요" if index == 0 else None,
            )
        )
        cursor += timedelta(minutes=stage.minutes)

    steps.append(
        PlanStep(
            id="door",
            kind="door",
            label="현관문 나서기",
            at=door_at,
            minutes=door_buffer_minutes,
            note=(
                f"이동 시작까지 {door_buffer_minutes}분 여유"
                if door_buffer_minutes > 0
                else "바로 이동을 시작해요"
            ),
        )
    )

    cursor = move_start_at
    for index, leg in enumerate(legs):
        is_last = index == len(legs) - 1
        target = destination_name if is_last else waypoints[index].name
        steps.append(
            PlanStep(
                id=f"travel-{index + 1}",
                kind="travel",
                label=f"{leg.from_name or origin_name} → {leg.to_name or target}",
                at=cursor,
                minutes=leg.minutes,
                note=f"{source_label(leg.source)} 기준" if leg.source else None,
            )
        )
        cursor += timedelta(minutes=leg.minutes)

        if is_last:
            break

        waypoint = waypoints[index]
        steps.append(
            PlanStep(
                id=f"waypoint-{index + 1}",
                kind="waypoint",
                label=f"{waypoint.name} 도착",
                at=cursor,
                minutes=0,
                note=(
                    f"{waypoint.dwell_minutes}분 머물러요"
                    if waypoint.dwell_minutes > 0
                    else "바로 다음 구간으로 이동해요"
                ),
            )
        )
        if waypoint.dwell_minutes > 0:
            steps.append(
                PlanStep(
                    id=f"dwell-{index + 1}",
                    kind="dwell",
                    label=f"{waypoint.name} 체류",
                    at=cursor,
                    minutes=waypoint.dwell_minutes,
                    note="체류가 길어지면 다음 시각이 밀려요",
                )
            )
        cursor += timedelta(minutes=waypoint.dwell_minutes)

    steps.append(
        PlanStep(
            id="arrive",
            kind="arrive",
            label=f"{destination_name} 도착",
            at=arrive_at,
            minutes=0,
            note=(
                f"약속 {arrive_buffer_minutes}분 전 도착"
                if arrive_buffer_minutes > 0
                else "약속 시각에 바로 도착"
            ),
        )
    )
    steps.append(
        PlanStep(
            id="appointment",
            kind="appointment",
            label="약속 시각",
            at=appointment_at,
            minutes=0,
        )
    )

    steps.sort(key=lambda step: step.at)

    return ReversePlan(
        appointment_at=appointment_at,
        wake_at=wake_at,
        prep_start_at=wake_at,
        door_at=door_at,
        move_start_at=move_start_at,
        arrive_at=arrive_at,
        prep_minutes=prep_minutes,
        travel_minutes=travel_total,
        dwell_minutes=dwell_total,
        door_buffer_minutes=door_buffer_minutes,
        arrive_buffer_minutes=arrive_buffer_minutes,
        steps=steps,
        legs=legs,
    )
