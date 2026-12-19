import unittest

from app import create_app


class DeskForgeTest(unittest.TestCase):
    def setUp(self):
        app = create_app({"TESTING": True, "SECRET_KEY": "test-only"})
        self.client = app.test_client()

    def test_login_page(self):
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Войти в DeskForge", response.get_data(as_text=True))

    def test_guest_redirected_to_login(self):
        response = self.client.get("/workspace")
        self.assertEqual(response.location, "/login")

    def test_admin_access_denied(self):
        response = self.client.get("/admin/desktops")
        self.assertEqual(response.status_code, 403)
