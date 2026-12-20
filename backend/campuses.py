"""Explicitly configured college search points; never infer or invent real campuses."""
import json
import os
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

class Campus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1,max_length=80,pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=2,max_length=120)
    city: str = Field(min_length=2,max_length=80)
    latitude: float = Field(ge=-90,le=90)
    longitude: float = Field(ge=-180,le=180)
    is_demo: bool = False

# Approximate campus-area centroids, not entrances or travel-route destinations.
# OpenStreetMap way 27054439 (https://mapcarta.com/W27054439)
# OpenStreetMap way 27060028 (https://mapcarta.com/W27060028)
# Names are location references only; RentEase has no institutional affiliation.
DEFAULT_CAMPUSES = (
    Campus(id="vnit-nagpur",name="VNIT Nagpur campus area",city="Nagpur",
           latitude=21.12628,longitude=79.05106),
    Campus(id="rtmnu-nagpur",name="RTMNU campus area",city="Nagpur",
           latitude=21.14744,longitude=79.04002),
)

# Fictional reference points for the fictional seeded listings; not real colleges.
DEMO_CAMPUSES = (
    Campus(id="demo-central", name="Central Campus (demo)",city="Nagpur",
           latitude=21.1385,longitude=79.0669,is_demo=True),
    Campus(id="demo-south", name="South Campus (demo)",city="Nagpur",
           latitude=21.1205,longitude=79.0664,is_demo=True),
)

def load_campuses(demo_enabled:bool) -> dict[str,Campus]:
    """A deployment can configure actual, verified college locations via JSON."""
    raw=os.getenv("CAMPUSES_JSON","[]")
    try:
        configured=TypeAdapter(list[Campus]).validate_python(json.loads(raw))
    except (ValueError,ValidationError) as exc:
        raise RuntimeError("CAMPUSES_JSON must be a valid list of campus objects") from exc
    if any(c.is_demo or c.id.startswith("demo-") for c in configured):
        raise RuntimeError("Configured campuses must not be demo entries")
    custom={c.id:c for c in configured}
    if len(custom)!=len(configured):
        raise RuntimeError("CAMPUSES_JSON contains duplicate campus ids")
    result={c.id:c for c in DEFAULT_CAMPUSES}
    result.update(custom)
    if demo_enabled:
        result.update({c.id:c for c in DEMO_CAMPUSES})
    return result
