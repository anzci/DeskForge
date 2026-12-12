# DeskForge

Личный рабочий стол Alpine Linux в браузере. При регистрации DeskForge запускает для пользователя отдельный контейнер с Xfce, терминалом, файловым менеджером Thunar и редактором Mousepad. При следующем входе открывается тот же стол.

## Запуск на Fedora

Нужны Python 3.11+, PostgreSQL (утилиты `initdb`, `pg_ctl`, `psql`, `createdb`) и доступ к Docker или Podman. Для установки зависимостей с Podman на Fedora:

```bash
sudo dnf install python3 postgresql-server postgresql podman
./scripts/setup.sh
./scripts/run.sh
```

Откройте [DeskForge](http://127.0.0.1:5050), зарегистрируйтесь и нажмите **Открыть рабочий стол**. В меню Xfce доступны приложения. При первом запуске установка скачивает пакеты и собирает образ. Повторный запуск сайта выполняется через `./scripts/run.sh`. Чтобы открыть стол с другого компьютера, выполните там `ssh -N -L 5050:127.0.0.1:5050 USER@HOST`, указав ваш логин Fedora и адрес машины. Затем откройте тот же локальный адрес в браузере.

## Данные

PostgreSQL работает от текущего пользователя и по умолчанию хранит кластер в `instance/pgdata/`. Скрипт создаёт базу `deskforge`. Flask подключается через psycopg по Unix-сокету `instance/socket/`. В `accounts` лежат логин, солёный хеш пароля и UUID стола. В `web_sessions` хранятся сессии с датой окончания. При первом запуске скрипт импортирует существующие хеши из `instance/accounts/`; повторный запуск сохраняет записи в базе. Для подключения к своему PostgreSQL задайте `DATABASE_URL`.

Посмотреть привязку аккаунтов к столам из корня проекта:

```bash
psql -h "$PWD/instance/socket" -p 55432 -d deskforge \
  -c 'SELECT username, desktop_id FROM accounts ORDER BY username;'
```

Файлы пользователя находятся в отдельном томе `deskforge-<UUID>-home`, смонтированном как `/home/deskforge`. Контейнер работает от обычного пользователя. Для него выделены до 1 CPU и 768 МиБ памяти. Сеть отключена. Браузер общается с Flask по WebSocket, а Flask подключает сеанс к VNC внутри контейнера владельца через `docker exec` или `podman exec`. При выходе с сайта сессия закрывается, файлы остаются в томе.

По умолчанию скрипты выбирают доступный Docker, затем Podman. Чтобы закрепить движок, используйте `export DESKFORGE_ENGINE=podman` или `docker` перед установкой и запуском. Тома принадлежат выбранному движку.

## Проверки

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
./scripts/db.sh
.venv/bin/ruff check .
.venv/bin/python -m unittest discover -s tests -v
```

Тесты создают временные схемы PostgreSQL. GitHub Actions запускает Ruff и те же тесты для push и pull request.
