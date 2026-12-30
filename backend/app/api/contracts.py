from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Credentials(Input):
    email: str = Field(min_length=3,max_length=254)
    password: Annotated[str, StringConstraints(strip_whitespace=False,min_length=12,max_length=128)]
    portal: Literal["citizen", "authority"] | None = None


class Registration(Credentials):
    name: str = Field(min_length=1,max_length=80)


class Profile(Input):
    name: str = Field(min_length=1,max_length=80)
    area_id: str | None = None


class UserUpdate(Input):
    role: Literal["citizen","officer","responder","admin"]
    active: bool = True


class Point(Input):
    lat: float | None = Field(default=None,ge=-90,le=90)
    lon: float | None = Field(default=None,ge=-180,le=180)

    @model_validator(mode="after")
    def paired(self):
        if (self.lat is None)!=(self.lon is None):
            raise ValueError("Both coordinates are required")
        return self


class Report(Point):
    client_id: str = Field(min_length=16,max_length=64)
    text: str = Field(min_length=1,max_length=2000)
    landmark: str | None = Field(default=None,max_length=200)
    people: int | None = Field(default=None,ge=1,le=100000)
    emergency: bool = False


class Review(Input):
    version: int = Field(ge=1)
    needs_boat: bool
    people: int | None = Field(default=None,ge=1,le=100000)


class Zone(Input):
    name: str = Field(min_length=1,max_length=100)
    south: float = Field(ge=-90,le=90)
    west: float = Field(ge=-180,le=180)
    north: float = Field(ge=-90,le=90)
    east: float = Field(ge=-180,le=180)

    @model_validator(mode="after")
    def bounds(self):
        if self.south>=self.north or self.west>=self.east:
            raise ValueError("Invalid zone bounds")
        return self


def utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Time zone required")
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


class Observation(Input):
    zone_id: str
    kind: Literal["weather","rainfall","water_level"]
    value: float
    source: str = Field(min_length=1,max_length=120)
    observed_at: datetime

    @model_validator(mode="after")
    def check_measurement(self):
        utc(self.observed_at)
        if self.observed_at > datetime.now(timezone.utc):
            raise ValueError("Observation cannot be in the future")
        if self.kind=="weather" and not -90<=self.value<=65:
            raise ValueError("Weather temperature must be Celsius within supported range")
        if self.kind!="weather" and self.value<0:
            raise ValueError("Negative measurement")
        return self


class Prediction(Input):
    zone_id: str
    issued_at: datetime
    valid_at: datetime
    depth_cm: float = Field(ge=0)
    band: Literal["Low","Moderate","High","Unknown"]
    source: str = Field(min_length=1,max_length=120)
    uncertainty: str = Field(min_length=1,max_length=500)

    @model_validator(mode="after")
    def times(self):
        if utc(self.valid_at)<=utc(self.issued_at) or self.issued_at>datetime.now(timezone.utc):
            raise ValueError("Invalid prediction validity")
        return self


class Team(Point):
    name: str = Field(min_length=1,max_length=100)
    has_boat: bool = False


class Membership(Input):
    account_id: str


class Resource(Input):
    name: str = Field(min_length=1,max_length=100)
    quantity: int = Field(ge=0,le=1000000)


class Quantity(Input):
    quantity: int = Field(ge=0,le=1000000)
    expected_quantity: int = Field(ge=0,le=1000000)


class Allocation(Input):
    team_id: str
    version: int = Field(ge=1)
    resources: dict[str,int] = Field(default_factory=dict,max_length=50)

    @field_validator("resources")
    @classmethod
    def amounts(cls, value):
        if any(n<=0 or n>1000000 for n in value.values()):
            raise ValueError("Reservation quantity must be positive")
        return value


class Progress(Input):
    state: Literal["acknowledged","en_route","on_scene","completed"]


class Alert(Input):
    zone_id: str | None = None
    title: str = Field(min_length=1,max_length=100)
    body: str = Field(min_length=1,max_length=2000)
