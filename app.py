"""Fetch 'Em All — application entry point. Run with:  python app.py"""
import os

from flask import Flask, render_template

from db import close_db, query
from auth import bp as auth_bp
from pokedex import bp as pokedex_bp
from teams import bp as teams_bp


def create_app():
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")
    app.teardown_appcontext(close_db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(pokedex_bp)
    app.register_blueprint(teams_bp)

    @app.route("/")
    def home():
        counts = query(
            """SELECT (SELECT COUNT(*) FROM Pokemon) AS pokemon,
                      (SELECT COUNT(*) FROM Users)   AS users,
                      (SELECT COUNT(*) FROM Teams WHERE is_public) AS public_teams""",
            one=True,
        )
        recent = query(
            """SELECT t.team_id, t.team_name, u.username, t.created_at
               FROM Teams t JOIN Users u ON u.user_id = t.owner_id
               WHERE t.is_public
               ORDER BY t.created_at DESC, t.team_id DESC
               LIMIT 5"""
        )
        return render_template("home.html", counts=counts, recent=recent)

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", message="Page not found."), 404

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("error.html", message="You don't have access to that."), 403

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
