"""Локальный сайт DeskForge."""

import hmac
import logging
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from urllib.parse import urlsplit

from flask import (
    Flask,
    abort,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_sock import Sock
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    Summary,
    generate_latest,
)

from accounts import FormError, authenticate, register
from database import (
    INSTANCE,
    account_desktops,
    database_url,
    delete_account,
    desktop_for_session,
    end_session,
    is_admin,
    new_session,
)
from desktop_client import Desktops, DesktopUnavailable


def secret_key():
    if key := os.environ.get("DESKFORGE_SECRET_KEY"):
        return key
    INSTANCE.mkdir(mode=0o700, exist_ok=True)
    path = INSTANCE / "session.key"
    if not path.exists():
        with NamedTemporaryFile(dir=INSTANCE) as tmp:
            tmp.write(secrets.token_bytes(32))
            tmp.flush()
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                pass
    return path.read_bytes()


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE_URL=database_url(),
        AUTH_LOG=INSTANCE / "auth.log",
        DESKTOP_SOCKET=os.environ.get("DESKFORGE_DESKTOP_SOCKET")
        or Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
        / "deskforge/desktop.sock",
        NOVNC_DIR=os.environ.get("DESKFORGE_NOVNC_DIR") or INSTANCE / "novnc",
        SOCK_SERVER_OPTIONS={"subprotocols": ["binary"], "max_message_size": 2**20},
        MAX_CONTENT_LENGTH=16 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    app.logger.setLevel(logging.INFO)
    log_path = Path(app.config["AUTH_LOG"])
    log_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Each app instance owns its handler, including apps with separate test logs.
    auth_log = logging.Logger("deskforge.auth", logging.INFO)  # noqa: LOG001
    auth_log.propagate = False
    handler = RotatingFileHandler(
        log_path, maxBytes=50 * 1024**2, backupCount=1, encoding="utf-8", delay=True
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    auth_log.addHandler(handler)
    app.extensions["auth_log_handler"] = handler
    registry = CollectorRegistry()
    labels = ("method", "path")
    requests = Counter(
        "http_requests_total", "Requests", (*labels, "status"),
        registry=registry,
    )
    last = Gauge("http_response_time_seconds", "Last response",
                 labels, registry=registry)
    duration = Summary("http_request_duration_seconds", "Duration",
                       labels, registry=registry)
    histogram = Histogram(
        "http_response_time_histogram_seconds", "Response time",
        labels, buckets=(0.01, 0.05, 0.1, 0.5, 1, 2, 5),
        registry=registry,
    )

    @app.before_request
    def start_timer():
        g.started = perf_counter()

    @app.after_request
    def record_metrics(response):
        if request.path != "/metrics":
            path = request.url_rule.rule if request.url_rule else "404"
            key = (request.method, path)
            elapsed = perf_counter() - g.started
            requests.labels(*key, str(response.status_code)).inc()
            last.labels(*key).set(elapsed)
            duration.labels(*key).observe(elapsed)
            histogram.labels(*key).observe(elapsed)
            if path == "/help":
                auth_log.info("help.open status=%s", response.status_code)
        return response

    @app.get("/metrics")
    def metrics():
        return generate_latest(registry), 200, {
            "Content-Type": CONTENT_TYPE_LATEST
        }
    if not app.secret_key:
        app.secret_key = secret_key()
    dsn = app.config["DATABASE_URL"]
    desktops = Desktops(dsn, app.config["DESKTOP_SOCKET"])
    sock = Sock(app)

    def prepare(restart=False):
        try:
            desktops.ensure(session["user"], restart=restart)
        except DesktopUnavailable:
            app.logger.exception("desktop.start failed")
            session["desktop_error"] = True
        else:
            session.pop("desktop_error", None)

    @app.before_request
    def check_session():
        if session.get("user") and not desktop_for_session(dsn, session.get("sid")):
            session.clear()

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
        if session.get("user"):
            return redirect(url_for("landing"))
        return redirect("/login")

    @app.get("/home")
    def landing():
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
                    register(dsn, username, password)
                elif not authenticate(dsn, username, password):
                    raise FormError(
                        "password",
                        "Имя или пароль не подошли. Проверьте их и попробуйте снова.",
                    )
            except FormError as exc:
                auth_log.warning("auth.%s rejected", "register" if signup else "login")
                error = exc
            else:
                session.clear()
                session["user"] = username.lower()
                session["sid"] = new_session(dsn, session["user"])
                if signup:
                    prepare()
                auth_log.info("auth.%s success", "register" if signup else "login")
                return redirect(url_for("workspace"), code=303)
        return render_template(
            "account.html", signup=signup, username=username, error=error
        ), 400 if error else 200

    @app.get("/help")
    def help_page():
        return render_template("help.html")

    @app.get("/workspace")
    def workspace():
        if not session.get("user"):
            return redirect("/login")
        admin = is_admin(dsn, session["user"])
        return render_template(
            "workspace.html",
            admin=admin,
            account_count=len(account_desktops(dsn)) if admin else 0,
            action_error=session.pop("desktop_action_error", None),
        )

    @app.get("/status")
    def status():
        if not session.get("user"):
            abort(401)
        desk_id = desktop_for_session(dsn, session["sid"])
        return {
            **desktops.overview(desk_id),
            "disk": desktops.disk(desk_id),
        }, {"Cache-Control": "no-store"}

    @app.get("/admin/desktops")
    def admin_desktops():
        if not session.get("user") or not is_admin(dsn, session["user"]):
            abort(403)
        accounts = account_desktops(dsn)
        with ThreadPoolExecutor(max_workers=4) as pool:
            states = pool.map(desktops.overview, [desk for _, desk in accounts])
            rows = [
                {"username": name, "desktop_id": str(desk), **state}
                for (name, desk), state in zip(accounts, states)
            ]
        return {"accounts": rows}, {"Cache-Control": "no-store"}

    @app.post("/admin/accounts/<uuid:desktop_id>/delete")
    def admin_delete_account(desktop_id):
        if not session.get("user") or not is_admin(dsn, session["user"]):
            abort(403)
        try:
            if not delete_account(dsn, desktop_id, desktops.remove):
                abort(409)
        except DesktopUnavailable:
            app.logger.exception("desktop.delete failed")
            abort(503)
        return "", 204

    @app.get("/session")
    def viewer():
        if not session.get("user"):
            return redirect("/login")
        return render_template("viewer.html")

    @app.post("/workspace/start")
    def start():
        if not session.get("user"):
            return redirect("/login")
        action = request.form.get("action")
        if action == "stop":
            try:
                desktops.ensure(session["user"], stop=True)
            except DesktopUnavailable:
                app.logger.exception("desktop.stop failed")
                session["desktop_action_error"] = "Не удалось остановить рабочий стол."
        else:
            prepare(action == "restart")
        return redirect(url_for("workspace"), code=303)

    @app.get("/desktop/<path:asset>")
    def desktop_asset(asset):
        if not session.get("user"):
            return redirect("/login")
        return send_from_directory(Path(app.config["NOVNC_DIR"]), asset)

    @sock.route("/desktop/socket")
    def desktop_socket(ws):
        origin = urlsplit(request.headers.get("Origin", ""))
        if (origin.scheme, origin.netloc) != (request.scheme, request.host):
            ws.close(reason=1008)
            return
        sid = session.get("sid")
        desk_id = desktop_for_session(dsn, sid)
        if not desk_id:
            ws.close(reason=1008)
            return
        desktops.bridge(desk_id, ws, lambda: desktop_for_session(dsn, sid) == desk_id)

    @app.post("/logout")
    def logout():
        sid = session.get("sid")
        end_session(dsn, sid)
        session.clear()
        if sid:
            auth_log.info("auth.logout success")
        return redirect(url_for("home"), code=303)

    return app
