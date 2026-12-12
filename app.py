"""DeskForge, личный рабочий стол Alpine Linux в браузере."""

from flask import Flask


def create_app():
    app = Flask(__name__)

    @app.get("/")
    def home():
        return "DeskForge — личный рабочий стол Alpine Linux в браузере."

    return app
