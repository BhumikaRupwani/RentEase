"""RentEase API. All owner actions and conversations enforce server-side authorization."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
import asyncio
import io
import json
import os
import uuid
from typing import Annotated, Literal
from math import asin, cos, radians, sin, sqrt

from fastapi import FastAPI, APIRouter, Depends, HTTPException, Query, Path, UploadFile, File, WebSocket, WebSocketDisconnect, Response, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, UnidentifiedImageError

from .database import db, init_db, POSTGRES
from .schemas import (Register, Login, ListingInput, ConversationInput, MessageInput, VisitInput,
                      VisitStatus, ReportInput, ListingModeration, ReportModeration, RoommateProfileInput, MAX_DB_ID)
from .security import hash_password, check_password, current_user, require_role, token_for, user_from_token
from .seed import seed_demo
from .campuses import load_campuses
from .media import init_media_table, store_image, get_image
from .bootstrap import bootstrap_admin
from .rate_limit import init_rate_limit_table, check_auth_rate, check_write_rate

DEMO_SEED=os.getenv("DEMO_SEED","0" if os.getenv("ENVIRONMENT")=="production" else "1").lower() in ("1","true","yes")
if os.getenv("ENVIRONMENT")=="production" and DEMO_SEED:
    raise RuntimeError("DEMO_SEED must remain disabled in production")
if os.getenv("ENVIRONMENT")=="production" and not POSTGRES:
    raise RuntimeError("Production requires DATABASE_URL pointing to PostgreSQL")
CAMPUSES=load_campuses(DEMO_SEED)

def now():
    return datetime.now(timezone.utc).isoformat()

@asynccontextmanager
async def lifespan(app):
    init_db()
    init_media_table()
    init_rate_limit_table()
    if DEMO_SEED:
        seed_demo()
    bootstrap_admin()
    yield

app=FastAPI(title="RentEase API",version="1.0.0",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=os.getenv("CORS_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(","),
                   allow_credentials=False,allow_methods=["GET","POST","PATCH","DELETE"],allow_headers=["Authorization","Content-Type"])
api=APIRouter(prefix="/api/v1")
PathId = Annotated[int, Path(gt=0,le=MAX_DB_ID)]
# Keep the established detail/loc/msg format without echoing submitted credentials
# or returning non-JSON-safe validation context objects.
@app.exception_handler(RequestValidationError)
async def validation_error(request:Request, exc:RequestValidationError):
    return JSONResponse(status_code=422, content={"detail":[
        {key:error[key] for key in ("type","loc","msg") if key in error}
        for error in exc.errors()
    ]})


@api.get("/health")
def health():
    with db() as conn: conn.one("SELECT 1 AS ok")
    return {"status":"ok","version":app.version,"database":"postgresql" if POSTGRES else "sqlite","demo_seed":DEMO_SEED}

@api.post("/auth/register",status_code=201)
def register(data:Register,request:Request):
    check_auth_rate(request,"register",data.email)
    password_hash=hash_password(data.password)
    with db() as conn:
        user=conn.one("""INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)
                      ON CONFLICT(email) DO NOTHING RETURNING id,name,email,role""",
                      (data.name,data.email,password_hash,data.role,now()))
        if not user: raise HTTPException(409,"This email is already registered")
    return {"access_token":token_for(user),"user":user,"token_type":"bearer"}

@api.post("/auth/login")
def login(data:Login,request:Request):
    check_auth_rate(request,"login",data.email.strip().lower())
    with db() as conn:
        user=conn.one("SELECT * FROM users WHERE email=?",(data.email.strip().lower(),))
    if not user or not check_password(data.password,user["password_hash"]):
        raise HTTPException(401,"Incorrect email or password")
    public={k:user[k] for k in ("id","name","email","role")}
    return {"access_token":token_for(public),"user":public,"token_type":"bearer"}

@api.get("/auth/me")
def me(user=Depends(current_user)):
    return user

FRESH_DAYS = 7

LISTING_QUERY="SELECT l.*,u.name AS owner_name FROM listings l JOIN users u ON l.owner_id=u.id"
def listing_out(row):
    row=dict(row)
    for field in ("amenities","photos"): row[field]=json.loads(row[field])
    row["verified"]=bool(row["verified"])
    row["is_demo"]=bool(row["is_demo"])
    stamp=row["availability_confirmed_at"]
    row["availability_freshness"]="unknown"
    if stamp:
        try:
            confirmed=datetime.fromisoformat(stamp)
            if confirmed.tzinfo is None:
                confirmed=confirmed.replace(tzinfo=timezone.utc)
            row["availability_freshness"]="fresh" if confirmed >= datetime.now(timezone.utc)-timedelta(days=FRESH_DAYS) else "stale"
        except (ValueError,TypeError):
            row["availability_confirmed_at"]=None
    return row

def listing_get(conn, listing_id):
    row=conn.one(LISTING_QUERY+" WHERE l.id=?", (listing_id,))
    if not row: raise HTTPException(404,"Listing not found")
    return row

def distance_km(lat1,lon1,lat2,lon2):
    dlat,dlon=radians(lat2-lat1),radians(lon2-lon1)
    a=sin(dlat/2)**2+cos(radians(lat1))*cos(radians(lat2))*sin(dlon/2)**2
    return 6371*2*asin(sqrt(max(0,min(1,a))))

@api.get("/campuses")
def campuses():
    return [c.model_dump() for c in CAMPUSES.values()]

def rank_match(listing, max_rent, radius_km, preferred):
    """Explainable weighted rules; not a learned model or likelihood estimate."""
    points,total,reasons=0.,0.,[]
    def component(weight,value,reason=None):
        nonlocal points,total
        total += weight
        points += weight*max(0.,min(1.,value))
        if reason:
            reasons.append(reason)
    beds=listing["available_beds"]
    component(25,1 if beds>0 else 0,f"{beds} beds available" if beds>0 else None)
    component(15,1 if listing["verified"] else 0,"Verified property" if listing["verified"] else None)
    try:
        timestamp=datetime.fromisoformat(listing["availability_confirmed_at"])
        if timestamp.tzinfo is None:
            timestamp=timestamp.replace(tzinfo=timezone.utc)
        days=max(0,(datetime.now(timezone.utc)-timestamp).total_seconds()/86400)
        component(15,max(0,1-days/30),"Availability confirmed in the past 7 days" if days<=FRESH_DAYS else None)
    except (ValueError,TypeError):
        component(15,0)
    if max_rent and max_rent>0:
        below=listing["rent"]<=max_rent
        component(25,(0.6+0.4*(1-listing["rent"]/max_rent)) if below else 0,
                  "Within your budget" if below else None)
    if "distance_km" in listing:
        distance=listing["distance_km"]
        limit=radius_km or 10
        component(25,max(0,1-distance/limit) if distance is not None else 0,
                  f"{distance:.2f} km straight-line distance" if distance is not None else None)
    if preferred:
        overlap=preferred.intersection({a.lower() for a in listing["amenities"]})
        component(15,len(overlap)/len(preferred),
                  f"{len(overlap)} of {len(preferred)} preferred amenities" if overlap else None)
    listing["match_score"]=round(points/total*100) if total else 0
    listing["match_reasons"]=reasons

@api.get("/listings")
def listings(search:str=Query(default="",max_length=250,pattern=r"^[^\x00]*$"), city:str=Query(default="",max_length=80,pattern=r"^[^\x00]*$"), min_rent:int|None=Query(default=None,ge=0,le=1000000), max_rent:int|None=Query(default=None,ge=0,le=1000000),
             room_type:str=Query(default="",max_length=40,pattern=r"^[^\x00]*$"),gender:str=Query(default="",max_length=40,pattern=r"^[^\x00]*$"),amenities:str=Query(default="",max_length=2200,pattern=r"^[^\x00]*$"),available_only:bool=True,fresh_only:bool=False,
             latitude:float|None=Query(default=None,ge=-90,le=90),longitude:float|None=Query(default=None,ge=-180,le=180),
             radius_km:float|None=Query(default=None,gt=0,le=100),sort:str="recent",
             campus_id:str=Query(default="",max_length=100),preferred_amenities:str=Query(default="",max_length=2200)):
    campus=None
    if campus_id:
        campus=CAMPUSES.get(campus_id)
        if not campus: raise HTTPException(404,"Campus not found")
        if latitude is not None or longitude is not None:
            raise HTTPException(422,"Choose a campus or enter coordinates, not both")
        latitude,longitude=campus.latitude,campus.longitude
        radius_km=radius_km or 5
    if (latitude is None)!=(longitude is None) or (radius_km is not None and latitude is None):
        raise HTTPException(422,"Radius search requires a campus or both coordinates")
    if min_rent is not None and max_rent is not None and min_rent>max_rent:
        raise HTTPException(422,"Minimum rent cannot exceed maximum rent")
    where=["l.status='active'"]
    params=[]
    if campus and campus.is_demo: where.append("l.is_demo=1")
    if campus and not campus.is_demo: where.append("l.is_demo=0")
    if available_only: where.append("l.available_beds>0")
    if fresh_only:
        where.append("l.availability_confirmed_at>=?")
        params.append((datetime.now(timezone.utc)-timedelta(days=FRESH_DAYS)).isoformat())
    if search:
        like="%"+search.strip().lower()+"%"
        where.append("(LOWER(l.title) LIKE ? OR LOWER(l.description) LIKE ? OR LOWER(l.locality) LIKE ? OR LOWER(l.city) LIKE ?)")
        params.extend([like]*4)
    if city: where.append("LOWER(l.city) LIKE ?");params.append("%"+city.strip().lower()+"%")
    if room_type and room_type.lower() not in ("all","any"): where.append("LOWER(l.room_type)=?");params.append(room_type.lower())
    if gender and gender.lower() not in ("all","any"): where.append("(LOWER(l.gender)=? OR l.gender='Any')");params.append(gender.lower())
    if min_rent is not None: where.append("l.rent>=?");params.append(min_rent)
    if max_rent is not None: where.append("l.rent<=?");params.append(max_rent)
    order={"rent_asc":"l.rent ASC","rent_desc":"l.rent DESC","recent":"l.updated_at DESC"}.get(sort,"l.updated_at DESC")
    with db() as conn:
        result=[listing_out(x) for x in conn.all(LISTING_QUERY+" WHERE "+" AND ".join(where)+" ORDER BY "+order+" LIMIT 500",params)]
    if amenities:
        required={x.strip().lower() for x in amenities.split(",")}
        result=[x for x in result if required.issubset({a.lower() for a in x["amenities"]})]
    if latitude is not None and longitude is not None:
        nearby=[]
        for x in result:
            distance=distance_km(latitude,longitude,x["latitude"],x["longitude"]) if x["latitude"] is not None and x["longitude"] is not None else None
            if radius_km is not None and (distance is None or distance>radius_km):
                continue
            x["distance_km"]=round(distance,2) if distance is not None else None
            nearby.append(x)
        result=nearby
        if sort=="distance": result.sort(key=lambda x:x["distance_km"] if x["distance_km"] is not None else float("inf"))
    if sort=="match":
        preferred={a.strip().lower() for a in (preferred_amenities or amenities).split(",") if a.strip()}
        for x in result:
            rank_match(x,max_rent,radius_km,preferred)
        result.sort(key=lambda x:(-x["match_score"],x["rent"],x["id"]))
    return result

@api.get("/listings/{listing_id}")
def listing_detail(listing_id:PathId):
    with db() as conn:
        row=listing_get(conn,listing_id)
        if row["status"]!="active": raise HTTPException(404,"Listing not found")
        return listing_out(row)

@api.get("/owner/listings")
def owner_listings(user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        return [listing_out(x) for x in conn.all(LISTING_QUERY+" WHERE l.owner_id=? ORDER BY l.updated_at DESC",(user["id"],))]

@api.get("/owner/analytics")
def owner_analytics(user=Depends(current_user)):
    require_role(user,"owner")
    # Independent counts avoid multiplying records through multiple joins.
    with db() as conn:
        rows=conn.all("""SELECT l.id,l.title,l.status,l.available_beds,l.is_demo,
                (SELECT COUNT(*) FROM favorites f WHERE f.listing_id=l.id) AS favorites,
                (SELECT COUNT(*) FROM conversations c WHERE c.listing_id=l.id) AS conversations,
                (SELECT COUNT(*) FROM visits v WHERE v.listing_id=l.id) AS visits,
                (SELECT COUNT(*) FROM visits v WHERE v.listing_id=l.id AND v.status='pending') AS pending_visits,
                (SELECT COUNT(*) FROM visits v WHERE v.listing_id=l.id AND v.status='accepted') AS accepted_visits,
                (SELECT COUNT(*) FROM visits v WHERE v.listing_id=l.id AND v.status='completed') AS completed_visits
                FROM listings l WHERE l.owner_id=? ORDER BY l.updated_at DESC,l.id DESC""",(user["id"],))
    # Demo listings remain identified; no synthetic metrics are generated.
    return {
        "total_listings":len(rows),
        "active_listings":sum(row["status"]=="active" for row in rows),
        "available_beds":sum(row["available_beds"] for row in rows if row["status"]=="active"),
        "total_favorites":sum(row["favorites"] for row in rows),
        "total_conversations":sum(row["conversations"] for row in rows),
        "total_visits":sum(row["visits"] for row in rows),
        "pending_visits":sum(row["pending_visits"] for row in rows),
        "accepted_visits":sum(row["accepted_visits"] for row in rows),
        "completed_visits":sum(row["completed_visits"] for row in rows),
        "listings":rows,
    }

def listing_values(data):
    vals=data.model_dump()
    vals["amenities"]=json.dumps(vals["amenities"])
    vals["photos"]=json.dumps(vals["photos"])
    vals["updated_at"]=now()
    return vals

@api.post("/listings",status_code=201)
def create_listing(data:ListingInput,user=Depends(current_user)):
    require_role(user,"owner")
    vals={"owner_id":user["id"],**listing_values(data),"availability_confirmed_at":now()}
    keys=list(vals)
    with db() as conn:
        row=conn.one(f"INSERT INTO listings({','.join(keys)}) VALUES({','.join(['?']*len(keys))}) RETURNING id",list(vals.values()))
        return listing_out(listing_get(conn,row["id"]))

@api.patch("/listings/{listing_id}")
def update_listing(listing_id:PathId,data:dict,user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        old=listing_get(conn,listing_id)
        if old["owner_id"]!=user["id"]: raise HTTPException(403,"You do not own this property")
        if old["status"]=="suspended": raise HTTPException(403,"This listing is suspended pending moderation")
        merged={k:listing_out(old).get(k) for k in ListingInput.model_fields}
        merged.update({k:v for k,v in data.items() if k in ListingInput.model_fields})
        try: parsed=ListingInput.model_validate(merged)
        except Exception as exc: raise HTTPException(422,"Invalid listing details") from exc
        vals=listing_values(parsed)
        vals["verified"]=0
        if parsed.available_beds != old["available_beds"]:
            vals["availability_confirmed_at"]=now()
        row=conn.one("UPDATE listings SET "+",".join(f"{k}=?" for k in vals)+
                     " WHERE id=? AND owner_id=? AND status<>'suspended' RETURNING id",
                     [*vals.values(),listing_id,user["id"]])
        if not row: raise HTTPException(403,"This listing is suspended pending moderation")
        return listing_out(listing_get(conn,listing_id))

@api.post("/listings/{listing_id}/confirm-availability")
def confirm_availability(listing_id:PathId,user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        old=listing_get(conn,listing_id)
        if old["owner_id"]!=user["id"]: raise HTTPException(403,"You do not own this property")
        row=conn.one("UPDATE listings SET availability_confirmed_at=? WHERE id=? AND owner_id=? AND status='active' RETURNING id",
                     (now(),listing_id,user["id"]))
        if not row: raise HTTPException(403,"Only active listings can be confirmed")
        return listing_out(listing_get(conn,listing_id))

@api.delete("/listings/{listing_id}")
def delete_listing(listing_id:PathId,user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        row=listing_get(conn,listing_id)
        if row["owner_id"]!=user["id"]: raise HTTPException(403,"You do not own this property")
        if row["status"]=="suspended": raise HTTPException(403,"This listing is suspended pending moderation")
        updated=conn.one("UPDATE listings SET status='inactive',updated_at=? WHERE id=? AND owner_id=? AND status<>'suspended' RETURNING id",
                         (now(),listing_id,user["id"]))
        if not updated: raise HTTPException(403,"This listing is suspended pending moderation")
    return {"status":"inactive"}

def normalize_and_store_image(filename,raw):
    # Decode, resize and re-encode off the ASGI event loop. Re-encoding drops
    # EXIF and other metadata; neither the source filename nor bytes are served.
    with Image.open(io.BytesIO(raw)) as img:
        if img.format not in ("JPEG","PNG","WEBP") or img.width*img.height>24_000_000:
            raise HTTPException(400,"Choose a JPEG, PNG or WEBP image below 24 megapixels")
        img.thumbnail((1600,1600))
        output=io.BytesIO()
        img.convert("RGB").save(output,format="JPEG",quality=86,optimize=True)
        store_image(filename,output.getvalue())

@api.post("/uploads",status_code=201)
async def upload(file:UploadFile=File(...),user=Depends(current_user)):
    require_role(user,"owner")
    await asyncio.to_thread(check_write_rate,user["id"],"upload")
    raw=await file.read(8*1024*1024+1)
    if len(raw)>8*1024*1024: raise HTTPException(413,"Image must be at most 8 MB")
    filename=uuid.uuid4().hex+".jpg"
    try:
        await asyncio.to_thread(normalize_and_store_image,filename,raw)
    except ValueError as exc:
        raise HTTPException(413,str(exc))
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError):
        raise HTTPException(400,"Invalid image file")
    return {"url":"/uploads/"+filename}

@app.get("/uploads/{filename}")
def uploaded_photo(filename:str):
    # All uploaded files use server-generated UUID names; avoid even querying
    # the database for malformed or oversized names.
    if len(filename)!=36 or not filename.endswith(".jpg") or any(c not in "0123456789abcdef" for c in filename[:-4]):
        raise HTTPException(404,"Image not found")
    data=get_image(filename)
    if data is None: raise HTTPException(404,"Image not found")
    return Response(content=data,media_type="image/jpeg",headers={"Cache-Control":"public, max-age=3600","X-Content-Type-Options":"nosniff"})

@api.get("/favorites")
def favorites(user=Depends(current_user)):
    with db() as conn:
        return [listing_out(x) for x in conn.all(LISTING_QUERY+" JOIN favorites f ON f.listing_id=l.id WHERE f.user_id=? AND l.status='active'",(user["id"],))]

@api.post("/favorites/{listing_id}")
def favorite(listing_id:PathId,user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn:
        row=listing_get(conn,listing_id)
        if row["status"]!="active": raise HTTPException(404,"Listing not found")
        conn.execute("INSERT INTO favorites(user_id,listing_id) VALUES(?,?) ON CONFLICT DO NOTHING",(user["id"],listing_id))
    return {"saved":True}

@api.delete("/favorites/{listing_id}")
def unfavorite(listing_id:PathId,user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn: conn.execute("DELETE FROM favorites WHERE user_id=? AND listing_id=?",(user["id"],listing_id))
    return {"saved":False}

ROOMMATE_FIELDS=("city","budget_max","schedule","cleanliness","quiet")

def roommate_out(row):
    if not row:
        return RoommateProfileInput().model_dump()
    return {"enabled":bool(row["enabled"]),**{key:row[key] for key in ROOMMATE_FIELDS}}

@api.get("/roommate/profile")
def roommate_profile(user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn:
        return roommate_out(conn.one("SELECT * FROM roommate_profiles WHERE user_id=?",(user["id"],)))

@api.post("/roommate/profile")
def save_roommate_profile(data:RoommateProfileInput,user=Depends(current_user)):
    require_role(user,"seeker")
    with db(write=True) as conn:
        # Opting out removes the old discovery identifier. Opting in again
        # gets a fresh opaque ID, unrelated to the account or chat identities.
        row=conn.one("""INSERT INTO roommate_profiles(user_id,profile_id,enabled,city,city_key,budget_max,schedule,cleanliness,quiet,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
            profile_id=CASE WHEN roommate_profiles.enabled=0 OR excluded.enabled=0 THEN excluded.profile_id ELSE roommate_profiles.profile_id END,
            enabled=excluded.enabled,city=excluded.city,city_key=excluded.city_key,budget_max=excluded.budget_max,
            schedule=excluded.schedule,cleanliness=excluded.cleanliness,quiet=excluded.quiet,updated_at=excluded.updated_at
        RETURNING *""",
            (user["id"],uuid.uuid4().hex,int(data.enabled),data.city,data.city.casefold(),data.budget_max,
             data.schedule,data.cleanliness,data.quiet,now()))
        return roommate_out(row)

def roommate_match_score(own,other):
    """Illustrative agreement score based on disclosed choices, not personal traits."""
    points=25 # exact case-normalized city match is required
    possible=25
    reasons=["Same preferred city"]
    for field,label in (("schedule","sleep schedule"),("cleanliness","cleanliness preferences"),("quiet","quiet/social preferences")):
        possible+=20
        if own[field]!="flexible" and own[field]==other[field]:
            points+=20
            reasons.append(f"Same {label}")
        elif "flexible" in (own[field],other[field]):
            points+=10
            reasons.append(f"Flexible {label}")
    if own["budget_max"] is not None and other["budget_max"] is not None:
        possible+=15
        difference=abs(own["budget_max"]-other["budget_max"])/max(own["budget_max"],other["budget_max"])
        points+=15*(1-difference)
        if difference<=0.25:
            reasons.append("Similar maximum rent budgets")
    return round(points*100/possible),reasons

@api.get("/roommate/matches")
def roommate_matches(user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn:
        own=conn.one("SELECT * FROM roommate_profiles WHERE user_id=? AND enabled=1",(user["id"],))
        if not own:
            return []
        # No user IDs, names, email, free-text bio, address, photos or
        # connection endpoints are exposed. Only opted-in city/preferences.
        rows=conn.all("""SELECT p.profile_id,p.city,p.budget_max,p.schedule,p.cleanliness,p.quiet
            FROM roommate_profiles p JOIN users u ON p.user_id=u.id AND u.role='seeker'
            WHERE p.enabled=1 AND p.city_key=? AND p.user_id<>?
            AND NOT EXISTS(SELECT 1 FROM user_blocks b WHERE (b.blocker_id=? AND b.blocked_id=p.user_id)
                OR (b.blocked_id=? AND b.blocker_id=p.user_id)) ORDER BY p.profile_id LIMIT 500""",
            (own["city_key"],user["id"],user["id"],user["id"]))
        for row in rows:
            row["match_score"],row["match_reasons"]=roommate_match_score(own,row)
        rows.sort(key=lambda row:(-row["match_score"],row["profile_id"]))
        return rows[:100]

def notify(conn,user_id,kind,message,conversation_id=None,visit_id=None):
    # Save in the same transaction as the action. Never copy conversation
    # bodies, participant names or visit notes into notification rows.
    conn.execute("""INSERT INTO notifications(user_id,kind,message,conversation_id,visit_id,created_at)
        VALUES(?,?,?,?,?,?)""",(user_id,kind,message,conversation_id,visit_id,now()))

@api.get("/notifications")
def notifications(user=Depends(current_user)):
    with db() as conn:
        return conn.all("""SELECT id,kind,message,conversation_id,visit_id,created_at,read_at FROM notifications
            WHERE user_id=? ORDER BY id DESC LIMIT 100""",(user["id"],))

@api.get("/notifications/unread-count")
def unread_count(user=Depends(current_user)):
    with db() as conn:
        return conn.one("SELECT COUNT(*) AS count FROM notifications WHERE user_id=? AND read_at IS NULL",(user["id"],))

@api.post("/notifications/read-all")
def notification_read_all(user=Depends(current_user)):
    with db() as conn:
        conn.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL",(now(),user["id"]))
    return {"status":"ok"}

@api.post("/notifications/{notification_id}/read")
def notification_read(notification_id:PathId,user=Depends(current_user)):
    with db() as conn:
        row=conn.one("UPDATE notifications SET read_at=COALESCE(read_at,?) WHERE id=? AND user_id=? RETURNING id",
                     (now(),notification_id,user["id"]))
        if not row: raise HTTPException(404,"Notification not found")
    return {"status":"ok"}

def lock_interaction(conn, first, second):
    # PostgreSQL locks both user rows in a consistent order. SQLite's
    # BEGIN IMMEDIATE serializes writes before any reads instead.
    if POSTGRES:
        conn.execute("SELECT id FROM users WHERE id IN (?,?) ORDER BY id FOR UPDATE", (first,second)).fetchall()

def block_flags(conn, user_id, other_id):
    own=bool(conn.one("SELECT 1 AS found FROM user_blocks WHERE blocker_id=? AND blocked_id=?", (user_id, other_id)))
    blocked=own or bool(conn.one("SELECT 1 AS found FROM user_blocks WHERE blocker_id=? AND blocked_id=?", (other_id,user_id)))
    return own,blocked

def require_interaction(conn,first,second):
    lock_interaction(conn,first,second)
    if block_flags(conn,first,second)[1]:
        raise HTTPException(403,"Interaction unavailable")

@api.get("/blocks")
def list_blocks(user=Depends(current_user)):
    with db() as conn:
        return conn.all("""SELECT b.blocked_id AS user_id,u.name FROM user_blocks b JOIN users u ON b.blocked_id=u.id
                            WHERE b.blocker_id=? ORDER BY b.created_at DESC,b.blocked_id""",(user["id"],))

def eligible_block_target(conn,user,other_id):
    if user["id"]==other_id:
        raise HTTPException(400,"Cannot block your own account")
    if user["role"] not in ("owner","seeker"):
        raise HTTPException(403,"Not available for this account")
    owner_id,seeker_id=(user["id"],other_id) if user["role"]=="owner" else (other_id,user["id"])
    contact=(conn.one("SELECT 1 AS found FROM conversations WHERE owner_id=? AND seeker_id=? LIMIT 1",(owner_id,seeker_id)) or
             conn.one("SELECT 1 AS found FROM visits WHERE owner_id=? AND seeker_id=? LIMIT 1",(owner_id,seeker_id)))
    public_listing=user["role"]=="seeker" and conn.one("SELECT 1 AS found FROM listings WHERE owner_id=? AND status='active' LIMIT 1",(other_id,))
    existing=conn.one("SELECT 1 AS found FROM user_blocks WHERE blocker_id=? AND blocked_id=?",(user["id"],other_id))
    if not (contact or public_listing or existing):
        raise HTTPException(404,"Account unavailable")
    return owner_id,seeker_id

@api.post("/blocks/{user_id}")
def block_user(user_id:PathId,user=Depends(current_user)):
    with db(write=True) as conn:
        owner_id,seeker_id=eligible_block_target(conn,user,user_id)
        lock_interaction(conn,user["id"],user_id)
        conn.execute("INSERT INTO user_blocks(blocker_id,blocked_id,created_at) VALUES(?,?,?) ON CONFLICT DO NOTHING",
                     (user["id"],user_id,now()))
        cancelled=conn.all("UPDATE visits SET status='cancelled' WHERE owner_id=? AND seeker_id=? AND status IN ('pending','accepted') RETURNING id",
                     (owner_id,seeker_id))
        for visit in cancelled:
            notify(conn,user_id,"visit_updated","A visit was cancelled.",visit_id=visit["id"])
        return {"blocked":True}

@api.delete("/blocks/{user_id}")
def unblock_user(user_id:PathId,user=Depends(current_user)):
    with db(write=True) as conn:
        lock_interaction(conn,user["id"],user_id)
        conn.execute("DELETE FROM user_blocks WHERE blocker_id=? AND blocked_id=?",(user["id"],user_id))
        return {"blocked":False}

CONVERSATION_QUERY="""SELECT c.*,l.title AS listing_title,s.name AS seeker_name,o.name AS owner_name,
    (SELECT body FROM messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) AS last_message
    FROM conversations c JOIN listings l ON l.id=c.listing_id JOIN users s ON s.id=c.seeker_id JOIN users o ON o.id=c.owner_id"""
def conversation_out(conn,row,user):
    other_id=row["owner_id"] if user["id"]==row["seeker_id"] else row["seeker_id"]
    row["other_user_id"]=other_id
    row["blocked_by_me"],row["interaction_blocked"]=block_flags(conn,user["id"],other_id)
    row["other_name"]=row["owner_name"] if user["id"]==row["seeker_id"] else row["seeker_name"]
    row["last_message"]=row["last_message"] or ""
    return row

def authorized_conversation(conn,cid,user):
    row=conn.one(CONVERSATION_QUERY+" WHERE c.id=?",(cid,))
    if not row or user["id"] not in (row["owner_id"],row["seeker_id"]): raise HTTPException(404,"Conversation not found")
    return row

@api.get("/conversations")
def conversations(user=Depends(current_user)):
    with db() as conn:
        return [conversation_out(conn,x,user) for x in conn.all(CONVERSATION_QUERY+" WHERE c.owner_id=? OR c.seeker_id=? ORDER BY c.updated_at DESC",(user["id"],user["id"]))]

@api.post("/conversations",status_code=201)
def begin_conversation(data:ConversationInput,user=Depends(current_user)):
    require_role(user,"seeker")
    with db(write=True) as conn:
        listing=listing_get(conn,data.listing_id)
        if listing["status"]!="active": raise HTTPException(404,"Listing unavailable")
        require_interaction(conn,user["id"],listing["owner_id"])
        conn.execute("""INSERT INTO conversations(listing_id,seeker_id,owner_id,updated_at) VALUES(?,?,?,?)
                     ON CONFLICT(listing_id,seeker_id) DO NOTHING""",(data.listing_id,user["id"],listing["owner_id"],now()))
        row=conn.one(CONVERSATION_QUERY+" WHERE c.listing_id=? AND c.seeker_id=?",(data.listing_id,user["id"]))
        return conversation_out(conn,row,user)

MESSAGE_QUERY="SELECT m.*,u.name AS sender_name FROM messages m JOIN users u ON m.sender_id=u.id"
@api.get("/conversations/{cid}/messages")
def messages(cid:PathId,user=Depends(current_user),after_id:int=Query(default=0,ge=0,le=MAX_DB_ID)):
    with db() as conn:
        authorized_conversation(conn,cid,user)
        return conn.all(MESSAGE_QUERY+" WHERE m.conversation_id=? AND m.id>? ORDER BY m.id ASC LIMIT 1000",(cid,after_id))

@api.post("/conversations/{cid}/messages",status_code=201)
def send_message(cid:PathId,data:MessageInput,user=Depends(current_user)):
    check_write_rate(user["id"],"message")
    with db(write=True) as conn:
        row=authorized_conversation(conn,cid,user)
        require_interaction(conn,row["seeker_id"],row["owner_id"])
        stamp=now()
        mid=conn.one("INSERT INTO messages(conversation_id,sender_id,body,created_at) VALUES(?,?,?,?) RETURNING id",
                     (cid,user["id"],data.body,stamp))["id"]
        conn.execute("UPDATE conversations SET updated_at=? WHERE id=?",(stamp,cid))
        recipient=row["owner_id"] if user["id"]==row["seeker_id"] else row["seeker_id"]
        notify(conn,recipient,"message","You have a new message.",conversation_id=cid)
        return conn.one(MESSAGE_QUERY+" WHERE m.id=?",(mid,))

@api.websocket("/conversations/{cid}/live")
async def chat_live(socket:WebSocket,cid:PathId):
    """Client sends {token, after_id}; authorized updates stream until disconnection."""
    await socket.accept()
    try:
        auth=await asyncio.wait_for(socket.receive_json(),timeout=10)
        if not isinstance(auth,dict): raise ValueError("Invalid authentication payload")
        user=await asyncio.to_thread(user_from_token,auth.get("token",""))
        after=max(0,int(auth.get("after_id",0)))
        if after > MAX_DB_ID: raise ValueError("Invalid message cursor")
        await asyncio.to_thread(messages,cid,user,after)
        while True:
            user=await asyncio.to_thread(user_from_token,auth.get("token",""))
            new=await asyncio.to_thread(messages,cid,user,after)
            if new:
                after=new[-1]["id"]
                await socket.send_json({"type":"messages","messages":new})
            else:
                await socket.send_json({"type":"ping"})
            await asyncio.sleep(2)
    except (HTTPException,ValueError,TypeError,OverflowError,asyncio.TimeoutError,json.JSONDecodeError):
        await socket.close(code=1008)
    except (WebSocketDisconnect,RuntimeError):
        return

VISIT_QUERY="""SELECT v.*,l.title AS listing_title,s.name AS seeker_name,o.name AS owner_name FROM visits v
                JOIN listings l ON l.id=v.listing_id JOIN users s ON s.id=v.seeker_id JOIN users o ON o.id=v.owner_id"""
@api.get("/visits")
def visits(user=Depends(current_user)):
    with db() as conn:
        return conn.all(VISIT_QUERY+" WHERE v.seeker_id=? OR v.owner_id=? ORDER BY v.scheduled_at ASC",(user["id"],user["id"]))

@api.post("/visits",status_code=201)
def request_visit(data:VisitInput,user=Depends(current_user)):
    require_role(user,"seeker")
    check_write_rate(user["id"],"visit")
    with db(write=True) as conn:
        listing=listing_get(conn,data.listing_id)
        if listing["status"]!="active" or not listing["available_beds"]: raise HTTPException(400,"Listing unavailable")
        require_interaction(conn,user["id"],listing["owner_id"])
        vid=conn.one("""INSERT INTO visits(listing_id,seeker_id,owner_id,scheduled_at,note,status,created_at)
                        VALUES(?,?,?,?,?,?,?) RETURNING id""",
                     (data.listing_id,user["id"],listing["owner_id"],data.scheduled_at.isoformat(),data.note,"pending",now()))["id"]
        notify(conn,listing["owner_id"],"visit_requested","You have a new visit request.",visit_id=vid)
        return conn.one(VISIT_QUERY+" WHERE v.id=?",(vid,))

@api.patch("/visits/{vid}")
def visit_status(vid:PathId,data:VisitStatus,user=Depends(current_user)):
    with db(write=True) as conn:
        row=conn.one(VISIT_QUERY+" WHERE v.id=?",(vid,))
        if not row or user["id"] not in (row["seeker_id"],row["owner_id"]): raise HTTPException(404,"Visit not found")
        if data.status=="accepted":
            require_interaction(conn,row["seeker_id"],row["owner_id"])
        allowed={"pending":{"accepted","declined"},"accepted":{"completed"}} if user["id"]==row["owner_id"] else {}
        options=allowed.get(row["status"],set())
        if row["status"] in ("pending","accepted"): options=options|{"cancelled"}
        if data.status not in options: raise HTTPException(400,"Invalid status change")
        changed=conn.one("UPDATE visits SET status=? WHERE id=? AND status=? RETURNING id",(data.status,vid,row["status"]))
        if not changed: raise HTTPException(409,"Visit status changed. Please refresh.")
        recipient=row["owner_id"] if user["id"]==row["seeker_id"] else row["seeker_id"]
        notify(conn,recipient,"visit_updated",f"A visit was {data.status}.",visit_id=vid)
        return conn.one(VISIT_QUERY+" WHERE v.id=?",(vid,))

@api.post("/listings/{listing_id}/reports",status_code=201)
def report_listing(listing_id:PathId,data:ReportInput,user=Depends(current_user)):
    check_write_rate(user["id"],"report")
    with db() as conn:
        listing_get(conn,listing_id)
        row=conn.one("""INSERT INTO reports(listing_id,reporter_id,reason,status,created_at)
                        VALUES(?,?,?,?,?) RETURNING id""",(listing_id,user["id"],data.reason,"open",now()))
    return {"id":row["id"],"status":"open"}

REPORT_QUERY="""SELECT r.*,l.title AS listing_title,l.status AS listing_status,u.name AS reporter_name
                FROM reports r JOIN listings l ON l.id=r.listing_id JOIN users u ON u.id=r.reporter_id"""

@api.get("/admin/stats")
def admin_stats(user=Depends(current_user)):
    require_role(user,"admin")
    with db() as conn:
        result=conn.one("""SELECT COUNT(*) AS total_listings,
            COALESCE(SUM(CASE WHEN status='active' THEN 1 ELSE 0 END),0) AS active_listings,
            COALESCE(SUM(CASE WHEN status='inactive' THEN 1 ELSE 0 END),0) AS inactive_listings,
            COALESCE(SUM(CASE WHEN status='suspended' THEN 1 ELSE 0 END),0) AS suspended_listings,
            COALESCE(SUM(CASE WHEN verified=1 THEN 1 ELSE 0 END),0) AS verified_listings
            FROM listings""")
        result.update(conn.one("""SELECT COUNT(*) AS total_reports,
            COALESCE(SUM(CASE WHEN status='open' THEN 1 ELSE 0 END),0) AS open_reports FROM reports"""))
        result.update(conn.one("""SELECT
            COALESCE(SUM(CASE WHEN role='owner' THEN 1 ELSE 0 END),0) AS owners,
            COALESCE(SUM(CASE WHEN role='seeker' THEN 1 ELSE 0 END),0) AS seekers FROM users"""))
        return result

@api.get("/admin/listings")
def admin_listings(search:str=Query(default="",max_length=250,pattern=r"^[^\x00]*$"),status:Literal["all","active","inactive","suspended"]="all",
                   limit:int=Query(default=100,ge=1,le=500),offset:int=Query(default=0,ge=0,le=MAX_DB_ID),user=Depends(current_user)):
    require_role(user,"admin")
    where=["1=1"]; params=[]
    if status!="all": where.append("l.status=?"); params.append(status)
    if search.strip():
        like="%"+search.strip().lower()+"%"
        where.append("(LOWER(l.title) LIKE ? OR LOWER(l.locality) LIKE ? OR LOWER(l.city) LIKE ? OR LOWER(u.name) LIKE ?)")
        params.extend([like]*4)
    with db() as conn:
        return [listing_out(x) for x in conn.all(LISTING_QUERY+" WHERE "+" AND ".join(where)+
                " ORDER BY l.updated_at DESC,l.id DESC LIMIT ? OFFSET ?",[*params,limit,offset])]

@api.get("/admin/reports")
def reports(status:Literal["all","open","resolved","dismissed"]="all",
            limit:int=Query(default=100,ge=1,le=500),offset:int=Query(default=0,ge=0,le=MAX_DB_ID),user=Depends(current_user)):
    require_role(user,"admin")
    where=" WHERE r.status=?" if status!="all" else ""
    params=[status] if status!="all" else []
    with db() as conn:
        return conn.all(REPORT_QUERY+where+" ORDER BY r.id DESC LIMIT ? OFFSET ?",[*params,limit,offset])

@api.patch("/admin/reports/{report_id}")
def moderate_report(report_id:PathId,data:ReportModeration,user=Depends(current_user)):
    require_role(user,"admin")
    with db() as conn:
        row=conn.one("UPDATE reports SET status=? WHERE id=? RETURNING id",(data.status,report_id))
        if not row: raise HTTPException(404,"Report not found")
        return conn.one(REPORT_QUERY+" WHERE r.id=?",(report_id,))

@api.patch("/admin/listings/{listing_id}")
def moderate_listing(listing_id:PathId,data:ListingModeration,user=Depends(current_user)):
    require_role(user,"admin")
    with db() as conn:
        row=listing_get(conn,listing_id)
        if data.verified and row["is_demo"]:
            raise HTTPException(422,"Fictional demonstration listings cannot be verified")
        if data.verified and (data.status or row["status"])=="suspended":
            raise HTTPException(422,"Suspended listings cannot be verified")
        changes={}
        if data.verified is not None: changes["verified"]=int(data.verified)
        if data.status is not None:
            changes["status"]=data.status
            if data.status=="suspended": changes["verified"]=0
        changes["updated_at"]=now()
        conn.execute("UPDATE listings SET "+",".join(f"{k}=?" for k in changes)+" WHERE id=?",
                     [*changes.values(),listing_id])
        return listing_out(listing_get(conn,listing_id))

app.include_router(api)
