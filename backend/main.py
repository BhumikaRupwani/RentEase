"""RentEase API. All owner actions and conversations enforce server-side authorization."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import asyncio
import io
import json
import os
import uuid
from math import asin, cos, radians, sin, sqrt

from fastapi import FastAPI, APIRouter, Depends, HTTPException, Query, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError

from .database import db, init_db, POSTGRES
from .schemas import Register, Login, ListingInput, ConversationInput, MessageInput, VisitInput, VisitStatus, ReportInput
from .security import hash_password, check_password, current_user, require_role, token_for, user_from_token
from .seed import seed_demo

DEMO_SEED=os.getenv("DEMO_SEED","0" if os.getenv("ENVIRONMENT")=="production" else "1").lower() in ("1","true","yes")
if os.getenv("ENVIRONMENT")=="production" and DEMO_SEED:
    raise RuntimeError("DEMO_SEED must remain disabled in production")

def now():
    return datetime.now(timezone.utc).isoformat()

@asynccontextmanager
async def lifespan(app):
    init_db()
    if DEMO_SEED:
        seed_demo()
    yield

app=FastAPI(title="RentEase API",version="0.1.0",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=os.getenv("CORS_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(","),
                   allow_credentials=False,allow_methods=["GET","POST","PATCH","DELETE"],allow_headers=["Authorization","Content-Type"])
UPLOAD_DIR=Path(os.getenv("UPLOAD_DIR",str(Path(__file__).parent/"uploads")))
UPLOAD_DIR.mkdir(parents=True,exist_ok=True)
app.mount("/uploads",StaticFiles(directory=UPLOAD_DIR),name="uploads")
api=APIRouter(prefix="/api/v1")

@api.get("/health")
def health():
    with db() as conn: conn.one("SELECT 1 AS ok")
    return {"status":"ok","database":"postgresql" if POSTGRES else "sqlite","demo_seed":DEMO_SEED}

@api.post("/auth/register",status_code=201)
def register(data:Register):
    password_hash=hash_password(data.password)
    with db() as conn:
        user=conn.one("""INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)
                      ON CONFLICT(email) DO NOTHING RETURNING id,name,email,role""",
                      (data.name,data.email,password_hash,data.role,now()))
        if not user: raise HTTPException(409,"This email is already registered")
    return {"access_token":token_for(user),"user":user,"token_type":"bearer"}

@api.post("/auth/login")
def login(data:Login):
    with db() as conn:
        user=conn.one("SELECT * FROM users WHERE email=?",(data.email.strip().lower(),))
    if not user or not check_password(data.password,user["password_hash"]):
        raise HTTPException(401,"Incorrect email or password")
    public={k:user[k] for k in ("id","name","email","role")}
    return {"access_token":token_for(public),"user":public,"token_type":"bearer"}

@api.get("/auth/me")
def me(user=Depends(current_user)):
    return user

LISTING_QUERY="SELECT l.*,u.name AS owner_name FROM listings l JOIN users u ON l.owner_id=u.id"
def listing_out(row):
    row=dict(row)
    for field in ("amenities","photos"): row[field]=json.loads(row[field])
    row["verified"]=bool(row["verified"])
    row["is_demo"]=bool(row["is_demo"])
    return row

def listing_get(conn, listing_id):
    row=conn.one(LISTING_QUERY+" WHERE l.id=?", (listing_id,))
    if not row: raise HTTPException(404,"Listing not found")
    return row

def distance_km(lat1,lon1,lat2,lon2):
    dlat,dlon=radians(lat2-lat1),radians(lon2-lon1)
    a=sin(dlat/2)**2+cos(radians(lat1))*cos(radians(lat2))*sin(dlon/2)**2
    return 6371*2*asin(sqrt(max(0,min(1,a))))

@api.get("/listings")
def listings(search:str="", city:str="", min_rent:int|None=Query(default=None,ge=0), max_rent:int|None=Query(default=None,ge=0),
             room_type:str="",gender:str="",amenities:str="",available_only:bool=True,
             latitude:float|None=Query(default=None,ge=-90,le=90),longitude:float|None=Query(default=None,ge=-180,le=180),
             radius_km:float|None=Query(default=None,gt=0,le=100),sort:str="recent"):
    where=["l.status='active'"]
    params=[]
    if available_only: where.append("l.available_beds>0")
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
        for x in result:
            x["distance_km"]=round(distance_km(latitude,longitude,x["latitude"],x["longitude"]),2) if x["latitude"] is not None else None
        if radius_km is not None: result=[x for x in result if x["distance_km"] is not None and x["distance_km"]<=radius_km]
        if sort=="distance": result.sort(key=lambda x:x["distance_km"] if x["distance_km"] is not None else float("inf"))
    return result

@api.get("/listings/{listing_id}")
def listing_detail(listing_id:int):
    with db() as conn:
        row=listing_get(conn,listing_id)
        if row["status"]!="active": raise HTTPException(404,"Listing not found")
        return listing_out(row)

@api.get("/owner/listings")
def owner_listings(user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        return [listing_out(x) for x in conn.all(LISTING_QUERY+" WHERE l.owner_id=? ORDER BY l.updated_at DESC",(user["id"],))]

def listing_values(data):
    vals=data.model_dump()
    vals["amenities"]=json.dumps(vals["amenities"])
    vals["photos"]=json.dumps(vals["photos"])
    vals["updated_at"]=now()
    return vals

@api.post("/listings",status_code=201)
def create_listing(data:ListingInput,user=Depends(current_user)):
    require_role(user,"owner")
    vals={"owner_id":user["id"],**listing_values(data)}
    keys=list(vals)
    with db() as conn:
        row=conn.one(f"INSERT INTO listings({','.join(keys)}) VALUES({','.join(['?']*len(keys))}) RETURNING id",list(vals.values()))
        return listing_out(listing_get(conn,row["id"]))

@api.patch("/listings/{listing_id}")
def update_listing(listing_id:int,data:dict,user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        old=listing_get(conn,listing_id)
        if old["owner_id"]!=user["id"]: raise HTTPException(403,"You do not own this property")
        merged={k:listing_out(old).get(k) for k in ListingInput.model_fields}
        merged.update({k:v for k,v in data.items() if k in ListingInput.model_fields})
        try: parsed=ListingInput.model_validate(merged)
        except Exception as exc: raise HTTPException(422,"Invalid listing details") from exc
        vals=listing_values(parsed)
        vals["verified"]=0
        conn.execute("UPDATE listings SET "+",".join(f"{k}=?" for k in vals)+" WHERE id=?",[*vals.values(),listing_id])
        return listing_out(listing_get(conn,listing_id))

@api.delete("/listings/{listing_id}")
def delete_listing(listing_id:int,user=Depends(current_user)):
    require_role(user,"owner")
    with db() as conn:
        row=listing_get(conn,listing_id)
        if row["owner_id"]!=user["id"]: raise HTTPException(403,"You do not own this property")
        conn.execute("UPDATE listings SET status='inactive',updated_at=? WHERE id=?",(now(),listing_id))
    return {"status":"inactive"}

@api.post("/uploads",status_code=201)
async def upload(file:UploadFile=File(...),user=Depends(current_user)):
    require_role(user,"owner")
    raw=await file.read(8*1024*1024+1)
    if len(raw)>8*1024*1024: raise HTTPException(413,"Image must be at most 8 MB")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.format not in ("JPEG","PNG","WEBP") or img.width*img.height>24_000_000:
                raise HTTPException(400,"Choose a JPEG, PNG or WEBP image below 24 megapixels")
            img.thumbnail((1600,1600))
            filename=uuid.uuid4().hex+".jpg"
            img.convert("RGB").save(UPLOAD_DIR/filename,format="JPEG",quality=86,optimize=True)
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError):
        raise HTTPException(400,"Invalid image file")
    return {"url":"/uploads/"+filename}

@api.get("/favorites")
def favorites(user=Depends(current_user)):
    with db() as conn:
        return [listing_out(x) for x in conn.all(LISTING_QUERY+" JOIN favorites f ON f.listing_id=l.id WHERE f.user_id=? AND l.status='active'",(user["id"],))]

@api.post("/favorites/{listing_id}")
def favorite(listing_id:int,user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn:
        row=listing_get(conn,listing_id)
        if row["status"]!="active": raise HTTPException(404,"Listing not found")
        conn.execute("INSERT INTO favorites(user_id,listing_id) VALUES(?,?) ON CONFLICT DO NOTHING",(user["id"],listing_id))
    return {"saved":True}

@api.delete("/favorites/{listing_id}")
def unfavorite(listing_id:int,user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn: conn.execute("DELETE FROM favorites WHERE user_id=? AND listing_id=?",(user["id"],listing_id))
    return {"saved":False}

CONVERSATION_QUERY="""SELECT c.*,l.title AS listing_title,s.name AS seeker_name,o.name AS owner_name,
    (SELECT body FROM messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) AS last_message
    FROM conversations c JOIN listings l ON l.id=c.listing_id JOIN users s ON s.id=c.seeker_id JOIN users o ON o.id=c.owner_id"""
def conversation_out(row,user):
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
        return [conversation_out(x,user) for x in conn.all(CONVERSATION_QUERY+" WHERE c.owner_id=? OR c.seeker_id=? ORDER BY c.updated_at DESC",(user["id"],user["id"]))]

@api.post("/conversations",status_code=201)
def begin_conversation(data:ConversationInput,user=Depends(current_user)):
    require_role(user,"seeker")
    with db() as conn:
        listing=listing_get(conn,data.listing_id)
        if listing["status"]!="active": raise HTTPException(404,"Listing unavailable")
        conn.execute("""INSERT INTO conversations(listing_id,seeker_id,owner_id,updated_at) VALUES(?,?,?,?)
                     ON CONFLICT(listing_id,seeker_id) DO NOTHING""",(data.listing_id,user["id"],listing["owner_id"],now()))
        row=conn.one(CONVERSATION_QUERY+" WHERE c.listing_id=? AND c.seeker_id=?",(data.listing_id,user["id"]))
        return conversation_out(row,user)

MESSAGE_QUERY="SELECT m.*,u.name AS sender_name FROM messages m JOIN users u ON m.sender_id=u.id"
@api.get("/conversations/{cid}/messages")
def messages(cid:int,user=Depends(current_user),after_id:int=Query(default=0,ge=0)):
    with db() as conn:
        authorized_conversation(conn,cid,user)
        return conn.all(MESSAGE_QUERY+" WHERE m.conversation_id=? AND m.id>? ORDER BY m.id ASC LIMIT 1000",(cid,after_id))

@api.post("/conversations/{cid}/messages",status_code=201)
def send_message(cid:int,data:MessageInput,user=Depends(current_user)):
    with db() as conn:
        authorized_conversation(conn,cid,user)
        stamp=now()
        mid=conn.one("INSERT INTO messages(conversation_id,sender_id,body,created_at) VALUES(?,?,?,?) RETURNING id",
                     (cid,user["id"],data.body,stamp))["id"]
        conn.execute("UPDATE conversations SET updated_at=? WHERE id=?",(stamp,cid))
        return conn.one(MESSAGE_QUERY+" WHERE m.id=?",(mid,))

@api.websocket("/conversations/{cid}/live")
async def chat_live(socket:WebSocket,cid:int):
    """Client sends {token, after_id}; authorized updates stream until disconnection."""
    await socket.accept()
    try:
        auth=await asyncio.wait_for(socket.receive_json(),timeout=10)
        if not isinstance(auth,dict): raise ValueError("Invalid authentication payload")
        user=user_from_token(auth.get("token",""))
        after=max(0,int(auth.get("after_id",0)))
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
    except (HTTPException,ValueError,TypeError,asyncio.TimeoutError,json.JSONDecodeError):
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
    with db() as conn:
        listing=listing_get(conn,data.listing_id)
        if listing["status"]!="active" or not listing["available_beds"]: raise HTTPException(400,"Listing unavailable")
        vid=conn.one("""INSERT INTO visits(listing_id,seeker_id,owner_id,scheduled_at,note,status,created_at)
                        VALUES(?,?,?,?,?,?,?) RETURNING id""",
                     (data.listing_id,user["id"],listing["owner_id"],data.scheduled_at.isoformat(),data.note,"pending",now()))["id"]
        return conn.one(VISIT_QUERY+" WHERE v.id=?",(vid,))

@api.patch("/visits/{vid}")
def visit_status(vid:int,data:VisitStatus,user=Depends(current_user)):
    with db() as conn:
        row=conn.one(VISIT_QUERY+" WHERE v.id=?",(vid,))
        if not row or user["id"] not in (row["seeker_id"],row["owner_id"]): raise HTTPException(404,"Visit not found")
        allowed={"pending":{"accepted","declined"},"accepted":{"completed"}} if user["id"]==row["owner_id"] else {}
        options=allowed.get(row["status"],set())
        if row["status"] in ("pending","accepted"): options=options|{"cancelled"}
        if data.status not in options: raise HTTPException(400,"Invalid status change")
        conn.execute("UPDATE visits SET status=? WHERE id=? AND status=?",(data.status,vid,row["status"]))
        return conn.one(VISIT_QUERY+" WHERE v.id=?",(vid,))

@api.post("/listings/{listing_id}/reports",status_code=201)
def report_listing(listing_id:int,data:ReportInput,user=Depends(current_user)):
    with db() as conn:
        listing_get(conn,listing_id)
        row=conn.one("""INSERT INTO reports(listing_id,reporter_id,reason,status,created_at)
                        VALUES(?,?,?,?,?) RETURNING id""",(listing_id,user["id"],data.reason,"open",now()))
    return {"id":row["id"],"status":"open"}

@api.get("/admin/reports")
def reports(user=Depends(current_user)):
    require_role(user,"admin")
    with db() as conn: return conn.all("SELECT * FROM reports ORDER BY id DESC")

@api.patch("/admin/listings/{listing_id}")
def moderate_listing(listing_id:int,data:dict,user=Depends(current_user)):
    require_role(user,"admin")
    with db() as conn:
        listing_get(conn,listing_id)
        if "verified" in data and isinstance(data["verified"],bool):
            conn.execute("UPDATE listings SET verified=? WHERE id=?",(int(data["verified"]),listing_id))
        if data.get("status") in ("active","inactive"):
            conn.execute("UPDATE listings SET status=? WHERE id=?",(data["status"],listing_id))
        return listing_out(listing_get(conn,listing_id))

app.include_router(api)
