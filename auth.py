# Accounts + permissions for Fetch 'Em All (Ryan Gao): register, log in + log out, plus the
# login_required and owner_required checks the team pages use

import os
from datetime import date
from functools import wraps

import pymysql
from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

auth_bp = Blueprint("auth", __name__)

USERNAME_MAX = 30     # trainer.username VARCHAR(30)
EMAIL_MAX = 255       # trainer.email VARCHAR(255)
PASSWORD_MIN = 8


def get_db():
    # One connection per request, kept on flask.g + closed after the request
    if "db" not in g:
        g.db = pymysql.connect(
            host=os.environ.get("DB_HOST", "localhost"),
            port=int(os.environ.get("DB_PORT", "3306")),
            user=os.environ.get("DB_USER", "root"),
            password=os.environ.get("DB_PASSWORD", ""),
            database=os.environ.get("DB_NAME", "pokedex"),
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
        )
    return g.db


@auth_bp.teardown_app_request
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@auth_bp.before_app_request
def load_logged_in_trainer():
    # Runs before every request and looks the trainer up again, so a deleted account or a stale
    # cookie doesn't stay logged in
    g.user = None
    username = session.get("username")
    if username is None:
        return
    with get_db().cursor() as cur:
        cur.execute(
            "SELECT username, email, join_date FROM trainer WHERE username = %s",
            (username,),
        )
        g.user = cur.fetchone()
    if g.user is None:
        session.clear()


def login_required(view):
    # Sends anyone who isn't logged in to the login page (checked on the server)
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            # Only a GET can be replayed after login: a form POST's URL is POST-only, so
            # following it back would be a 405
            if request.method != "GET":
                return redirect(url_for("auth.login"))
            target = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=target))
        return view(*args, **kwargs)
    return wrapped


def user_owns_team(owner, team_name):
    # True only if the team exists and belongs to the logged-in trainer
    if g.get("user") is None:
        return False
    with get_db().cursor() as cur:
        cur.execute(
            "SELECT username FROM team WHERE username = %s AND team_name = %s",
            (owner, team_name),
        )
        team = cur.fetchone()
    return team is not None and team["username"] == g.user["username"]


def owner_required(owner_arg="username", team_arg="team_name"):
    # Only the team's owner gets through: 404 if the team doesn't exist, 403 if it's someone
    # else's. owner_arg + team_arg are the URL variables that name the team.
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            owner = kwargs.get(owner_arg)
            team_name = kwargs.get(team_arg)
            with get_db().cursor() as cur:
                cur.execute(
                    "SELECT username FROM team WHERE username = %s AND team_name = %s",
                    (owner, team_name),
                )
                team = cur.fetchone()
            if team is None:
                abort(404)
            if team["username"] != g.user["username"]:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def _safe_next(target):
    # Only follows ?next= to a path on this site, never to another domain
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if g.get("user") is not None:
        return redirect("/")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        errors = []
        if not username or len(username) > USERNAME_MAX:
            errors.append(f"Username must be 1 to {USERNAME_MAX} characters.")
        if not email or len(email) > EMAIL_MAX or "@" not in email:
            errors.append("Enter a valid email address.")
        if len(password) < PASSWORD_MIN:
            errors.append(f"Password must be at least {PASSWORD_MIN} characters.")
        if password != confirm:
            errors.append("Passwords don't match.")

        if not errors:
            db = get_db()
            with db.cursor() as cur:
                cur.execute(
                    "SELECT username, email FROM trainer WHERE username = %s OR email = %s",
                    (username, email),
                )
                for row in cur.fetchall():
                    if row["username"] == username:
                        errors.append("That username is taken.")
                    if row["email"] == email:
                        errors.append("That email is already registered.")

            if not errors:
                try:
                    with db.cursor() as cur:
                        cur.execute(
                            "INSERT INTO trainer (username, email, password_hash, join_date) "
                            "VALUES (%s, %s, %s, %s)",
                            (username, email, generate_password_hash(password), date.today()),
                        )
                    db.commit()
                except pymysql.err.IntegrityError:
                    # Someone grabbed the name/email between the check and the insert
                    db.rollback()
                    errors.append("That username or email is already registered.")
                else:
                    flash("Account created. Please log in.")
                    return redirect(url_for("auth.login"))

        for e in errors:
            flash(e)
        return render_template("register.html", username=username, email=email), 400

    return render_template("register.html", username="", email="")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user") is not None:
        return redirect("/")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        with get_db().cursor() as cur:
            cur.execute(
                "SELECT username, password_hash FROM trainer WHERE username = %s",
                (username,),
            )
            trainer = cur.fetchone()

        ok = False
        if trainer is not None:
            try:
                ok = check_password_hash(trainer["password_hash"], password)
            except ValueError:
                ok = False   # not a werkzeug hash (e.g. the sample data's placeholders)

        # Same message for a wrong username or a wrong password
        if not ok:
            flash("Incorrect username or password.")
            return render_template("login.html", username=username), 401

        session.clear()                  # a fresh session, so an old one can't be reused
        session["username"] = trainer["username"]
        return redirect(_safe_next(request.args.get("next")))

    return render_template("login.html", username="")


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("auth.login"))
