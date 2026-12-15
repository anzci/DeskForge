# DeskForge

Личный рабочий стол Alpine Linux в браузере. При регистрации DeskForge запускает для пользователя отдельный контейнер с Xfce, терминалом, файловым менеджером Thunar и редактором Mousepad. При следующем входе открывается тот же стол.

## Запуск на Fedora

Нужны Python 3.11+, PostgreSQL (утилиты `initdb`, `pg_ctl`, `psql`, `createdb`) и Podman от обычного пользователя с активным сеансом systemd. Установка на Fedora

```bash
sudo dnf install python3 postgresql-server postgresql podman passt e2fsprogs fuse3
./scripts/setup.sh
./scripts/run.sh
```

Откройте [DeskForge](http://127.0.0.1:5050), зарегистрируйтесь и нажмите **Открыть рабочий стол**. В меню Xfce доступны приложения. При первом запуске установка скачивает пакеты и собирает образ. Повторный запуск сайта выполняется через `./scripts/run.sh`. Чтобы открыть стол с другого компьютера, выполните там `ssh -N -L 5050:127.0.0.1:5050 USER@HOST`, указав ваш логин Fedora и адрес машины. Затем откройте тот же локальный адрес в браузере.

## Запуск и остановка служб на Fedora

После клонирования выполните `./scripts/setup.sh` из корня проекта. Скрипт
подготовит локальную PostgreSQL и установит сокет агента. Если хотите запускать
сайт в фоне через systemd, создайте службу портала один раз из корня проекта.

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/deskforge-portal.service <<EOF
[Unit]
Description=DeskForge Portal

[Service]
Type=exec
WorkingDirectory=$PWD
ExecStart="$PWD/scripts/run.sh"
KillMode=process
Restart=on-failure
EOF
systemctl --user daemon-reload
```

Запуск, проверка и остановка сайта выполняются без `sudo`.

```bash
systemctl --user start deskforge-portal
systemctl --user status deskforge-portal --no-pager
systemctl --user stop deskforge-portal
```

После запуска откройте [DeskForge](http://127.0.0.1:5050). Портал сам
запускает сокет агента, а systemd запускает агент при первом обращении.
Если сайт сейчас работает в терминале через `./scripts/run.sh`, сначала
завершите его через Ctrl+C.

Остановка портала закрывает доступ через сайт. Запущенные рабочие столы
продолжают работать. Чтобы освободить их ресурсы, сохраните файлы и нажмите
**Остановить** в кабинете каждого нужного рабочего стола перед остановкой портала.

### Мониторинг

Эти службы запускаются отдельно после установки и настройки мониторинга
по ЛР №10. Выполняйте команды для тех служб, которые у вас установлены.

```bash
sudo systemctl start grafana-server prometheus loki promtail node_exporter
systemctl is-active grafana-server prometheus loki promtail node_exporter
```

Если настроена пользовательская служба Podman Exporter, запускайте её без
`sudo`, чтобы она видела рабочие столы вашего пользователя.

```bash
systemctl --user start podman-exporter
systemctl --user is-active podman-exporter
```

Откройте [Grafana](http://127.0.0.1:3000) для просмотра графиков и логов.
Проверить сбор метрик можно в [Prometheus Targets](http://127.0.0.1:9090/targets).

Чтобы остановить мониторинг:

```bash
systemctl --user stop podman-exporter
sudo systemctl stop grafana-server prometheus loki promtail node_exporter
```

## Данные

PostgreSQL работает от текущего пользователя и по умолчанию хранит кластер в `instance/pgdata/`. Скрипт создаёт базу `deskforge`. Flask подключается через psycopg по Unix-сокету `instance/socket/`. В `accounts` лежат логин, солёный хеш пароля и UUID стола. В `web_sessions` хранятся сессии с датой окончания. При первом запуске скрипт импортирует существующие хеши из `instance/accounts/`; повторный запуск сохраняет записи в базе. Для подключения к своему PostgreSQL задайте `DATABASE_URL`.

Посмотреть привязку аккаунтов к столам из корня проекта:

```bash
psql -h "$PWD/instance/socket" -p 55432 -d deskforge \
  -c 'SELECT username, desktop_id FROM accounts ORDER BY username;'
```

Домашняя папка каждого пользователя хранится в отдельном образе ext4 размером 2 ГиБ в `instance/disks/`. Часть места занимает файловая система. При переходе со старой версии перезагрузите рабочий стол из кабинета. Скрипт перенесёт файлы из старого тома Podman при первом создании диска. Образ системы доступен только для чтения. Рабочий стол получает 1 CPU и 1024 МиБ ОЗУ без подкачки.

Сеть работает через pasta. Для HTTP и HTTPS в каждом столе работает Tinyproxy на 127.0.0.1:8118. Каждые три секунды он проверяет доступность прокси Happ на порту 10809 хоста. Пока Happ отвечает, запросы идут через него. Когда порт перестаёт отвечать, новые подключения идут напрямую через сеть Fedora. При переключении открытые соединения могут прерваться. Firefox ESR использует этот прокси через настройки образа. Dillo, curl и apk получают его из переменных `http_proxy` и `https_proxy`.

В меню Xfce доступны Firefox ESR, Dillo, AbiWord для документов, Gnumeric для таблиц и Atril для PDF. Также доступны терминал, файловый менеджер, редактор, архиватор, калькулятор и просмотрщик изображений. В новом терминале Bash команды `apk update` и `apk add tree` работают без sudo. Пакеты хранятся в `~/.local/apk` и занимают место на личном диске. Установочные скрипты отключены, поэтому приложения, которым нужны системные службы или запись в /etc, могут не работать. Для установки системных пакетов измените `desktop/Dockerfile`, задайте новый тег в `DESKFORGE_IMAGE` при сборке и запуске и перезагрузите стол из кабинета.

Браузер пользователя передаёт ввод и получает изображение через WebSocket. Flask проверяет сессию и передаёт поток службе Fedora, которая подключается к VNC стола через `podman exec`.

## Журнал авторизации

DeskForge пишет результаты регистрации, входа и выхода в `instance/auth.log`.
Логины и пароли в файл не попадают. При достижении 50 МиБ текущий файл
ротируется в `auth.log.1`. Хранится один архив.

```bash
tail -n 20 instance/auth.log
tail -F instance/auth.log
```

## Проверки

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
./scripts/db.sh
.venv/bin/ruff check .
.venv/bin/python -m unittest discover -s tests -v
```

Тесты создают временные схемы PostgreSQL. GitHub Actions запускает Ruff и те же тесты для push и pull request.

## Кабинет и администратор

В кабинете можно открыть стол на весь экран, проверить его состояние и перезагрузить сеанс. При перезагрузке приложения закрываются. Сохраните изменения в домашней папке. При обрыве связи браузер трижды пытается переподключиться.

Чтобы создать локального администратора на новой установке, выполните из корня проекта и задайте пароль в приглашении терминала:

```bash
.venv/bin/python -c 'from getpass import getpass; from database import create_admin, database_url; create_admin(database_url(), getpass("Пароль admin: "))'
```

Войдите под именем `admin`. Таблица в кабинете показывает логины и результат последней проверки. Каждые 30 секунд при открытой вкладке сервер проверяет состояние среды, процессы Xfce и получение фрагмента кадра по VNC внутри среды. Администратор получает только статус. Проверка не оценивает отзывчивость каждого открытого приложения.

## Подготовка к упаковке сайта

Flask обращается к PostgreSQL по `DATABASE_URL` и к службе рабочих столов
через Unix-сокет из `DESKFORGE_DESKTOP_SOCKET`. Служба `deskforge-agent` на Fedora
сама запускает Podman и подключает личные диски. Для её настройки используйте
`./scripts/install-agent.sh`. Этот шаг уже входит в `./scripts/setup.sh`.

Для будущей упаковки сайта передайте ему путь к файлам noVNC через
`DESKFORGE_NOVNC_DIR` и настройте постоянный ключ подписи сессий через
`DESKFORGE_SECRET_KEY` или файл `instance/session.key`. При переносе базы
сохраните исходные UUID рабочих столов. По ним служба находит контейнеры и
личные диски пользователей.
