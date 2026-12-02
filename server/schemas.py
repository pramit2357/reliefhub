"""Request bodies. All validation of outside input happens here."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 ()-]{7,20}$")]
Count = Annotated[int, Field(ge=0, le=1_000_000)]

Skill = Literal[
    "first_aid", "medical", "search_rescue", "swimming", "driving", "logistics",
    "cooking", "construction", "translation", "counselling", "communication",
]
Severity = Literal["low", "moderate", "high", "critical"]


class Place(BaseModel):
    area: Short
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class Profile(Place):
    name: Short
    phone: Phone
    skills: list[Skill] = []
    available: bool = True


class Register(Profile):
    email: Email
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: Email
    password: str = Field(max_length=128)


class HelpRequestIn(Place):
    name: Short
    phone: Phone
    category: Literal["rescue", "medical", "food", "water", "shelter", "other"]
    urgency: Literal["low", "medium", "high", "critical"]
    people: int = Field(ge=1, le=10_000)
    vulnerable: bool = False
    description: Long = ""


class RequestStatus(BaseModel):
    status: Literal["open", "in_progress", "resolved", "cancelled"]


class TaskIn(Place):
    title: Short
    description: Long = ""
    skills: list[Skill] = []
    needed: int = Field(1, ge=1, le=500)
    incident_id: int | None = None
    request_id: int | None = None


class TaskStatus(BaseModel):
    status: Literal["completed", "cancelled"]


class AssignIn(BaseModel):
    user_id: int


class AssignmentStatus(BaseModel):
    status: Literal["accepted", "declined", "completed"]


class Verification(BaseModel):
    verified: bool


class IncidentIn(Place):
    title: Short
    kind: Literal["flood", "earthquake", "fire", "cyclone", "landslide", "other"]
    severity: Severity
    status: Literal["active", "contained", "resolved"] = "active"
    description: Long = ""


class ShelterIn(Place):
    name: Short
    capacity: Count
    occupancy: Count = 0
    contact: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""

    @model_validator(mode="after")
    def _fits(self):
        if self.occupancy > self.capacity:
            raise ValueError("occupancy cannot exceed capacity")
        return self


class ResourceIn(BaseModel):
    name: Short
    category: Literal["food", "water", "medical", "shelter", "equipment", "other"]
    quantity: Count
    unit: Short
    location: Short
    minimum: Count = 0


class Adjust(BaseModel):
    delta: int = Field(ge=-1_000_000, le=1_000_000)


class AlertIn(BaseModel):
    title: Short
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    severity: Severity
    area: Short
    active: bool = True
