"""Explicitly fictional listings to demonstrate features during development."""
import json
from datetime import datetime, timezone, timedelta
from .database import db
from .security import hash_password

def now():
    return datetime.now(timezone.utc).isoformat()

def seed_demo():
    with db() as conn:
        existing=conn.one("SELECT id FROM users WHERE email=?", ("owner@example.com",))
        if existing:
            return
        password=hash_password("DemoPass123!")
        owner=conn.one("INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?) RETURNING id",
                       ("Demo Owner","owner@example.com",password,"owner",now()))["id"]
        seeker=conn.one("INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?) RETURNING id",
                       ("Demo Student","student@example.com",password,"seeker",now()))["id"]
        records=[
            ("Sunlit private room","A bright room with a dedicated study desk, wardrobe and shared kitchen. Fictional demonstration listing.","Dharampeth",5500,8000,"Private room","Any",2,["Wi-Fi","Study desk","Attached bathroom","Kitchen"],21.1385,79.0669),
            ("Maple House girls' PG","Comfortable shared accommodation with meals and regular housekeeping. Fictional demonstration listing.","Civil Lines",6500,6500,"PG","Women only",3,["Meals","Wi-Fi","Laundry","Security"],21.1495,79.0716),
            ("Cozy student shared room","A furnished shared room near local transportation and food options. Fictional demonstration listing.","Ramdaspeth",3800,4000,"Shared room","Men only",2,["Wi-Fi","Furnished","Water supply"],21.1329,79.0736),
            ("The Courtyard Studio","A compact studio with a private kitchen and bathroom. Fictional demonstration listing.","Laxmi Nagar",8200,12000,"Studio","Any",1,["Kitchen","Attached bathroom","Furnished","Parking"],21.1205,79.0664),
            ("Campus Corner PG","Affordable accommodation with a shared study area and meals. Fictional demonstration listing.","Bajaj Nagar",4800,5000,"PG","Any",4,["Wi-Fi","Meals","Study desk","Laundry"],21.1284,79.0621),
            ("Quiet furnished room","A peaceful furnished room with natural light, wardrobe and desk. Fictional demonstration listing.","Pratap Nagar",4500,6000,"Private room","Women only",1,["Furnished","Wi-Fi","Study desk"],21.1126,79.0590),
        ]
        first=None
        for i,(title,desc,local,rent,deposit,typ,gender,beds,amen,lat,lon) in enumerate(records,1):
            listing=conn.one("""INSERT INTO listings(owner_id,title,description,city,locality,address,rent,deposit,room_type,gender,
                available_beds,amenities,photos,latitude,longitude,updated_at,verified,status,is_demo)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
                (owner,title,desc,"Nagpur",local,f"{local}, Nagpur (illustrative location)",rent,deposit,typ,gender,beds,
                 json.dumps(amen),json.dumps([f"/images/room-{[1,2,3,6,5,4][i-1]}.jpg"]),lat,lon,now(),0,"active",1))
            if i==1: first=listing["id"]
        conn.execute("INSERT INTO favorites(user_id,listing_id) VALUES(?,?)", (seeker,first))
        cid=conn.one("INSERT INTO conversations(listing_id,seeker_id,owner_id,updated_at) VALUES(?,?,?,?) RETURNING id",
                     (first,seeker,owner,now()))["id"]
        conn.execute("INSERT INTO messages(conversation_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                     (cid,seeker,"Hi! Is the room still available?",now()))
        conn.execute("INSERT INTO messages(conversation_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                     (cid,owner,"Yes, two beds are available. Let me know if you would like to visit.",now()))
        conn.execute("""INSERT INTO visits(listing_id,seeker_id,owner_id,scheduled_at,note,status,created_at)
                        VALUES(?,?,?,?,?,?,?)""",
                     (first,seeker,owner,(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),"Could I see the room?","pending",now()))
