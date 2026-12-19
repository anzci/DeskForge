"""PostgreSQL и перенос аккаунтов первой версии."""

import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.conninfo import make_conninfo
from werkzeug.security import check_password_hash, generate_password_hash

INSTANCE = Path(__file__).resolve().parent / "instance"
LOGIN = re.compile(r"[a-zA-Z0-9_-]{3,32}")


def database_url():
    return os.environ.get("DATABASE_URL") or make_conninfo(
        dbname="deskforge", host=str(INSTANCE / "socket"), port=55432
    )


def initialize(dsn, legacy):
    with psycopg.connect(dsn) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                username text PRIMARY KEY,
                password_hash text NOT NULL,
                desktop_id uuid UNIQUE NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS web_sessions (
                id uuid PRIMARY KEY,
                username text NOT NULL REFERENCES accounts(username) ON DELETE CASCADE,
                expires_at timestamptz NOT NULL DEFAULT now() + interval '7 days'
            )
        """)
        conn.execute(
            "ALTER TABLE accounts ADD COLUMN IF NOT EXISTS is_admin boolean NOT NULL DEFAULT false"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS deleted_accounts (username text PRIMARY KEY)
        """)
        if legacy.is_dir():
            conn.execute("LOCK TABLE accounts IN SHARE ROW EXCLUSIVE MODE")
            for path in legacy.iterdir():
                if (
                    LOGIN.fullmatch(path.name)
                    and path.is_file()
                    and not path.is_symlink()
                ):
                    conn.execute(
                        "INSERT INTO accounts (username,password_hash,desktop_id) "
                        "SELECT %s, %s, %s WHERE NOT EXISTS "
                        "(SELECT 1 FROM deleted_accounts WHERE username=%s) "
                        "ON CONFLICT (username) DO NOTHING",
                        (
                            path.name.lower(),
                            path.read_text(encoding="utf-8"),
                            uuid4(),
                            path.name.lower(),
                        ),
                    )


def new_session(dsn, username):
    sid = uuid4()
    with psycopg.connect(dsn) as conn:
        conn.execute("DELETE FROM web_sessions WHERE expires_at <= now()")
        conn.execute(
            "INSERT INTO web_sessions (id, username) VALUES (%s, %s)", (sid, username)
        )
    return str(sid)


def desktop_for_session(dsn, sid):
    if not sid:
        return None
    with psycopg.connect(dsn) as conn:
        row = conn.execute(
            "SELECT a.desktop_id FROM web_sessions s JOIN accounts a USING (username) "
            "WHERE s.id=%s AND s.expires_at > now()",
            (sid,),
        ).fetchone()
    return row[0] if row else None


def end_session(dsn, sid):
    with psycopg.connect(dsn) as conn:
        conn.execute("DELETE FROM web_sessions WHERE id=%s", (sid,))


def create_admin(dsn, password):
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "INSERT INTO accounts (username,password_hash,desktop_id,is_admin) "
            "VALUES ('admin',%s,%s,true) ON CONFLICT (username) DO NOTHING",
            (generate_password_hash(password), uuid4()),
        )
        if not conn.execute(
            "SELECT is_admin FROM accounts WHERE username='admin'"
        ).fetchone()[0]:
            raise ValueError("Имя admin уже занято обычным пользователем.")


def is_admin(dsn, username):
    with psycopg.connect(dsn) as conn:
        row = conn.execute(
            "SELECT is_admin FROM accounts WHERE username=%s", (username,)
        ).fetchone()
        return bool(row and row[0])


def account_desktops(dsn):
    with psycopg.connect(dsn) as conn:
        return conn.execute(
            "SELECT username,desktop_id FROM accounts ORDER BY username"
        ).fetchall()


def delete_account(dsn, desktop_id, remove_desktop):
    with psycopg.connect(dsn) as conn:
        removed = conn.execute(
            "DELETE FROM accounts WHERE desktop_id=%s AND NOT is_admin RETURNING username",
            (desktop_id,),
        ).fetchone()
        if removed is None:
            return False
        # The deleted row stays locked until cleanup completes. A failed
        # cleanup rolls back the account deletion and can be retried.
        conn.execute(
            "INSERT INTO deleted_accounts (username) VALUES (%s) ON CONFLICT DO NOTHING",
            removed,
        )
        remove_desktop(desktop_id)
        return True


class FormError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def register(dsn, username, password):
    if username.lower() == "admin":
        raise FormError("username", "Это имя зарезервировано.")
    if not LOGIN.fullmatch(username):
        raise FormError(
            "username",
            "Введите от 3 до 32 латинских букв, цифр, дефисов или подчёркиваний.",
        )
    if not 8 <= len(password) <= 128:
        raise FormError("password", "Введите пароль длиной от 8 до 128 символов.")
    with psycopg.connect(dsn) as conn:
        inserted = conn.execute(
            "INSERT INTO accounts (username, password_hash, desktop_id) VALUES (%s,%s,%s) "
            "ON CONFLICT (username) DO NOTHING RETURNING desktop_id",
            (username.lower(), generate_password_hash(password), uuid4()),
        ).fetchone()
        if not inserted:
            raise FormError("username", "Это имя уже занято. Выберите другое.")


def authenticate(dsn, username, password):
    if not LOGIN.fullmatch(username) or not 1 <= len(password) <= 128:
        return False
    with psycopg.connect(dsn) as conn:
        row = conn.execute(
            "SELECT password_hash FROM accounts WHERE username=%s", (username.lower(),)
        ).fetchone()
    return bool(row and check_password_hash(row[0], password))


if __name__ == "__main__":
    initialize(database_url(), INSTANCE / "accounts")
