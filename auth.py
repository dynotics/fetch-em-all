"""Minimal accounts: register, log in, log out, and the login_required decorator."""
from functools import wraps

import pymysql
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import execute, query

bp = Blueprint("auth", __name__)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not (3 <= len(username) <= 30) or not username.isalnum():
            flash("Username must be 3-30 letters or digits.")
        elif len(password) < 6:
            flash("Password must be at least 6 characters.")
        else:
            try:
                user_id = execute(
                    "INSERT INTO Users (username, password_hash) VALUES (%s, %s)",
                    (username, generate_password_hash(password)),
                )
            except pymysql.err.IntegrityError:
                flash("That username is taken.")
            else:
                session.clear()
                session["user_id"], session["username"] = user_id, username
                return redirect(url_for("teams.my_teams"))
    return render_template("auth.html", mode="register")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = query(
            "SELECT user_id, username, password_hash FROM Users WHERE username = %s",
            (request.form.get("username", "").strip(),),
            one=True,
        )
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"], session["username"] = user["user_id"], user["username"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("home"))
        flash("Wrong username or password.")
    return render_template("auth.html", mode="login")


@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))
