from datetime import datetime, timezone
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import re

MAX_DB_ID = 2**63 - 1
DbId = Annotated[int, Field(gt=0, le=MAX_DB_ID)]

class SafeInput(BaseModel):
    """Reject null characters and invalid Unicode before writing text to SQL."""
    @field_validator("*")
    @classmethod
    def valid_text_encoding(cls, v):
        values = v if isinstance(v, list) else [v]
        for text in values:
            if isinstance(text, str):
                if "\x00" in text:
                    raise ValueError("Text cannot contain null characters")
                try:
                    text.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise ValueError("Text must be valid Unicode") from exc
        return v


class Register(SafeInput):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8,max_length=128)
    role: Literal["owner","seeker"]
    @field_validator("email")
    @classmethod
    def email_format(cls, v):
        v=v.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", v):
            raise ValueError("Enter a valid email")
        return v
    @field_validator("name")
    @classmethod
    def name_format(cls, v):
        if len(v.strip())<2: raise ValueError("Enter a name")
        return v.strip()

class Login(SafeInput):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)

class ListingInput(SafeInput):
    title: str = Field(min_length=3,max_length=120)
    description: str = Field(min_length=3,max_length=2500)
    city: str = Field(min_length=2,max_length=80)
    locality: str = Field(min_length=2,max_length=100)
    address: str = Field(default="",max_length=250)
    rent: int = Field(gt=0,le=1000000)
    deposit: int = Field(default=0,ge=0,le=3000000)
    # None means not disclosed; zero means covered/no additional cost.
    utilities_cost: int | None = Field(default=None,ge=0,le=1000000)
    food_cost: int | None = Field(default=None,ge=0,le=1000000)
    other_cost: int | None = Field(default=None,ge=0,le=1000000)
    room_type: Literal["Private room","Shared room","PG","Studio"]
    gender: Literal["Any","Women only","Men only"] = "Any"
    available_beds: int = Field(default=1,ge=0,le=1000)
    amenities: list[str] = Field(default_factory=list,max_length=30)
    photos: list[str] = Field(default_factory=list,max_length=10)
    latitude: float | None = Field(default=None,ge=-90,le=90)
    longitude: float | None = Field(default=None,ge=-180,le=180)
    status: Literal["active","inactive"] = "active"
    @field_validator("title","description","city","locality")
    @classmethod
    def nonblank_listing_fields(cls, v, info):
        v = v.strip()
        minimum = 2 if info.field_name in ("city","locality") else 3
        if len(v) < minimum:
            raise ValueError("Please enter a valid nonblank listing detail")
        return v
    @field_validator("photos")
    @classmethod
    def local_photos(cls, values):
        if any(not re.fullmatch(r"/(?:uploads|images)/[a-zA-Z0-9_.-]+", v) or ".." in v for v in values):
            raise ValueError("Use images uploaded to RentEase")
        return values
    @field_validator("amenities")
    @classmethod
    def valid_amenities(cls, v):
        if any(not x.strip() or len(x)>70 for x in v): raise ValueError("Invalid amenity")
        return v
    @model_validator(mode="after")
    def valid_coords(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude are required")
        return self

class ConversationInput(SafeInput):
    listing_id: DbId

class MessageInput(SafeInput):
    body: str = Field(min_length=1,max_length=2500)
    @field_validator("body")
    @classmethod
    def strip_body(cls, v):
        if not v.strip(): raise ValueError("Message cannot be blank")
        return v.strip()

class VisitInput(SafeInput):
    listing_id: DbId
    scheduled_at: datetime
    note: str = Field(default="",max_length=1000)
    @field_validator("scheduled_at")
    @classmethod
    def future_visit(cls, v):
        if v.tzinfo is None: v=v.replace(tzinfo=timezone.utc)
        if v <= datetime.now(timezone.utc): raise ValueError("Select a future visit time")
        return v.astimezone(timezone.utc)

class VisitStatus(SafeInput):
    status: Literal["accepted","declined","cancelled","completed"]

class ReportInput(SafeInput):
    reason: str = Field(min_length=5,max_length=1000)
    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls,v):
        v=v.strip()
        if len(v)<5: raise ValueError("Provide a report reason")
        return v


class ListingModeration(SafeInput):
    model_config = ConfigDict(extra="forbid")
    verified: bool | None = None
    status: Literal["active","inactive","suspended"] | None = None
    @model_validator(mode="after")
    def at_least_one_change(self):
        if self.verified is None and self.status is None:
            raise ValueError("Provide a verification or status change")
        return self

class ReportModeration(SafeInput):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open","resolved","dismissed"]


class RoommateProfileInput(SafeInput):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    city: str = Field(default="",max_length=80)
    budget_max: int | None = Field(default=None,gt=0,le=1000000)
    schedule: Literal["early","late","flexible"] = "flexible"
    cleanliness: Literal["structured","relaxed","flexible"] = "flexible"
    quiet: Literal["quiet","social","flexible"] = "flexible"

    @field_validator("city")
    @classmethod
    def city_only(cls,v):
        v=" ".join(v.split())
        if any(not (char.isalpha() or char in " -'’") for char in v):
            raise ValueError("Enter a city only, not an address or contact information")
        return v

    @model_validator(mode="after")
    def opt_in_city(self):
        if self.enabled and (len(self.city)<2 or not any(char.isalpha() for char in self.city)):
            raise ValueError("Enter your preferred city before enabling roommate matching")
        return self
