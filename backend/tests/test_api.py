"""Integration tests using isolated SQLite by default; set TEST_DATABASE_URL for PostgreSQL."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid
from datetime import datetime, timezone, timedelta
from urllib.parse import quote

tmp=tempfile.TemporaryDirectory()
test_url=os.getenv("TEST_DATABASE_URL")
if test_url and test_url.startswith(("postgres://","postgresql://")):
    import psycopg
    schema="test_"+uuid.uuid4().hex
    with psycopg.connect(test_url,autocommit=True) as setup:
        setup.execute(f"CREATE SCHEMA {schema}")
    os.environ["DATABASE_URL"]=test_url+("&" if "?" in test_url else "?")+"options="+quote(f"-c search_path={schema}")
else:
    os.environ["DATABASE_URL"]="sqlite:///"+str(Path(tmp.name)/"test.db")
os.environ["UPLOAD_DIR"]=str(Path(tmp.name)/"uploads")
os.environ["DEMO_SEED"]="1"
os.environ["ENVIRONMENT"]="test"
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from PIL import Image
from backend.main import app
from backend.bootstrap import bootstrap_admin
from backend.campuses import load_campuses
from backend.database import db,init_db,POSTGRES

class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Begin with an actual V0.2 database, including a populated listing.
        # Production startup must migrate its old schema without inventing dates or costs.
        pk="BIGSERIAL PRIMARY KEY" if POSTGRES else "INTEGER PRIMARY KEY"
        with db() as conn:
            conn.execute(f"""CREATE TABLE users (
                id {pk}, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('owner','seeker','admin')), created_at TEXT NOT NULL)""")
            conn.execute(f"""CREATE TABLE listings (
                id {pk}, owner_id BIGINT NOT NULL REFERENCES users(id), title TEXT NOT NULL, description TEXT NOT NULL,
                city TEXT NOT NULL, locality TEXT NOT NULL, address TEXT NOT NULL,
                rent INTEGER NOT NULL CHECK(rent>0), deposit INTEGER NOT NULL CHECK(deposit>=0),
                room_type TEXT NOT NULL, gender TEXT NOT NULL, available_beds INTEGER NOT NULL CHECK(available_beds>=0),
                amenities TEXT NOT NULL, photos TEXT NOT NULL, latitude REAL, longitude REAL, updated_at TEXT NOT NULL,
                verified INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active', is_demo INTEGER NOT NULL DEFAULT 0)""")
            cls.legacy_stamp="2025-01-01T00:00:00+00:00"
            cls.legacy_owner=conn.one("INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?) RETURNING id",
                ("Legacy Fixture","legacy@test.invalid","invalid-password-hash","owner",cls.legacy_stamp))["id"]
            cls.legacy_id=conn.one("""INSERT INTO listings(owner_id,title,description,city,locality,address,rent,deposit,room_type,
                gender,available_beds,amenities,photos,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
                (cls.legacy_owner,"Legacy fixture room","Fictional V0.2 record","Migration Fixture","Fixture area","",
                 1234,5678,"Private room","Any",1,"[]","[]",cls.legacy_stamp))["id"]
        cls.client=TestClient(app)
        cls.client.__enter__()
        cls.owner=cls.signup("Alice", "owner")
        cls.seeker=cls.signup("Bob", "seeker")
        cls.outsider=cls.signup("Chris","owner")
        with patch.dict(os.environ, {"BOOTSTRAP_ADMIN_EMAIL":"admin@test.example",
                                    "BOOTSTRAP_ADMIN_PASSWORD":"TestBootstrap123!"}):
            assert bootstrap_admin()
        result=cls.client.post("/api/v1/auth/login",json={"email":"admin@test.example","password":"TestBootstrap123!"})
        assert result.status_code==200,result.text
        cls.admin={"Authorization":"Bearer "+result.json()["access_token"]}
        cls.listing={
            "title":"Test furnished room","description":"Bright private room with Wi-Fi",
            "city":"Test City","locality":"Campus","address":"123 Example",
            "rent":4200,"deposit":5000,"room_type":"Private room","gender":"Any",
            "available_beds":2,"amenities":["Wi-Fi"],"photos":[],"latitude":21.1,"longitude":79.1
        }
        r=cls.client.post("/api/v1/listings",json=cls.listing,headers=cls.owner)
        assert r.status_code==201,r.text
        cls.lid=r.json()["id"]
    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None,None,None)
    @classmethod
    def signup(cls,name,role):
        response=cls.client.post("/api/v1/auth/register",json={"name":name,"email":name+"@test.example","password":"Password123!","role":role})
        assert response.status_code==201,response.text
        return {"Authorization":"Bearer "+response.json()["access_token"]}

    def test_admin_moderation_and_roles(self):
        c=self.client
        for path in ("/api/v1/admin/stats","/api/v1/admin/listings","/api/v1/admin/reports"):
            self.assertEqual(c.get(path).status_code,401)
            self.assertEqual(c.get(path,headers=self.owner).status_code,403)
            self.assertEqual(c.get(path,headers=self.seeker).status_code,403)
            self.assertEqual(c.get(path,headers=self.admin).status_code,200)
        r=c.post("/api/v1/listings",json={**self.listing,"title":"Moderation test rental","city":"Moderation City"},headers=self.outsider)
        self.assertEqual(r.status_code,201,r.text); lid=r.json()["id"]
        path=f"/api/v1/admin/listings/{lid}"
        self.assertEqual(c.patch(path,json={"verified":True},headers=self.outsider).status_code,403)
        self.assertEqual(c.patch(path,json={"verified":True},headers=self.admin).json()["verified"],True)
        self.assertEqual(c.patch(path,json={"status":"invalid"},headers=self.admin).status_code,422)
        self.assertEqual(c.patch(path,json={},headers=self.admin).status_code,422)
        self.assertEqual(c.post(f"/api/v1/listings/{lid}/reports",json={"reason":"     "},headers=self.seeker).status_code,422)
        report=c.post(f"/api/v1/listings/{lid}/reports",json={"reason":"Testing moderation review"},headers=self.seeker)
        self.assertEqual(report.status_code,201,report.text); rid=report.json()["id"]
        stats=c.get("/api/v1/admin/stats",headers=self.admin).json()
        self.assertGreaterEqual(stats["open_reports"],1)
        reports=c.get("/api/v1/admin/reports",params={"status":"open"},headers=self.admin).json()
        found=next(x for x in reports if x["id"]==rid)
        self.assertEqual(found["listing_title"],"Moderation test rental")
        self.assertEqual(found["reporter_name"],"Bob")
        suspended=c.patch(path,json={"status":"suspended"},headers=self.admin).json()
        self.assertEqual(suspended["status"],"suspended"); self.assertFalse(suspended["verified"])
        self.assertEqual(c.patch(path,json={"verified":True},headers=self.admin).status_code,422)
        self.assertEqual(c.get(f"/api/v1/listings/{lid}").status_code,404)
        self.assertNotIn(lid,[x["id"] for x in c.get("/api/v1/listings").json()])
        self.assertEqual(c.patch(f"/api/v1/listings/{lid}",json={"status":"active"},headers=self.outsider).status_code,403)
        self.assertEqual(c.delete(f"/api/v1/listings/{lid}",headers=self.outsider).status_code,403)
        admin_rows=c.get("/api/v1/admin/listings",params={"status":"suspended","search":"Moderation"},headers=self.admin).json()
        self.assertEqual([x["id"] for x in admin_rows],[lid])
        report_path=f"/api/v1/admin/reports/{rid}"
        self.assertEqual(c.patch(report_path,json={"status":"resolved"},headers=self.seeker).status_code,403)
        self.assertEqual(c.patch(report_path,json={"status":"resolved"},headers=self.admin).json()["status"],"resolved")
        self.assertEqual(c.patch(report_path,json={"status":"dismissed"},headers=self.admin).json()["status"],"dismissed")
        self.assertEqual(c.patch(report_path,json={"status":"open"},headers=self.admin).json()["status"],"open")
        self.assertEqual(c.patch(report_path,json={"status":"resolved"},headers=self.admin).json()["status"],"resolved")
        self.assertEqual(c.patch(path,json={"status":"active"},headers=self.admin).json()["status"],"active")
        self.assertEqual(c.get(f"/api/v1/listings/{lid}").status_code,200)

    def test_campus_search_and_explainable_match(self):
        c=self.client
        campuses=c.get("/api/v1/campuses").json()
        self.assertIn("vnit-nagpur",[x["id"] for x in campuses if not x["is_demo"]])
        demo=next(x for x in campuses if x["id"]=="demo-central")
        self.assertTrue(demo["is_demo"])
        results=c.get("/api/v1/listings",params={"campus_id":demo["id"],"radius_km":1,"sort":"distance"}).json()
        self.assertTrue(results)
        self.assertTrue(all(x["is_demo"] and x["distance_km"]<=1 for x in results))
        self.assertEqual([x["distance_km"] for x in results],sorted(x["distance_km"] for x in results))
        self.assertEqual(c.get("/api/v1/listings",params={"campus_id":"unknown"}).status_code,404)
        self.assertEqual(c.get("/api/v1/listings",params={"radius_km":2}).status_code,422)
        self.assertEqual(c.get("/api/v1/listings",params={"campus_id":demo["id"],"latitude":21.1,"longitude":79.1}).status_code,422)
        rows=c.get("/api/v1/listings",params={"campus_id":demo["id"],"radius_km":5,"max_rent":7000,
                   "preferred_amenities":"Wi-Fi,Laundry","sort":"match"}).json()
        self.assertTrue(rows)
        self.assertEqual([x["match_score"] for x in rows],sorted((x["match_score"] for x in rows),reverse=True))
        self.assertTrue(all(0<=x["match_score"]<=100 and x["rent"]<=7000 and x["match_reasons"] for x in rows))
        self.assertTrue(any("Within your budget" in x["match_reasons"] for x in rows))
        self.assertEqual(c.patch(f"/api/v1/admin/listings/{rows[0]['id']}",json={"verified":True},headers=self.admin).status_code,422)
        real=c.post("/api/v1/listings",json={**self.listing,"title":"Campus reference test rental","city":"Nagpur",
                    "latitude":21.12628,"longitude":79.05106},headers=self.outsider).json()
        real_results=c.get("/api/v1/listings",params={"campus_id":"vnit-nagpur","radius_km":1,"sort":"distance"}).json()
        self.assertIn(real["id"],[x["id"] for x in real_results])
        self.assertTrue(all(not x["is_demo"] for x in real_results))

    def test_campus_configuration(self):
        with patch.dict(os.environ,{"CAMPUSES_JSON":'[{"id":"custom","name":"Custom College","city":"Test City","latitude":21.1,"longitude":79.1}]'}):
            configured=load_campuses(False)
            self.assertIn("custom",configured)
            self.assertIn("vnit-nagpur",configured)
            self.assertNotIn("demo-central",configured)
        with patch.dict(os.environ,{"CAMPUSES_JSON":'[{ "id":"x" }]'}):
            with self.assertRaises(RuntimeError): load_campuses(True)

    def test_bootstrap_admin_privilege_protection(self):
        c=self.client
        with patch.dict(os.environ,{"BOOTSTRAP_ADMIN_EMAIL":"admin@test.example",
                                    "BOOTSTRAP_ADMIN_PASSWORD":"ChangedPassword123!"}):
            self.assertFalse(bootstrap_admin())
        self.assertEqual(c.post("/api/v1/auth/login",json={"email":"admin@test.example","password":"ChangedPassword123!"}).status_code,401)
        self.assertEqual(c.post("/api/v1/auth/login",json={"email":"admin@test.example","password":"TestBootstrap123!"}).json()["user"]["role"],"admin")
        with patch.dict(os.environ,{"BOOTSTRAP_ADMIN_EMAIL":"bob@test.example",
                                    "BOOTSTRAP_ADMIN_PASSWORD":"TestBootstrap123!"}):
            with self.assertRaises(RuntimeError): bootstrap_admin()
        self.assertEqual(c.get("/api/v1/auth/me",headers=self.seeker).json()["role"],"seeker")
        with patch.dict(os.environ,{"BOOTSTRAP_ADMIN_EMAIL":"newadmin@test.example","BOOTSTRAP_ADMIN_PASSWORD":"short"}):
            with self.assertRaises(RuntimeError): bootstrap_admin()

    def test_auth_throttling(self):
        c=self.client
        for _ in range(8):
            self.assertEqual(c.post("/api/v1/auth/login",json={"email":"rate-limit@test.example","password":"not-real"}).status_code,401)
        response=c.post("/api/v1/auth/login",json={"email":"rate-limit@test.example","password":"not-real"})
        self.assertEqual(response.status_code,429)
        self.assertGreater(int(response.headers["Retry-After"]),0)

    def test_auth(self):
        c=self.client
        self.assertEqual(c.get("/api/v1/auth/me",headers=self.owner).json()["role"],"owner")
        self.assertEqual(c.get("/api/v1/auth/me").status_code,401)
        self.assertEqual(c.get("/api/v1/auth/me",headers={"Authorization":"Bearer fake"}).status_code,401)
        self.assertEqual(c.post("/api/v1/auth/login",json={"email":"ALICE@test.example","password":"Password123!"}).status_code,200)
        self.assertEqual(c.post("/api/v1/auth/login",json={"email":"alice@test.example","password":"bad"}).status_code,401)
        self.assertEqual(c.post("/api/v1/auth/register",json={"name":"Alice","email":"alice@test.example","password":"Password123!","role":"owner"}).status_code,409)
        self.assertEqual(c.post("/api/v1/auth/register",json={"name":"Admin","email":"admin@test.example","password":"Password123!","role":"admin"}).status_code,422)
    def test_listing_search_update_and_roles(self):
        c=self.client; lid=self.lid
        r=c.get("/api/v1/listings",params={"city":"Test City","min_rent":4000,"max_rent":5000,"room_type":"Private room","amenities":"Wi-Fi","latitude":21.1,"longitude":79.1,"radius_km":1})
        self.assertEqual(r.status_code,200,r.text);self.assertEqual([x["id"] for x in r.json()],[lid])
        self.assertEqual(c.get(f"/api/v1/listings/{lid}").json()["rent"],4200)
        self.assertEqual(c.post("/api/v1/listings",json=self.listing,headers=self.seeker).status_code,403)
        self.assertEqual(c.patch(f"/api/v1/listings/{lid}",json={"rent":1},headers=self.outsider).status_code,403)
        self.assertEqual(c.patch(f"/api/v1/listings/{lid}",json={"verified":True,"rent":4200},headers=self.owner).json()["verified"],False)
        self.assertEqual(c.get("/api/v1/owner/listings",headers=self.owner).json()[0]["id"],lid)
        r=c.post("/api/v1/listings",json={**self.listing,"title":"Archive this"},headers=self.owner)
        aid=r.json()["id"]
        self.assertEqual(c.delete(f"/api/v1/listings/{aid}",headers=self.owner).status_code,200)
        self.assertEqual(c.get(f"/api/v1/listings/{aid}").status_code,404)
    def test_favorites(self):
        c=self.client;lid=self.lid
        for _ in range(2): self.assertEqual(c.post(f"/api/v1/favorites/{lid}",headers=self.seeker).status_code,200)
        self.assertEqual(len(c.get("/api/v1/favorites",headers=self.seeker).json()),1)
        self.assertEqual(c.delete(f"/api/v1/favorites/{lid}",headers=self.seeker).status_code,200)
        self.assertEqual(c.get("/api/v1/favorites",headers=self.seeker).json(),[])
    def test_private_chat(self):
        c=self.client
        r=c.post("/api/v1/conversations",json={"listing_id":self.lid},headers=self.seeker)
        self.assertEqual(r.status_code,201,r.text); cid=r.json()["id"]
        self.assertEqual(c.post("/api/v1/conversations",json={"listing_id":self.lid},headers=self.seeker).json()["id"],cid)
        path=f"/api/v1/conversations/{cid}/messages"
        self.assertEqual(c.post(path,json={"body":"Hello!"},headers=self.seeker).status_code,201)
        self.assertEqual(c.post(path,json={"body":"Welcome."},headers=self.owner).status_code,201)
        r=c.get(path,headers=self.owner)
        self.assertEqual([x["body"] for x in r.json()],["Hello!","Welcome."])
        self.assertEqual(c.get(path,headers=self.outsider).status_code,404)
        self.assertEqual(c.post(path,json={"body":"intrusion"},headers=self.outsider).status_code,404)
        self.assertEqual(c.get("/api/v1/conversations",headers=self.outsider).json(),[])
        self.assertEqual(c.post(path,json={"body":"  "},headers=self.owner).status_code,422)
    def test_websocket_authorization(self):
        c=self.client
        cid=c.post("/api/v1/conversations",json={"listing_id":self.lid},headers=self.seeker).json()["id"]
        c.post(f"/api/v1/conversations/{cid}/messages",json={"body":"Live update"},headers=self.seeker)
        with c.websocket_connect(f"/api/v1/conversations/{cid}/live") as ws:
            ws.send_json({"token":self.owner["Authorization"].split()[1]})
            payload=ws.receive_json()
            self.assertEqual(payload["type"],"messages")
            self.assertTrue(any(m["body"]=="Live update" for m in payload["messages"]))
        with c.websocket_connect(f"/api/v1/conversations/{cid}/live") as ws:
            ws.send_json({"token":self.outsider["Authorization"].split()[1]})
            with self.assertRaises(WebSocketDisconnect) as error:
                ws.receive_json()
            self.assertEqual(error.exception.code,1008)
    def test_visit_workflow(self):
        c=self.client
        data={"listing_id":self.lid,"scheduled_at":(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),"note":"Please show the room"}
        r=c.post("/api/v1/visits",json=data,headers=self.seeker)
        self.assertEqual(r.status_code,201,r.text); vid=r.json()["id"]
        path=f"/api/v1/visits/{vid}"
        self.assertEqual(c.patch(path,json={"status":"accepted"},headers=self.seeker).status_code,400)
        self.assertEqual(c.patch(path,json={"status":"accepted"},headers=self.outsider).status_code,404)
        self.assertEqual(c.patch(path,json={"status":"accepted"},headers=self.owner).json()["status"],"accepted")
        self.assertEqual(c.patch(path,json={"status":"completed"},headers=self.owner).json()["status"],"completed")
        self.assertEqual(c.patch(path,json={"status":"cancelled"},headers=self.owner).status_code,400)
    def test_image_upload(self):
        c=self.client
        buffer=io.BytesIO(); Image.new("RGB",(64,64),"red").save(buffer,format="PNG")
        f={"file":("image.png",buffer.getvalue(),"image/png")}
        self.assertEqual(c.post("/api/v1/uploads",files=f,headers=self.seeker).status_code,403)
        self.assertEqual(c.post("/api/v1/uploads",files={"file":("fake.jpg",b"bad image","image/jpeg")},headers=self.owner).status_code,400)
        r=c.post("/api/v1/uploads",files=f,headers=self.owner)
        self.assertEqual(r.status_code,201,r.text)
        image=c.get(r.json()["url"])
        self.assertEqual(image.status_code,200)
        self.assertEqual(image.headers["content-type"],"image/jpeg")
        self.assertTrue(image.content.startswith(b"\xff\xd8"))
        self.assertEqual(image.headers["Cache-Control"],"public, max-age=3600")
        self.assertEqual(c.get("/uploads/not-found.jpg").status_code,404)
        from backend.media import get_image
        self.assertEqual(get_image(r.json()["url"].rsplit("/",1)[1]),image.content)
    def test_demo_and_report(self):
        c=self.client
        r=c.post("/api/v1/auth/login",json={"email":"student@example.com","password":"DemoPass123!"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(any(x["is_demo"] for x in c.get("/api/v1/listings",params={"city":"Nagpur"}).json()))
        self.assertEqual(c.post(f"/api/v1/listings/{self.lid}/reports",json={"reason":"Testing report"},headers=self.seeker).status_code,201)
        self.assertEqual(c.get("/api/v1/admin/reports",headers=self.owner).status_code,403)

    def test_v1_safe_validation_and_large_ids(self):
        c=self.client
        invalid_password="secret"
        r=c.post("/api/v1/auth/register",json={"name":"Valid Name","email":"redact@test.invalid","password":invalid_password,"role":"owner"})
        self.assertEqual(r.status_code,422,r.text)
        self.assertNotIn(invalid_password,r.text)
        self.assertTrue(all("input" not in error and "ctx" not in error for error in r.json()["detail"]))
        for body in (
            {**self.listing,"title":"   "},
            {**self.listing,"city":"Test\x00City"},
            {**self.listing,"amenities":["A\x00B"]},
        ):
            self.assertEqual(c.post("/api/v1/listings",json=body,headers=self.owner).status_code,422)
        self.assertEqual(c.get("/api/v1/listings",params={"search":"bad\x00term"}).status_code,422)
        self.assertEqual(c.get("/api/v1/listings/9223372036854775808").status_code,422)
        self.assertEqual(c.get("/api/v1/listings",params={"min_rent":9223372036854775808}).status_code,422)
        self.assertEqual(c.post("/api/v1/conversations",json={"listing_id":9223372036854775808},headers=self.seeker).status_code,422)
        self.assertEqual(c.get("/uploads/"+"z"*32+".jpg").status_code,404)
        self.assertEqual(c.get("/api/v1/health").json()["version"],"1.0.0")

    def test_v1_write_rate_limits(self):
        from backend.rate_limit import WRITE_LIMITS, WINDOW_SECONDS
        import time
        c=self.client
        # A distinct earlier fixed window isolates the lowered test budget
        # from other regression requests without clearing their buckets.
        stamp = time.time() - 2*WINDOW_SECONDS
        with patch("backend.rate_limit.time.time",return_value=stamp), patch.dict(WRITE_LIMITS,{"report":1}):
            path=f"/api/v1/listings/{self.lid}/reports"
            self.assertEqual(c.post(path,json={"reason":"First synthetic rate report"},headers=self.seeker).status_code,201)
            denied=c.post(path,json={"reason":"Second synthetic rate report"},headers=self.seeker)
            self.assertEqual(denied.status_code,429,denied.text)
            self.assertGreater(int(denied.headers["Retry-After"]),0)
            # Another account does not share the authenticated write budget.
            self.assertEqual(c.post(path,json={"reason":"Another synthetic rate report"},headers=self.outsider).status_code,201)

    def test_v3_migration_and_cost_fields(self):
        c=self.client
        # Calling the migration again is safe. Existing data is unchanged.
        init_db()
        legacy=c.get(f"/api/v1/listings/{self.legacy_id}").json()
        self.assertEqual(legacy["owner_id"],self.legacy_owner)
        self.assertEqual(legacy["updated_at"],self.legacy_stamp)
        self.assertEqual(legacy["rent"],1234)
        self.assertEqual(legacy["deposit"],5678)
        self.assertIsNone(legacy["availability_confirmed_at"])
        self.assertEqual(legacy["availability_freshness"],"unknown")
        for field in ("utilities_cost","food_cost","other_cost"):
            self.assertIsNone(legacy[field])
        self.assertEqual(c.get("/api/v1/listings",params={"city":"Migration Fixture","fresh_only":True}).json(),[])
        sample={**self.listing,"city":"Cost Fixture","utilities_cost":0,"food_cost":1200,"other_cost":None}
        created=c.post("/api/v1/listings",json=sample,headers=self.owner)
        self.assertEqual(created.status_code,201,created.text)
        row=created.json()
        self.assertEqual((row["utilities_cost"],row["food_cost"],row["other_cost"]),(0,1200,None))
        path=f"/api/v1/listings/{row['id']}"
        self.assertEqual(c.patch(path,json={"food_cost":0,"other_cost":350},headers=self.outsider).status_code,403)
        r=c.patch(path,json={"food_cost":None,"other_cost":350},headers=self.owner)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual((r.json()["utilities_cost"],r.json()["food_cost"],r.json()["other_cost"]),(0,None,350))
        self.assertEqual(c.patch(path,json={"utilities_cost":-1},headers=self.owner).status_code,422)
        self.assertEqual(c.post("/api/v1/listings",json={**sample,"food_cost":-20},headers=self.owner).status_code,422)
        self.assertEqual(c.get(path).json()["other_cost"],350)

    def test_v3_availability_freshness(self):
        c=self.client
        created=c.post("/api/v1/listings",json={**self.listing,"city":"Freshness Fixture"},headers=self.owner)
        self.assertEqual(created.status_code,201,created.text)
        row=created.json()
        lid=row["id"]; path=f"/api/v1/listings/{lid}"
        confirm=path+"/confirm-availability"
        params={"city":"Freshness Fixture","fresh_only":True}
        self.assertEqual(row["availability_freshness"],"fresh")
        self.assertTrue(row["availability_confirmed_at"])
        self.assertEqual(c.get("/api/v1/listings",params=params).json()[0]["id"],lid)
        stale_stamp=(datetime.now(timezone.utc)-timedelta(days=8)).isoformat()
        with db() as conn:
            conn.execute("UPDATE listings SET availability_confirmed_at=? WHERE id=?",(stale_stamp,lid))
        self.assertEqual(c.get(path).json()["availability_freshness"],"stale")
        self.assertEqual(c.get("/api/v1/listings",params=params).json(),[])
        edited=c.patch(path,json={"description":"Unrelated changes cannot renew availability"},headers=self.owner).json()
        self.assertEqual(edited["availability_confirmed_at"],stale_stamp)
        self.assertEqual(edited["availability_freshness"],"stale")
        self.assertEqual(c.patch(path,json={"available_beds":row["available_beds"]},headers=self.owner).json()["availability_freshness"],"stale")
        self.assertEqual(c.post(confirm).status_code,401)
        for actor in (self.seeker,self.outsider,self.admin):
            self.assertEqual(c.post(confirm,headers=actor).status_code,403)
        confirmed=c.post(confirm,headers=self.owner).json()
        self.assertEqual(confirmed["availability_freshness"],"fresh")
        self.assertNotEqual(confirmed["availability_confirmed_at"],stale_stamp)
        self.assertEqual(c.get("/api/v1/listings",params=params).json()[0]["id"],lid)
        with db() as conn:
            conn.execute("UPDATE listings SET availability_confirmed_at=NULL WHERE id=?",(lid,))
        refreshed=c.patch(path,json={"available_beds":1},headers=self.owner).json()
        self.assertEqual(refreshed["availability_freshness"],"fresh")
        self.assertEqual(c.patch(path,json={"available_beds":0},headers=self.owner).json()["availability_freshness"],"fresh")
        self.assertEqual(c.get("/api/v1/listings",params=params).json(),[])
        self.assertEqual(c.get("/api/v1/listings",params={**params,"available_only":False}).json()[0]["id"],lid)
        c.patch(path,json={"status":"inactive"},headers=self.owner)
        self.assertEqual(c.post(confirm,headers=self.owner).status_code,403)
        c.patch(path,json={"status":"active"},headers=self.owner)
        c.patch(f"/api/v1/admin/listings/{lid}",json={"status":"suspended"},headers=self.admin)
        self.assertEqual(c.post(confirm,headers=self.owner).status_code,403)

    def test_v3_blocking_and_privacy(self):
        c=self.client
        owner_id=c.get("/api/v1/auth/me",headers=self.owner).json()["id"]
        seeker_id=c.get("/api/v1/auth/me",headers=self.seeker).json()["id"]
        owner_block=f"/api/v1/blocks/{owner_id}"
        seeker_block=f"/api/v1/blocks/{seeker_id}"
        self.assertEqual(c.get("/api/v1/blocks").status_code,401)
        self.assertEqual(c.post(owner_block,headers=self.owner).status_code,400)
        self.assertEqual(c.post(seeker_block,headers=self.outsider).status_code,404)
        self.assertEqual(c.post("/api/v1/blocks/99999999",headers=self.seeker).status_code,404)
        # Public listing owner may be blocked even before a chat exists.
        row=c.post("/api/v1/listings",json={**self.listing,"city":"Block Fixture"},headers=self.owner).json()
        lid=row["id"]
        conv={"listing_id":lid}
        visit={"listing_id":lid,"scheduled_at":(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),"note":"Fixture visit"}
        self.assertEqual(c.post(owner_block,headers=self.seeker).status_code,200)
        self.assertEqual(c.post("/api/v1/conversations",json=conv,headers=self.seeker).status_code,403)
        self.assertEqual(c.post("/api/v1/visits",json=visit,headers=self.seeker).status_code,403)
        self.assertEqual(c.delete(owner_block,headers=self.seeker).status_code,200)
        convo=c.post("/api/v1/conversations",json=conv,headers=self.seeker).json()
        cid=convo["id"]; path=f"/api/v1/conversations/{cid}/messages"
        self.assertEqual(convo["other_user_id"],owner_id)
        self.assertFalse(convo["interaction_blocked"])
        c.post(path,json={"body":"Fixture history"},headers=self.seeker)
        vid=c.post("/api/v1/visits",json=visit,headers=self.seeker).json()["id"]
        accepted_id=c.post("/api/v1/visits",json=visit,headers=self.seeker).json()["id"]
        c.patch(f"/api/v1/visits/{accepted_id}",json={"status":"accepted"},headers=self.owner)
        # Owner blocks seeker; both chat directions and visit initiation disabled.
        for _ in range(2):
            self.assertEqual(c.post(seeker_block,headers=self.owner).json(),{"blocked":True})
        self.assertEqual(c.get("/api/v1/blocks",headers=self.owner).json(),[{"user_id":seeker_id,"name":"Bob"}])
        for actor in (self.seeker,self.outsider):
            self.assertEqual(c.get("/api/v1/blocks",headers=actor).json(),[])
        for actor,other_id,blocked_by_me in ((self.owner,seeker_id,True),(self.seeker,owner_id,False)):
            current=next(x for x in c.get("/api/v1/conversations",headers=actor).json() if x["id"]==cid)
            self.assertTrue(current["interaction_blocked"])
            self.assertEqual(current["other_user_id"],other_id)
            self.assertEqual(current["blocked_by_me"],blocked_by_me)
            self.assertEqual(c.post(path,json={"body":"Must not send"},headers=actor).status_code,403)
            self.assertEqual([x["body"] for x in c.get(path,headers=actor).json()],["Fixture history"])
            statuses={x["id"]:x["status"] for x in c.get("/api/v1/visits",headers=actor).json()}
            self.assertEqual((statuses[vid],statuses[accepted_id]),("cancelled","cancelled"))
        self.assertEqual(c.post("/api/v1/conversations",json=conv,headers=self.seeker).status_code,403)
        self.assertEqual(c.post("/api/v1/visits",json=visit,headers=self.seeker).status_code,403)
        self.assertEqual(c.patch(f"/api/v1/visits/{vid}",json={"status":"accepted"},headers=self.owner).status_code,403)
        self.assertEqual(c.get(path,headers=self.outsider).status_code,404)
        # Both may block independently; removing one direction does not clear the other.
        self.assertEqual(c.post(owner_block,headers=self.seeker).status_code,200)
        self.assertEqual(c.delete(seeker_block,headers=self.owner).json(),{"blocked":False})
        self.assertEqual(c.post(path,json={"body":"Still blocked"},headers=self.owner).status_code,403)
        self.assertEqual(c.delete(owner_block,headers=self.seeker).json(),{"blocked":False})
        self.assertEqual(c.delete(owner_block,headers=self.seeker).json(),{"blocked":False})
        self.assertEqual(c.post(path,json={"body":"Resumed after unblock"},headers=self.owner).status_code,201)
        statuses={x["id"]:x["status"] for x in c.get("/api/v1/visits",headers=self.seeker).json()}
        self.assertEqual((statuses[vid],statuses[accepted_id]),("cancelled","cancelled"))
        self.assertEqual(c.post("/api/v1/visits",json=visit,headers=self.seeker).status_code,201)


    def test_v4_roommate_matching_opt_in_and_privacy(self):
        c=self.client
        profile="/api/v1/roommate/profile"; matches="/api/v1/roommate/matches"
        fixture={"enabled":True,"city":"Fixture City","budget_max":6000,"schedule":"early",
                 "cleanliness":"structured","quiet":"quiet"}
        first=self.signup("RoommateAlpha","seeker")
        second=self.signup("RoommateBeta","seeker")
        third=self.signup("RoommateGamma","seeker")
        for route in (profile,matches):
            self.assertEqual(c.get(route).status_code,401)
            for actor in (self.owner,self.admin):
                self.assertEqual(c.get(route,headers=actor).status_code,403)
        self.assertEqual(c.post(profile,json=fixture,headers=self.owner).status_code,403)
        self.assertFalse(c.get(profile,headers=first).json()["enabled"])
        self.assertEqual(c.get(matches,headers=first).json(),[])
        for bad in ({"city":""},{"city":"test@example.invalid"},{"city":"1234567890"},{"city":"https://fixture.invalid"},
                    {"budget_max":0},{"schedule":"unknown"},{"email":"fake@example.invalid"}):
            self.assertEqual(c.post(profile,json={**fixture,**bad},headers=first).status_code,422)
        saved=c.post(profile,json=fixture,headers=first)
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(saved.json(),fixture)
        self.assertEqual(c.get(matches,headers=first).json(),[])
        c.post(profile,json={**fixture,"city":"fixture   city"},headers=second)
        c.post(profile,json={**fixture,"city":"Different Fixture City"},headers=third)
        result=c.get(matches,headers=first).json()
        self.assertEqual(len(result),1)
        first_match=result[0]
        self.assertEqual(set(first_match),{"profile_id","city","budget_max","schedule","cleanliness","quiet","match_score","match_reasons"})
        self.assertEqual(first_match["match_score"],100)
        self.assertRegex(first_match["profile_id"],r"^[a-f0-9]{32}$")
        self.assertIn("Same preferred city",first_match["match_reasons"])
        self.assertEqual(c.get(matches,headers=third).json(),[])
        c.post(profile,json={**fixture,"schedule":"late","cleanliness":"relaxed","quiet":"social","budget_max":None},headers=third)
        result=c.get(matches,headers=first).json()
        self.assertEqual(len(result),2)
        self.assertGreater(result[0]["match_score"],result[1]["match_score"])
        self.assertIsNone(result[1]["budget_max"])
        # Opt-out is immediate without deleting preferences; no stable identifier
        # survives disable/re-enable and no profile can be found by account ID.
        c.post(profile,json={**fixture,"enabled":False},headers=second)
        self.assertFalse(c.get(profile,headers=second).json()["enabled"])
        self.assertEqual(c.get(matches,headers=second).json(),[])
        self.assertNotIn(first_match["profile_id"],[r["profile_id"] for r in c.get(matches,headers=first).json()])
        c.post(profile,json=fixture,headers=second)
        after=c.get(matches,headers=first).json()[0]
        self.assertNotEqual(after["profile_id"],first_match["profile_id"])
        self.assertEqual(after["match_score"],100)
        init_db()
        self.assertEqual(c.get(profile,headers=first).json(),fixture)
        self.assertEqual(c.get(matches,headers=first).json()[0]["profile_id"],after["profile_id"])

    def test_v4_owner_analytics_isolation(self):
        c=self.client; route="/api/v1/owner/analytics"
        owner=self.signup("AnalyticsOwner","owner")
        seeker=self.signup("AnalyticsSeeker","seeker")
        self.assertEqual(c.get(route).status_code,401)
        for actor in (seeker,self.admin):
            self.assertEqual(c.get(route,headers=actor).status_code,403)
        empty=c.get(route,headers=owner).json()
        self.assertEqual(empty["total_listings"],0)
        self.assertEqual(empty["listings"],[])
        room=c.post("/api/v1/listings",json={**self.listing,"city":"Analytics Fixture"},headers=owner).json()
        other=c.post("/api/v1/listings",json={**self.listing,"city":"Analytics Fixture"},headers=self.outsider).json()
        lid=room["id"]
        self.assertEqual(c.post(f"/api/v1/favorites/{lid}",headers=seeker).status_code,200)
        self.assertEqual(c.post(f"/api/v1/favorites/{lid}",headers=self.seeker).status_code,200)
        conv={"listing_id":lid}
        c.post("/api/v1/conversations",json=conv,headers=seeker)
        c.post("/api/v1/conversations",json=conv,headers=self.seeker)
        visit={"listing_id":lid,"scheduled_at":(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),"note":"Fixture"}
        pending=c.post("/api/v1/visits",json=visit,headers=seeker).json()["id"]
        completed=c.post("/api/v1/visits",json=visit,headers=seeker).json()["id"]
        accepted=c.post("/api/v1/visits",json=visit,headers=self.seeker).json()["id"]
        c.patch(f"/api/v1/visits/{completed}",json={"status":"accepted"},headers=owner)
        c.patch(f"/api/v1/visits/{completed}",json={"status":"completed"},headers=owner)
        c.patch(f"/api/v1/visits/{accepted}",json={"status":"accepted"},headers=owner)
        result=c.get(route,headers=owner).json()
        self.assertEqual(result["total_listings"],1)
        self.assertEqual(result["active_listings"],1)
        self.assertEqual(result["available_beds"],2)
        self.assertEqual(result["total_favorites"],2)
        self.assertEqual(result["total_conversations"],2)
        self.assertEqual(result["total_visits"],3)
        self.assertEqual((result["pending_visits"],result["accepted_visits"],result["completed_visits"]),(1,1,1))
        self.assertEqual([r["id"] for r in result["listings"]],[lid])
        row=result["listings"][0]
        self.assertEqual((row["favorites"],row["conversations"],row["visits"]),(2,2,3))
        self.assertNotIn(other["id"],[r["id"] for r in result["listings"]])
        self.assertNotIn(lid,[r["id"] for r in c.get(route,headers=self.outsider).json()["listings"]])
        self.assertFalse(any(key in str(result) for key in ("@test.example","sender_id","seeker_name","email","password_hash")))
        c.patch(f"/api/v1/listings/{lid}",json={"status":"inactive"},headers=owner)
        after=c.get(route,headers=owner).json()
        self.assertEqual((after["active_listings"],after["available_beds"],after["total_visits"]),(0,0,3))

    def test_v4_notification_privacy_and_state(self):
        c=self.client; route="/api/v1/notifications"
        owner=self.signup("NotifyOwner","owner")
        seeker=self.signup("NotifySeeker","seeker")
        owner_id=c.get("/api/v1/auth/me",headers=owner).json()["id"]
        self.assertEqual(c.get(route).status_code,401)
        self.assertEqual(c.get(route,headers=owner).json(),[])
        self.assertEqual(c.get(route+"/unread-count",headers=owner).json(),{"count":0})
        room=c.post("/api/v1/listings",json={**self.listing,"city":"Notification Fixture"},headers=owner).json()
        lid=room["id"]
        cid=c.post("/api/v1/conversations",json={"listing_id":lid},headers=seeker).json()["id"]
        msg_path=f"/api/v1/conversations/{cid}/messages"
        self.assertEqual(c.post(msg_path,json={"body":"Private synthetic message body"},headers=seeker).status_code,201)
        self.assertEqual(c.get(route,headers=seeker).json(),[])
        self.assertEqual(c.get(route+"/unread-count",headers=owner).json(),{"count":1})
        result=c.get(route,headers=owner).json(); note=result[0]
        self.assertEqual(set(note),{"id","kind","message","conversation_id","visit_id","created_at","read_at"})
        self.assertEqual((note["kind"],note["conversation_id"],note["visit_id"],note["read_at"]),("message",cid,None,None))
        self.assertNotIn("Private synthetic",str(note))
        read=route+f"/{note['id']}/read"
        for actor in (seeker,self.admin,self.outsider):
            self.assertEqual(c.post(read,headers=actor).status_code,404)
        self.assertEqual(c.post(read,headers=owner).json(),{"status":"ok"})
        first_read=c.get(route,headers=owner).json()[0]["read_at"]
        self.assertIsNotNone(first_read)
        self.assertEqual(c.post(read,headers=owner).status_code,200)
        self.assertEqual(c.get(route,headers=owner).json()[0]["read_at"],first_read)
        self.assertEqual(c.get(route+"/unread-count",headers=owner).json(),{"count":0})
        c.post(msg_path,json={"body":"Private reply"},headers=owner)
        self.assertEqual(c.get(route+"/unread-count",headers=seeker).json(),{"count":1})
        visit={"listing_id":lid,"scheduled_at":(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),"note":"Private fixture note"}
        vid=c.post("/api/v1/visits",json=visit,headers=seeker).json()["id"]
        visit_note=c.get(route,headers=owner).json()[0]
        self.assertEqual((visit_note["kind"],visit_note["visit_id"]),("visit_requested",vid))
        self.assertNotIn("Private fixture note",str(visit_note))
        c.patch(f"/api/v1/visits/{vid}",json={"status":"accepted"},headers=owner)
        update=c.get(route,headers=seeker).json()[0]
        self.assertEqual((update["kind"],update["visit_id"]),("visit_updated",vid))
        # Blocking cancels existing visits, but blocked attempts emit no events.
        self.assertEqual(c.post(f"/api/v1/blocks/{owner_id}",headers=seeker).status_code,200)
        cancelled=c.get(route,headers=owner).json()[0]
        self.assertEqual((cancelled["kind"],cancelled["visit_id"]),("visit_updated",vid))
        self.assertEqual(cancelled["message"],"A visit was cancelled.")
        owner_count=c.get(route+"/unread-count",headers=owner).json()["count"]
        seeker_count=c.get(route+"/unread-count",headers=seeker).json()["count"]
        self.assertEqual(c.post(msg_path,json={"body":"Blocked"},headers=seeker).status_code,403)
        self.assertEqual(c.post(msg_path,json={"body":"Blocked"},headers=owner).status_code,403)
        self.assertEqual(c.post("/api/v1/visits",json=visit,headers=seeker).status_code,403)
        self.assertEqual(c.get(route+"/unread-count",headers=owner).json()["count"],owner_count)
        self.assertEqual(c.get(route+"/unread-count",headers=seeker).json()["count"],seeker_count)
        self.assertEqual(c.post(route+"/read-all",headers=owner).json(),{"status":"ok"})
        self.assertEqual(c.get(route+"/unread-count",headers=owner).json(),{"count":0})
        self.assertEqual(c.get(route+"/unread-count",headers=seeker).json()["count"],seeker_count)
        init_db()
        self.assertEqual(c.get(route,headers=owner).json()[0]["id"],cancelled["id"])
        self.assertEqual(c.get(route+"/unread-count",headers=owner).json(),{"count":0})

def tearDownModule():
    if test_url and test_url.startswith(("postgres://","postgresql://")):
        with psycopg.connect(test_url,autocommit=True) as setup:
            setup.execute(f"DROP SCHEMA {schema} CASCADE")
    tmp.cleanup()
