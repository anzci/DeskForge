import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from werkzeug.security import check_password_hash

from app import create_app
from database import database_url, initialize
from desktops import DesktopUnavailable


class DeskForgeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "accounts"
        self.schema = "test_" + uuid4().hex

        def schema_op(statement):
            with psycopg.connect(database_url()) as conn:
                conn.execute(sql.SQL(statement).format(sql.Identifier(self.schema)))

        schema_op("CREATE SCHEMA {}")
        self.addCleanup(schema_op, "DROP SCHEMA {} CASCADE")
        self.dsn = make_conninfo(
            database_url(), options=f"-c search_path={self.schema}"
        )
        initialize(self.dsn, self.directory)
        manager = patch("app.Desktops.ensure", autospec=True)
        self.ensure = manager.start()
        self.addCleanup(manager.stop)
        self.config = {
            "TESTING": True,
            "SECRET_KEY": "test-only",
            "DATABASE_URL": self.dsn,
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def submit(self, path, name="nikita", password="alpine-desk"):
        html = self.client.get(path if path != "/logout" else "/workspace").get_data(
            as_text=True
        )
        csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
        return self.client.post(
            path, data={"csrf": csrf, "username": name, "password": password}
        )

    def test_home_and_private_workspace(self):
        self.assertEqual(self.client.get("/").location, "/login")
        self.assertIn("Нет аккаунта?", self.client.get("/login").get_data(as_text=True))
        self.assertEqual(self.client.get("/workspace").location, "/login")

    def test_registration_and_new_session(self):
        self.assertEqual(self.submit("/register").location, "/workspace")
        self.assertIn("nikita", self.client.get("/workspace").get_data(as_text=True))
        self.ensure.assert_called_once()
        with psycopg.connect(self.dsn) as conn:
            (stored,) = conn.execute(
                "SELECT password_hash FROM accounts WHERE username='nikita'"
            ).fetchone()
        self.assertNotIn("alpine-desk", stored)
        self.assertTrue(check_password_hash(stored, "alpine-desk"))
        self.assertEqual(self.submit("/logout").location, "/")
        self.assertEqual(self.client.get("/workspace").location, "/login")
        self.client = create_app(self.config).test_client()
        self.assertEqual(self.submit("/login", name="Nikita").location, "/workspace")

    def test_duplicate_and_wrong_password(self):
        self.submit("/register")
        self.submit("/logout")
        self.assertEqual(
            self.submit("/register", "NIKITA", "another-pass").status_code, 400
        )
        self.assertEqual(
            self.submit("/login", password="another-pass").status_code, 400
        )
        self.assertEqual(self.client.get("/workspace").location, "/login")

    def test_invalid_registration(self):
        for name, password in [("a/b", "long-password"), ("valid", "short")]:
            with self.subTest(name=name):
                self.assertEqual(
                    self.submit("/register", name, password).status_code, 400
                )
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(
                conn.execute("SELECT count(*) FROM accounts").fetchone(), (0,)
            )
        self.ensure.assert_not_called()

    def test_missing_form_token(self):
        self.assertEqual(self.client.post("/register").status_code, 400)

    def test_login_logs_outcome_without_credentials(self):
        with self.assertLogs(self.app.logger.name, level="INFO") as logs:
            self.submit("/register")
            self.submit("/logout")
            self.submit("/login", password="wrong-secret")
            self.submit("/login")
        result = "\n".join(logs.output)
        for event in (
            "auth.register success",
            "auth.login rejected",
            "auth.login success",
            "auth.logout success",
        ):
            self.assertIn(event, result)
        for private in ("nikita", "wrong-secret", "alpine-desk"):
            self.assertNotIn(private, result)

    def test_retry_after_engine_failure(self):
        self.ensure.side_effect = DesktopUnavailable("offline")
        with self.assertLogs(self.app.logger.name, level="ERROR"):
            self.submit("/register")
        self.assertIn(
            "Повторить запуск", self.client.get("/workspace").get_data(as_text=True)
        )
        self.ensure.side_effect = None
        page = self.client.get("/workspace").get_data(as_text=True)
        token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        response = self.client.post(
            "/workspace/start", data={"csrf": token}, follow_redirects=True
        )
        self.assertIn("Открыть рабочий стол", response.get_data(as_text=True))

    def test_migrate_old_account_twice(self):
        from werkzeug.security import generate_password_hash

        self.directory.mkdir()
        (self.directory / "old").write_text(generate_password_hash("old-password"))
        initialize(self.dsn, self.directory)
        initialize(self.dsn, self.directory)
        self.assertEqual(
            self.submit("/login", "old", "old-password").location, "/workspace"
        )

    def test_only_admin_sees_users_and_live_status(self):
        from database import create_admin

        self.assertEqual(self.client.get("/admin/desktops").status_code, 403)
        self.assertEqual(self.submit("/register", "Admin").status_code, 400)
        self.submit("/register", "student")
        self.assertEqual(self.client.get("/admin/desktops").status_code, 403)
        self.assertNotIn("Эскиз", self.client.get("/workspace").get_data(as_text=True))
        self.submit("/logout")
        create_admin(self.dsn, "test-secret")
        self.submit("/login", "admin", "test-secret")
        with patch("app.Desktops.status", return_value="Нет отклика") as probe:
            rows = self.client.get("/admin/desktops").get_json()["accounts"]
        self.assertEqual(probe.call_count, 2)
        self.assertEqual(
            rows,
            [
                {"username": "admin", "status": "Нет отклика"},
                {"username": "student", "status": "Нет отклика"},
            ],
        )
        self.submit("/logout")
        self.assertEqual(self.client.get("/admin/desktops").status_code, 403)
