"""Login, sessions and role/site-based access control (FR7, basic version)."""
from functools import wraps
import sqlite3
import secrets

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from .db import get_db

bp = Blueprint("auth", __name__)


@bp.before_app_request
def load_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT * FROM user WHERE user_id = ? AND is_active = 1", (user_id,)
        ).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def user_site_ids(user) -> list[int]:
    """Sites a user may see. Admins see all sites; growers only linked sites."""
    db = get_db()
    if user["role"] == "admin":
        rows = db.execute("SELECT site_id FROM site").fetchall()
    else:
        rows = db.execute("SELECT site_id FROM user_site WHERE user_id = ?",
                          (user["user_id"],)).fetchall()
    return [r["site_id"] for r in rows]


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM user WHERE email = ? AND is_active = 1", (email,)
        ).fetchone()
        # Same message for unknown email and wrong password (no account enumeration).
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Email or password is incorrect.")
            return render_template("login.html", email=email), 401
        session.clear()
        session["user_id"] = user["user_id"]
        target = request.args.get("next", "")
        if not target.startswith("/") or target.startswith("//"):
            target = url_for("main.dashboard")
        return redirect(target)
    return render_template("login.html", email="")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
