"""요청·응답 스키마.

JSON 은 앱에서 쓰기 편하도록 camelCase 로 주고받는다. 파이썬 내부는 snake_case.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

KST = ZoneInfo("Asia/Seoul")

MAX_WAYPOINTS = 3
MAX_PREP_STAGES = 8


def to_camel(value: str) -> str:
    head, *rest = value.split("_")
    return head + "".join(word.capitalize() for word in rest)


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class Place(CamelModel):
    name: str = Field(min_length=1, max_length=80)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class PrepStage(CamelModel):
    id: str = Field(default="stage", max_length=32)
    label: str = Field(min_length=1, max_length=24)
    minutes: int = Field(default=10, ge=0, le=180)
    enabled: bool = True


class Waypoint(CamelModel):
    id: str | None = Field(default=None, max_length=32)
    place: Place
    dwell_minutes: int = Field(default=0, ge=0, le=60, alias="dwellMinutes")


class CalculateRequest(CamelModel):
    title: str = Field(default="약속", max_length=40)
    appointment_at: datetime
    origin: Place
    destination: Place
    waypoints: list[Waypoint] = Field(default_factory=list, max_length=MAX_WAYPOINTS)
    prep_stages: list[PrepStage] = Field(
        default_factory=lambda: default_prep_stages(),
        max_length=MAX_PREP_STAGES,
    )
    travel_mode: Literal["driving", "transit"] = "driving"
    door_buffer_minutes: int = Field(default=10, ge=0, le=60)
    arrive_buffer_minutes: int = Field(default=5, ge=0, le=60)
    travel_minutes_override: int | None = Field(default=None, ge=1, le=600)

    @field_validator("appointment_at")
    @classmethod
    def _assume_kst(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=KST)
        return value

    @model_validator(mode="after")
    def _check_prep_total(self) -> "CalculateRequest":
        total = sum(stage.minutes for stage in self.prep_stages if stage.enabled)
        if total > 240:
            raise ValueError("준비 시간 합계가 240분을 넘어요. 단계별 시간을 줄여 주세요.")
        names = [waypoint.place.name for waypoint in self.waypoints]
        if len(set(names)) != len(names):
            raise ValueError("같은 이름의 경유지를 두 번 넣을 수 없어요.")
        return self


class LegOut(CamelModel):
    id: str
    from_name: str
    to_name: str
    minutes: int
    source: str
    distance_km: float | None = None


class StepOut(CamelModel):
    id: str
    kind: str
    label: str
    at: datetime
    minutes: int = 0
    note: str | None = None


class CalculateResponse(CamelModel):
    request_id: str
    title: str
    appointment_at: datetime
    wake_at: datetime
    prep_start_at: datetime
    leave_home_at: datetime
    move_start_at: datetime
    arrive_at: datetime
    prep_minutes: int
    travel_minutes: int
    dwell_minutes: int
    door_buffer_minutes: int
    arrive_buffer_minutes: int
    total_minutes: int
    legs: list[LegOut]
    steps: list[StepOut]
    warnings: list[str] = Field(default_factory=list)
    source: str
    cached: bool = False
    generated_at: datetime


class ProviderStatus(CamelModel):
    kakao_configured: bool
    tago_configured: bool
    travel_mode_default: str
    demo_mode: bool
    version: str


class HealthResponse(CamelModel):
    status: str
    version: str
    kakao_configured: bool
    tago_configured: bool
    server_time: datetime


class BusArrivalOut(CamelModel):
    route_no: str
    route_id: str
    minutes: int | None = None
    stops_away: int | None = None
    destination: str


class BusArrivalsResponse(CamelModel):
    node_id: str
    city_code: str
    arrivals: list[BusArrivalOut]


def default_prep_stages() -> list[PrepStage]:
    """앱 첫 실행 때 쓰는 기본 준비 루틴 (합계 50분)."""

    return [
        PrepStage(id="wake", label="일어나기", minutes=5),
        PrepStage(id="wash", label="씻기", minutes=20),
        PrepStage(id="dress", label="옷 고르기", minutes=10),
        PrepStage(id="ready", label="외출 준비", minutes=15),
    ]
