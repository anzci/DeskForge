"""PostgreSQL и перенос аккаунтов первой версии."""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.conninfo import make_conninfo

from accounts import LOGIN

INSTANCE = Path(__file__).resolve().parent / "instance"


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
        if legacy.is_dir():
            for path in legacy.iterdir():
                if (
                    LOGIN.fullmatch(path.name)
                    and path.is_file()
                    and not path.is_symlink()
                ):
                    conn.execute(
                        "INSERT INTO accounts VALUES (%s, %s, %s) "
                        "ON CONFLICT (username) DO NOTHING",
                        (path.name.lower(), path.read_text(encoding="utf-8"), uuid4()),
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


if __name__ == "__main__":
    initialize(database_url(), INSTANCE / "accounts")
