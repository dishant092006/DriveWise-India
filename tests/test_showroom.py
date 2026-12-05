import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app import create_app
from database.db import get_connection


class ShowroomTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "showroom.db"
        self.app = create_app({"DATABASE":self.path,"ADMIN_SETUP_TOKEN":"local-owner-code"})
        self.admin = self.app.test_client()
        self.user = self.app.test_client()

    def account(self,client,action,email,**fields):
        return client.post("/api/account/"+action,json={"email":email,"name":"Owner","password":"test-pass-123",**fields})

    def test_roles_account_feedback_and_listing(self):
        self.assertEqual(self.user.get("/api/health").json["records"]["sales"],0)
        self.assertEqual(self.user.get("/api/customers").status_code,401)
        self.assertEqual(self.account(self.user,"register","user@example.test",role="admin").status_code,200)
        self.assertEqual(self.user.post("/api/cars",json={}).status_code,403)
        self.assertEqual(self.account(self.admin,"setup","admin@example.test",token="wrong").status_code,403)
        self.assertEqual(self.account(self.admin,"setup","admin@example.test",token="local-owner-code").status_code,200)
        self.assertEqual(self.account(self.admin,"setup","other@example.test",token="local-owner-code").status_code,403)
        car = self.admin.post("/api/cars",json={"brand":"Honda","model":"City","variant":"V","fuel_type":"Petrol","transmission":"Manual","seating_capacity":5}).json["car"]
        self.assertGreater(car["estimate_inr"],0)
        self.assertEqual(car["price"],car["estimate_inr"])
        url = "/api/cars/"+str(car["id"])
        buf = io.BytesIO()
        Image.new("RGB",(30,20),"blue").save(buf,"PNG")
        buf.seek(0)
        response = self.admin.post(url+"/listing",data={"price":"1500000","photo":(buf,"image.png")})
        self.assertEqual(response.status_code,200)
        updated = self.user.get(url).json["car"]
        self.assertEqual(updated["price"],1500000)
        self.assertFalse(updated["auto_priced"])
        self.assertEqual(self.user.get(updated["image_url"]).mimetype,"image/jpeg")
        review = self.user.post("/api/feedback",json={"rating":4,"review_text":"Improve rear visibility.","review_date":"2026-01-01","car_id":car["id"],"customer_id":999})
        self.assertEqual(review.json["customer_id"],self.user.get("/api/account").json["account"]["customer_id"])
        self.user.post("/api/account/logout")
        self.assertIsNone(self.user.get("/api/account").json["account"])
        self.assertEqual(self.account(self.user,"login","user@example.test").status_code,200)

    def test_cleanup_preserves_manual_dependencies(self):
        with get_connection(self.path) as db:
            customer = db.execute("INSERT INTO customers(name,data_source) VALUES('Fixture','synthetic')").lastrowid
            db.execute("INSERT INTO feedback(car_id,customer_id,rating,review_date) VALUES(1,?,4,'2025-01-01')",(customer,))
            db.execute("INSERT INTO feedback(car_id,rating,review_date,data_source) VALUES(1,4,'2025-01-01','synthetic')")
        create_app({"DATABASE":self.path})
        with get_connection(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT customer_id FROM feedback").fetchone()[0],customer)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
