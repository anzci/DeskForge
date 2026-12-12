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
from desktop_client import DesktopUnavailable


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
            "AUTH_LOG": Path(temp.name) / "auth.log",
            "SECRET_KEY": "test-only",
            "DATABASE_URL": self.dsn,
        }
        self.app = create_app(self.config)
        self.addCleanup(self.app.extensions["auth_log_handler"].close)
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
        app = create_app(self.config)
        self.addCleanup(app.extensions["auth_log_handler"].close)
        self.client = app.test_client()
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
        self.submit("/register")
        self.submit("/logout")
        self.submit("/login", password="wrong-secret")
        self.submit("/login")
        result = self.config["AUTH_LOG"].read_text(encoding="utf-8")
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
        self.assertIn("Запустить", self.client.get("/workspace").get_data(as_text=True))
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
            [{k: row[k] for k in ("username", "status")} for row in rows],
            [
                {"username": "admin", "status": "Нет отклика"},
                {"username": "student", "status": "Нет отклика"},
            ],
        )
        self.submit("/logout")
        self.assertEqual(self.client.get("/admin/desktops").status_code, 403)

    def test_admin_can_delete_account_and_revoke_its_sessions(self):
        from werkzeug.security import generate_password_hash

        from database import account_desktops, create_admin

        self.directory.mkdir()
        (self.directory / "student").write_text(generate_password_hash("old-password"))
        initialize(self.dsn, self.directory)
        self.submit("/login", "student", "old-password")
        student = self.client
        target = dict(account_desktops(self.dsn))["student"]
        url = f"/admin/accounts/{target}/delete"

        def token(client):
            return re.search(
                r'name="csrf" value="([^"]+)"',
                client.get("/workspace").get_data(as_text=True),
            ).group(1)

        self.assertEqual(
            student.post(url, data={"csrf": token(student)}).status_code, 403
        )
        create_admin(self.dsn, "test-secret")
        self.client = self.app.test_client()
        self.submit("/login", "admin", "test-secret")
        admin = dict(account_desktops(self.dsn))["admin"]
        data = {"csrf": token(self.client)}
        self.assertEqual(self.client.post(url).status_code, 400)
        self.assertEqual(
            self.client.post(f"/admin/accounts/{admin}/delete", data=data).status_code,
            409,
        )
        with (
            patch("app.Desktops.remove", side_effect=DesktopUnavailable),
            self.assertLogs(self.app.logger.name, level="ERROR"),
        ):
            self.assertEqual(self.client.post(url, data=data).status_code, 503)
        self.assertEqual(student.get("/workspace").status_code, 200)
        with patch("app.Desktops.remove") as remove:
            self.assertEqual(self.client.post(url, data=data).status_code, 204)
            remove.assert_called_once_with(target)
        self.assertEqual(student.get("/workspace").location, "/login")
        initialize(self.dsn, self.directory)
        self.assertNotIn("student", dict(account_desktops(self.dsn)))

    def test_workspace_metrics_belong_to_current_account(self):
        from database import account_desktops

        self.assertEqual(self.client.get("/help").status_code, 200)
        self.assertEqual(self.client.get("/status").status_code, 401)
        self.submit("/register")
        desk = dict(account_desktops(self.dsn))["nikita"]
        sample = {"status": "Работает", "metrics": {"cpu": 6.5, "memory": 50}}
        usage = {"used": 123, "total": 456}
        with (
            patch("app.Desktops.overview", return_value=sample) as overview,
            patch("app.Desktops.disk", return_value=usage) as disk,
        ):
            response = self.client.get("/status")
        self.assertEqual(response.get_json(), {**sample, "disk": usage})
        disk.assert_called_once_with(desk)
        overview.assert_called_once_with(desk)

    def test_stop_and_home_keep_user_logged_in(self):
        self.submit("/register")
        page = self.client.get("/workspace").get_data(as_text=True)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        response = self.client.post(
            "/workspace/start", data={"action": "stop", "csrf": csrf}
        )
        self.assertEqual(response.location, "/workspace")
        self.assertEqual(self.ensure.call_args.args[1:], ("nikita",))
        self.assertEqual(self.ensure.call_args.kwargs, {"stop": True})
        self.assertIn(
            "В личный кабинет", self.client.get("/home").get_data(as_text=True)
        )
        self.assertEqual(self.client.get("/workspace").status_code, 200)
