"""Файловое хранилище аккаунтов для локального этапа без СУБД."""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from werkzeug.security import check_password_hash, generate_password_hash

LOGIN = re.compile(r"[a-zA-Z0-9_-]{3,32}")


class FormError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def register(directory: Path, username: str, password: str) -> str:
    if not LOGIN.fullmatch(username):
        raise FormError(
            "username",
            "Введите от 3 до 32 латинских букв, цифр, дефисов или подчёркиваний.",
        )
    if not 8 <= len(password) <= 128:
        raise FormError("password", "Введите пароль длиной от 8 до 128 символов.")
    login = username.lower()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Готовая запись появляется целиком. Одновременная регистрация не заменит её.
    with NamedTemporaryFile(mode="w", dir=directory, encoding="utf-8") as temp:
        temp.write(generate_password_hash(password))
        temp.flush()
        try:
            os.link(temp.name, directory / login)
        except FileExistsError:
            raise FormError(
                "username", "Это имя уже занято. Выберите другое."
            ) from None
    return login


def authenticate(directory: Path, username: str, password: str) -> bool:
    if not LOGIN.fullmatch(username) or not 1 <= len(password) <= 128:
        return False
    try:
        stored = (directory / username.lower()).read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    return check_password_hash(stored, password)
