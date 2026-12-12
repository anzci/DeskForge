"""Регистрация и проверка паролей в PostgreSQL."""

import re
from uuid import uuid4

import psycopg
from werkzeug.security import check_password_hash, generate_password_hash

LOGIN = re.compile(r"[a-zA-Z0-9_-]{3,32}")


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
