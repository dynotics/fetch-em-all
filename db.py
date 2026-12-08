# get_db() lives here instead of app.py so seed.py can use it without importing the whole
# Flask app

import os

import pymysql


def get_db():
    # Fresh connection for each request where DictCursor hands rows back as dicts, so templates
    # can use p.name
    # Autocommit's off, so remember conn.commit() after any INSERT, UPDATE or DELETE. Which is
    # also what lets a new team and its first Pokémon go in together as one transaction
    # (teams can't be empty).
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        database=os.environ.get("DB_NAME", "pokedex"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
