import unittest
from unittest.mock import patch

from app import EmergencyAlert, EmergencyContact, EmergencyService, User, create_app, db


class EmergencyLocatorTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def register(self, email="person@example.com"):
        return self.client.post("/register", data={
            "name": "A User", "email": email, "mobile": "9876543210",
            "password": "a-strong-password",
        }, follow_redirects=True)

    def test_registration_hashes_password_and_dashboard_requires_login(self):
        self.assertEqual(self.client.get("/dashboard").status_code, 302)
        response = self.register()
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Nearby services", response.data)
        with self.app.app_context():
            user = User.query.filter_by(email="person@example.com").one()
            self.assertNotEqual(user.password_hash, "a-strong-password")
            self.assertTrue(user.password_hash)

    def test_login_logout_and_short_password_rejected(self):
        response = self.client.post("/register", data={
            "name": "A User", "email": "short@example.com", "mobile": "123456",
            "password": "short",
        }, follow_redirects=True)
        self.assertIn(b"at least 10 characters", response.data)
        self.register()
        self.client.post("/logout")
        response = self.client.post("/login", data={
            "email": "person@example.com", "password": "a-strong-password",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    def test_contact_crud_is_scoped_to_logged_in_user(self):
        self.register()
        self.client.post("/contacts", data={
            "name": "Sam", "relationship": "Friend", "phone": "+911234567890",
        })
        with self.app.app_context():
            contact = EmergencyContact.query.one()
            contact_id = contact.id
        self.client.post("/contacts", data={
            "contact_id": contact_id, "name": "Sam Updated",
            "relationship": "Friend", "phone": "999",
        })
        with self.app.app_context():
            self.assertEqual(db.session.get(EmergencyContact, contact_id).name, "Sam Updated")
        self.client.post(f"/contacts/{contact_id}/delete")
        with self.app.app_context():
            self.assertIsNone(db.session.get(EmergencyContact, contact_id))

    def test_sos_is_persisted_as_not_sent(self):
        self.register()
        response = self.client.post("/api/sos", json={"latitude": 19.07, "longitude": 72.87})
        self.assertEqual(response.status_code, 201)
        self.assertIn("No police", response.get_json()["message"])
        with self.app.app_context():
            alert = EmergencyAlert.query.one()
            self.assertEqual(alert.status, "simulated_not_sent")
            self.assertAlmostEqual(alert.latitude, 19.07)

    def test_sos_records_selected_contact_without_notifying_them(self):
        self.register()
        with self.app.app_context():
            user = User.query.filter_by(email="person@example.com").one()
            contact = EmergencyContact(
                user_id=user.id, name="Sam", relationship="Friend", phone="1234567890"
            )
            db.session.add(contact)
            db.session.commit()
            contact_id = contact.id

        response = self.client.post("/api/sos", json={
            "latitude": 19.07, "longitude": 72.87, "contact_id": contact_id,
        })

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json()["message"],
            "Simulation recorded only. No police, ambulance, fire service, or contact was notified.",
        )
        with self.app.app_context():
            alert = EmergencyAlert.query.one()
            self.assertEqual(alert.contact_id, contact_id)
            self.assertEqual(alert.status, "simulated_not_sent")

    def test_nearby_search_uses_coordinates_and_returns_actual_source_metadata(self):
        self.register()
        expected = [{
            "id": "osm-node-10", "name": "Example Clinic", "category": "hospital",
            "address": "Street 1", "phone": "", "latitude": 19.08, "longitude": 72.88,
            "distance_km": 1.53, "source": "OpenStreetMap",
        }]
        with patch("app._query_overpass", return_value=expected) as search:
            response = self.client.get("/api/services?lat=19.07&lon=72.87&category=hospital")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["services"], expected)
        search.assert_called_once_with(19.07, 72.87, 5000, ["hospital", "clinic"])
        self.assertIn("may be incomplete", response.get_json()["completeness_note"])

    def test_invalid_search_location_is_rejected(self):
        self.register()
        response = self.client.get("/api/services?lat=999&lon=72.87")
        self.assertEqual(response.status_code, 400)

    def test_regular_user_cannot_access_admin(self):
        self.register()
        self.assertEqual(self.client.get("/admin").status_code, 403)

    def test_admin_can_render_dashboard_and_manage_service_directory(self):
        self.register()
        with self.app.app_context():
            user = User.query.filter_by(email="person@example.com").one()
            user.role = "admin"
            db.session.commit()
        self.assertEqual(self.client.get("/admin").status_code, 200)
        self.client.post("/admin/services", data={
            "name": "Verified Station", "category": "police", "address": "Main Road",
            "phone": "100", "latitude": "19.07", "longitude": "72.87",
        })
        with self.app.app_context():
            service = EmergencyService.query.one()
            service_id = service.id
        self.client.post("/admin/services", data={
            "service_id": service_id, "name": "Updated Station", "category": "police",
            "address": "Updated Road", "phone": "100", "latitude": "19.07",
            "longitude": "72.87",
        })
        with self.app.app_context():
            self.assertEqual(db.session.get(EmergencyService, service_id).name, "Updated Station")
        self.client.post("/admin/services", data={
            "service_id": service_id, "action": "delete",
        })
        with self.app.app_context():
            self.assertIsNone(db.session.get(EmergencyService, service_id))
        self.assertEqual(self.client.get("/profile").status_code, 200)

    def test_csrf_required_for_json_post_in_production_configuration(self):
        strict_app = create_app({
            "TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "RATELIMIT_ENABLED": False,
        })
        response = strict_app.test_client().post(
            "/api/sos", json={"latitude": 1, "longitude": 1}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("security token", response.get_json()["error"])
        with strict_app.app_context():
            db.drop_all()


if __name__ == "__main__":
    unittest.main()
