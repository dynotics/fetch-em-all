"""Database connection helpers. One connection per request, stored on flask.g."""
import os

import pymysql
from flask import g

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "fetch_em_all"),
}


def get_db():
    if "db" not in g:
        g.db = pymysql.connect(
            **DB_CONFIG,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
        )
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    """Run a SELECT with a prepared (parameterized) statement and return dict rows."""
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=(), commit=True):
    """Run an INSERT/UPDATE/DELETE. Returns lastrowid."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute(sql, args)
        last_id = cur.lastrowid
    if commit:
        db.commit()
    return last_id
