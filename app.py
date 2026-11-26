# Fetch 'Em All: the Flask app for our Pokédex + team builder!
# Run with: flask --app app run --debug --port 5001

import os

import pymysql
from dotenv import load_dotenv
from flask import Flask, abort, render_template, request

load_dotenv()  # pulls the DB settings + SECRET_KEY out of .env

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]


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


# An empty search shows everything, otherwise we match part of the name (or the exact
# Pokédex number if it's all digits)
SEARCH_SQL = """
    SELECT p.pokedex_number, p.name, p.base_stat_total,
           GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/') AS types
    FROM pokemon p
    JOIN pokemon_type pt ON pt.pokedex_number = p.pokedex_number
    WHERE %s = '' OR p.name LIKE %s OR p.pokedex_number = %s
    GROUP BY p.pokedex_number, p.name, p.base_stat_total
    ORDER BY p.pokedex_number
"""


@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    # isdecimal() over isdigit() since int() chokes on any chars like "²". Text searches get None
    # here, and = NULL never matches so they skip the number check.
    number = int(q) if q.isdecimal() else None

    with get_db() as conn, conn.cursor() as cur:
        cur.execute(SEARCH_SQL, (q, f"%{q}%", number))
        pokemon = cur.fetchall()

    return render_template("index.html", pokemon=pokemon, q=q)


# Types come from a subquery (the same "Fire/Flying" string as the search), so p.* doesn't
# need a GROUP BY
POKEMON_SQL = """
    SELECT p.*, gen.region,
           (SELECT GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/')
            FROM pokemon_type pt WHERE pt.pokedex_number = p.pokedex_number) AS types
    FROM pokemon p
    JOIN generation gen ON gen.gen_number = p.gen_number
    WHERE p.pokedex_number = %s
"""

# FALSE sorts before TRUE, so the hidden ability ends up last
ABILITIES_SQL = """
    SELECT a.ability_name, a.description, pa.is_hidden
    FROM pokemon_ability pa
    JOIN ability a ON a.ability_name = pa.ability_name
    WHERE pa.pokedex_number = %s
    ORDER BY pa.is_hidden, a.ability_name
"""

# Walks up to the first form, then back down each branch from there, so Jolteon's page shows
# Eevee and its other evolutions too. stage is 0 for the first form. The CASTs are there
# because MySQL types a recursive CTE's columns from its first SELECT, where method and
# min_level are still NULL.
EVOLUTION_SQL = """
    WITH RECURSIVE up AS (
        SELECT %s AS pokedex_number
        UNION ALL
        SELECT e.from_pokedex FROM evolution e JOIN up ON e.to_pokedex = up.pokedex_number
    ),
    chain AS (
        SELECT pokedex_number, 0 AS stage,
               CAST(NULL AS CHAR(40)) AS method, CAST(NULL AS UNSIGNED) AS min_level
        FROM up WHERE pokedex_number NOT IN (SELECT to_pokedex FROM evolution)
        UNION ALL
        SELECT e.to_pokedex, c.stage + 1, e.method, e.min_level
        FROM evolution e JOIN chain c ON e.from_pokedex = c.pokedex_number
    )
    SELECT c.pokedex_number, c.stage, c.method, c.min_level, p.name
    FROM chain c JOIN pokemon p ON p.pokedex_number = c.pokedex_number
    ORDER BY c.stage, c.pokedex_number
"""


@app.route("/pokemon/<int:pokedex_number>")
def pokemon_page(pokedex_number):
    with get_db() as conn, conn.cursor() as cur:
        cur.execute(POKEMON_SQL, (pokedex_number,))
        p = cur.fetchone()
        if p is None:
            abort(404)

        cur.execute(ABILITIES_SQL, (pokedex_number,))
        abilities = cur.fetchall()
        cur.execute(EVOLUTION_SQL, (pokedex_number,))
        chain = cur.fetchall()

    return render_template("pokemon.html", p=p, abilities=abilities, chain=chain)
