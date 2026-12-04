"""SoilWatch – IoT soil-moisture monitoring and decision support (ICT308 Iteration 1)."""
import os
from pathlib import Path

from flask import Flask

from . import auth, db, routes
from .alerts import EmailSender


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SOILWATCH_SECRET_KEY", "dev-only-change-me"),
        DATABASE=os.environ.get("SOILWATCH_DB", str(Path(app.instance_path) / "soilwatch.db")),
        STALE_AFTER_MINUTES=int(os.environ.get("SOILWATCH_STALE_MINUTES", 45)),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    app.config.setdefault("EMAIL_SENDER", EmailSender(
        smtp_host=os.environ.get("SOILWATCH_SMTP_HOST"),
        smtp_port=int(os.environ.get("SOILWATCH_SMTP_PORT", 587)),
        username=os.environ.get("SOILWATCH_SMTP_USER"),
        password=os.environ.get("SOILWATCH_SMTP_PASSWORD"),
        outbox=str(Path(app.instance_path) / "outbox.jsonl"),
    ))

    app.teardown_appcontext(db.close_db)
    app.register_blueprint(auth.bp)
    app.register_blueprint(routes.bp)

    with app.app_context():
        db.init_schema(db.get_db())
    return app
