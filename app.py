# Fetch 'Em All: the Flask app for our Pokédex + team builder!
# Run with: flask --app app run --debug --port 5001

import math
import os

import pymysql
from dotenv import load_dotenv
from flask import Flask, abort, flash, g, redirect, render_template, request, url_for

from auth import auth_bp, login_required
from db import get_db
from teams import MAX_SLOTS, NICKNAME_MAX, teams_bp

load_dotenv()  # pulls the DB settings + SECRET_KEY out of .env

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
app.register_blueprint(auth_bp)  # Ryan's register, log in + log out pages from auth.py
app.register_blueprint(teams_bp)  # Hevin's team page + team editing from teams.py


# An empty search shows everything, otherwise we match part of the name (or the exact
# Pokédex number if it's all digits)
# A blank filter gets skipped. The type filter goes through EXISTS instead of filtering pt,
# or a dual type would lose its other type from the GROUP_CONCAT.
SEARCH_SQL = """
    SELECT p.pokedex_number, p.name, p.base_stat_total,
           GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/') AS types
    FROM pokemon p
    JOIN pokemon_type pt ON pt.pokedex_number = p.pokedex_number
    WHERE (%s = '' OR p.name LIKE %s OR p.pokedex_number = %s)
      AND (%s = '' OR EXISTS (SELECT 1 FROM pokemon_type x
                              WHERE x.pokedex_number = p.pokedex_number AND x.type_name = %s))
      AND (%s IS NULL OR p.gen_number = %s)
      AND (%s IS NULL OR p.base_stat_total >= %s)
    GROUP BY p.pokedex_number, p.name, p.base_stat_total
    ORDER BY p.pokedex_number
"""

# How many Pokémon the search matches in all, which sets how many pages there are. Counting the
# search's own rows keeps the total in step with what the pages show.
COUNT_SQL = "SELECT COUNT(*) AS total FROM (" + SEARCH_SQL + ") AS matches"

# Just one page of the search. OFFSET skips the pages before it.
PAGE_SQL = SEARCH_SQL + "LIMIT %s OFFSET %s"

# Sizes for the "Showing [20] Pokémon per page" picker. The first one's the default.
PER_PAGE_OPTIONS = (20, 40, 60)

# The logged-in trainer's teams for their home page and the Add To Team form on Pokémon pages.
# Size is a LEFT JOIN count like Part 2 query 2, and the rating comes from the team_rating view
# (out of 100, capped at 99).
TEAMS_SQL = """
    SELECT t.team_name, t.created_date, COUNT(tm.slot) AS size, r.rating
    FROM team t
    JOIN team_rating r ON r.username = t.username AND r.team_name = t.team_name
    LEFT JOIN team_member tm ON tm.username = t.username AND tm.team_name = t.team_name
    WHERE t.username = %s
    GROUP BY t.team_name, t.created_date, r.rating
    ORDER BY t.team_name
"""


# The page links under the grid: the first and last pages plus the ones next to the current page,
# with None marking a gap (shown as "...")
def page_numbers(page, last):
    shown = sorted(n for n in {1, page - 1, page, page + 1, last} if 1 <= n <= last)
    links = []
    for n in shown:
        if links and n - links[-1] == 2:
            links.append(n - 1)  # no point hiding a single page behind "..."
        elif links and n - links[-1] > 2:
            links.append(None)
        links.append(n)
    return links


@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    # isdecimal() over isdigit() since int() chokes on any chars like "²". Text searches get None
    # here, and = NULL never matches so they skip the number check.
    # Capped at 5 digits since that covers every Pokédex number, and int() errors out on
    # strings past 4300 digits
    number = int(q) if q.isdecimal() and len(q) <= 5 else None
    type_name = request.args.get("type", "")
    gen = request.args.get("gen", "")
    min_bst = request.args.get("min_bst", "").strip()
    # Our own links set these, so a bad value (from a hand-edited URL) quietly falls back instead
    # of flashing. type=int hands back the default whenever int() fails.
    page = max(request.args.get("page", 1, type=int), 1)
    per = request.args.get("per", PER_PAGE_OPTIONS[0], type=int)
    if per not in PER_PAGE_OPTIONS:
        per = PER_PAGE_OPTIONS[0]

    with get_db() as conn, conn.cursor() as cur:
        # The dropdown lists double as the valid values, so a hand-edited URL can't filter on a
        # type or generation that doesn't exist
        cur.execute("SELECT type_name FROM type ORDER BY type_name")
        types = [row["type_name"] for row in cur.fetchall()]
        cur.execute("SELECT gen_number, region FROM generation ORDER BY gen_number")
        gens = cur.fetchall()

        if type_name and type_name not in types:
            flash("That type doesn't exist.")
            type_name = ""
        gen_number = int(gen) if gen.isdecimal() and len(gen) <= 3 else None
        if gen and gen_number not in [row["gen_number"] for row in gens]:
            flash("That generation doesn't exist.")
            gen_number = None
        # 4 digits is plenty since a base stat total tops out at 1530 (6 stats x 255)
        bst = int(min_bst) if min_bst.isdecimal() and len(min_bst) <= 4 else None
        if min_bst and bst is None:
            flash("Minimum base stat total has to be a whole number.")
            min_bst = ""

        filters = (q, f"%{q}%", number, type_name, type_name, gen_number, gen_number, bst, bst)
        cur.execute(COUNT_SQL, filters)
        total = cur.fetchone()["total"]
        # A page past the end (an old link, or a search with fewer results) shows the last page
        last_page = max(1, math.ceil(total / per))
        page = min(page, last_page)
        cur.execute(PAGE_SQL, filters + (per, (page - 1) * per))
        pokemon = cur.fetchall()

        # Guests and trainers get separate home pages (the spec wants one per kind of user), and
        # a trainer's has their teams above the search
        teams = []
        if g.user:
            cur.execute(TEAMS_SQL, (g.user["username"],))
            teams = cur.fetchall()

    # The search + filters in use, so the page links and per-page picker carry them over (blank
    # ones are left out to keep the URLs short)
    args = {name: value for name, value in [("q", q), ("type", type_name), ("gen", gen_number),
                                            ("min_bst", min_bst)] if value}
    if per != PER_PAGE_OPTIONS[0]:
        args["per"] = per

    template = "home.html" if g.user else "index.html"
    return render_template(template, teams=teams, pokemon=pokemon, q=q, types=types, gens=gens,
                           type_name=type_name, gen_number=gen_number, min_bst=min_bst,
                           total=total, page=page, last_page=last_page,
                           page_links=page_numbers(page, last_page), per=per,
                           per_options=PER_PAGE_OPTIONS, args=args)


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

