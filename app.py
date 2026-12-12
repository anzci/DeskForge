"""DeskForge, личный рабочий стол Alpine Linux в браузере."""

from flask import Flask, render_template


def create_app():
    app = Flask(__name__)

    @app.get("/")
    def home():
        return render_template("home.html")

    return app
