# DeskForge

Учебный проект по АЛВС. Идея сервиса — личный графический рабочий стол Alpine Linux, к которому можно подключиться из браузера.

## Локальный запуск

Из корня проекта на Fedora с Python 3.11 или новее:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app app run
```

Откройте http://127.0.0.1:5000. Для остановки нажмите Ctrl+C.
