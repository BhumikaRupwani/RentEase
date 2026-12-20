"""Integration tests using isolated SQLite by default; set TEST_DATABASE_URL for PostgreSQL."""
import io
import os
from pathlib import Path
import tempfile
import unittest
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

class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client=TestClient(app)
        cls.client.__enter__()
        cls.owner=cls.signup("Alice", "owner")
        cls.seeker=cls.signup("Bob", "seeker")
        cls.outsider=cls.signup("Chris","owner")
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
        self.assertEqual(c.get(r.json()["url"]).status_code,200)
    def test_demo_and_report(self):
        c=self.client
        r=c.post("/api/v1/auth/login",json={"email":"student@example.com","password":"DemoPass123!"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(c.get("/api/v1/listings",params={"city":"Nagpur"}).json()[0]["is_demo"])
        self.assertEqual(c.post(f"/api/v1/listings/{self.lid}/reports",json={"reason":"Testing report"},headers=self.seeker).status_code,201)
        self.assertEqual(c.get("/api/v1/admin/reports",headers=self.owner).status_code,403)

def tearDownModule():
    if test_url and test_url.startswith(("postgres://","postgresql://")):
        with psycopg.connect(test_url,autocommit=True) as setup:
            setup.execute(f"DROP SCHEMA {schema} CASCADE")
    tmp.cleanup()