# The pokemon_defense view already multiplies both types together for dual types. 1x gets
# left out since most types are neutral.
DEFENSE_SQL = """
    SELECT attacking_type, multiplier
    FROM pokemon_defense
    WHERE pokedex_number = %s AND multiplier <> 1
    ORDER BY multiplier DESC, attacking_type
"""

# Types the Pokémon's own types hit for 2x (DISTINCT since both halves of a dual type can hit
# the same one)
OFFENSE_SQL = """
    SELECT DISTINCT e.defending_type
    FROM pokemon_type pt
    JOIN effectiveness e ON e.attacking_type = pt.type_name
    WHERE pt.pokedex_number = %s AND e.multiplier = 2.0
    ORDER BY e.defending_type
"""

DAMAGE_ROWS = [("Takes 4× damage from", 4), ("Takes 2× damage from", 2),
               ("Takes ½× damage from", 0.5), ("Takes ¼× damage from", 0.25),
               ("Takes no damage from", 0)]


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
        cur.execute(DEFENSE_SQL, (pokedex_number,))
        defense = cur.fetchall()
        cur.execute(OFFENSE_SQL, (pokedex_number,))
        offense = [row["defending_type"] for row in cur.fetchall()]

        # A trainer's teams fill the Add To Team form (guests don't get one)
        teams = []
        if g.user:
            cur.execute(TEAMS_SQL, (g.user["username"],))
            teams = cur.fetchall()

    damage = [(label, [d["attacking_type"] for d in defense if float(d["multiplier"]) == m])
              for label, m in DAMAGE_ROWS]

    return render_template("pokemon.html", p=p, abilities=abilities, chain=chain,
                           damage=damage, offense=offense, teams=teams, max_slots=MAX_SLOTS,
                           nickname_max=NICKNAME_MAX)


TEAM_NAME_MAX = 50  # team.team_name VARCHAR(50)


def find_pokemon(cur, text):
    # Exact name or Pokédex number. The name column's collation ignores case + accents, so
    # "flabebe" still finds Flabébé.
    text = text.strip()
    number = int(text) if text.isdecimal() and len(text) <= 5 else None
    cur.execute("SELECT pokedex_number, name FROM pokemon WHERE name = %s OR pokedex_number = %s",
                (text, number))
    return cur.fetchone()


@app.route("/teams/new", methods=["POST"])
@login_required
def create_team():
    team_name = request.form.get("team_name", "").strip()
    if not team_name or len(team_name) > TEAM_NAME_MAX:
        flash(f"Team names have to be 1 to {TEAM_NAME_MAX} characters.")
        return redirect(url_for("index"))

    with get_db() as conn, conn.cursor() as cur:
        first = find_pokemon(cur, request.form.get("pokemon", ""))
        if first is None:
            flash("That Pokémon doesn't exist.")
            return redirect(url_for("index"))
        # The team + its first Pokémon go in as one transaction, so a team is never empty. Reusing
        # a name trips the (username, team_name) primary key, case-insensitively like the names.
        try:
            cur.execute("INSERT INTO team (username, team_name, created_date) "
                        "VALUES (%s, %s, CURDATE())", (g.user["username"], team_name))
            cur.execute("INSERT INTO team_member (username, team_name, slot, pokedex_number) "
                        "VALUES (%s, %s, 1, %s)",
                        (g.user["username"], team_name, first["pokedex_number"]))
            conn.commit()
        except pymysql.err.IntegrityError:
            conn.rollback()
            flash(f'You already have a team called "{team_name}".')
            return redirect(url_for("index"))

    flash(f'Created "{team_name}" with {first["name"]}.')
    return redirect(url_for("index"))


@app.route("/teams/delete", methods=["POST"])
@login_required
def delete_team():
    team_name = request.form.get("team_name", "")
    with get_db() as conn, conn.cursor() as cur:
        # The username comes from the session, so a trainer can only ever delete their own teams.
        # The members go with it (ON DELETE CASCADE on team_member).
        cur.execute("DELETE FROM team WHERE username = %s AND team_name = %s",
                    (g.user["username"], team_name))
        conn.commit()
        deleted = cur.rowcount
    flash(f'Deleted "{team_name}".' if deleted else "That team doesn't exist.")
    return redirect(url_for("index"))
