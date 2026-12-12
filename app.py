"""Локальный сайт DeskForge."""

import hmac
import logging
import os
import secrets
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, session, url_for

from accounts import FormError, authenticate, register


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("DESKFORGE_SECRET_KEY") or secrets.token_hex(32),
        ACCOUNTS_DIR=Path(app.instance_path) / "accounts",
        MAX_CONTENT_LENGTH=16 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    app.logger.setLevel(logging.INFO)
    directory = Path(app.config["ACCOUNTS_DIR"])

    @app.context_processor
    def tokens():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(32)
        return {"csrf": session["csrf"]}

    @app.before_request
    def check_token():
        if request.method == "POST":
            token = request.form.get("csrf", "")
            if not token or not hmac.compare_digest(
                token.encode(), session.get("csrf", "").encode()
            ):
                abort(400, "Форма устарела. Обновите страницу и повторите действие.")

    @app.get("/")
    def home():
        return render_template("home.html")

    @app.route("/register", methods=["GET", "POST"])
    @app.route("/login", methods=["GET", "POST"])
    def account():
        if session.get("user"):
            return redirect(url_for("workspace"))
        signup = request.path == "/register"
        username = request.form.get("username", "").strip()
        error = None
        if request.method == "POST":
            password = request.form.get("password", "")
            try:
                if signup:
                    register(directory, username, password)
                elif not authenticate(directory, username, password):
                    raise FormError(
                        "password",
                        "Имя или пароль не подошли. Проверьте их и попробуйте снова.",
                    )
            except FormError as exc:
                app.logger.warning(
                    "auth.%s rejected", "register" if signup else "login"
                )
                error = exc
            else:
                session.clear()
                session["user"] = username.lower()
                app.logger.info("auth.%s success", "register" if signup else "login")
                return redirect(url_for("workspace"), code=303)
        return render_template(
            "account.html", signup=signup, username=username, error=error
        ), 400 if error else 200

    @app.get("/workspace")
    def workspace():
        if not session.get("user"):
            return redirect("/login")
        return render_template("workspace.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("home"), code=303)

    return app
