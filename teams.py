# The team page (Hevin Amin): a trainer's team in slot order, every way to edit it, and its
# rating + weaknesses. It's its own blueprint so it stays out of the way of app.py.
#
# Every edit is one transaction: lock the team row (FOR UPDATE) first, make the change, then
# commit. If anything fails we roll back, so a team can never end up half-edited, and two edits
# to the same team (two tabs, a double click) wait for each other instead of racing for a slot.
# The username always comes from the session (g.user, set up by Ryan's auth.py), never from the
# form or URL, so a trainer can only ever see or change their own teams.

import pymysql
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import login_required
from db import get_db

teams_bp = Blueprint("teams", __name__)

MAX_SLOTS = 6       # team_member CHECK (slot BETWEEN 1 AND 6)
NICKNAME_MAX = 30   # team_member.nickname VARCHAR(30)


class EditError(Exception):
    # A change we turn down on purpose (full team, empty slot, ...). The message gets flashed.
    pass


# Part 2 query 3 with the trainer + team filled in from the request. The pokedex_number is
# there for the link to each Pokémon's page.
MEMBERS_SQL = """
    SELECT tm.slot, p.pokedex_number, p.name, tm.nickname,
           GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/') AS types,
           p.base_stat_total
    FROM team_member tm
    JOIN pokemon p       ON p.pokedex_number = tm.pokedex_number
    JOIN pokemon_type pt ON pt.pokedex_number = p.pokedex_number
    WHERE tm.username = %s AND tm.team_name = %s
    GROUP BY tm.slot, p.pokedex_number, p.name, tm.nickname, p.base_stat_total
    ORDER BY tm.slot
"""

# Part 2 query 5 for just this team: the four parts of the rating + the total
RATING_SQL = """
    SELECT stat_pts, defense_pts, offense_pts, variety_pts, rating
    FROM team_rating
    WHERE username = %s AND team_name = %s
"""

# Part 2 query 6: attacking types more of the team is weak to (2x or 4x) than resists
WEAKNESS_SQL = """
    SELECT d.attacking_type,
           SUM(d.multiplier > 1) AS members_weak,
           SUM(d.multiplier < 1) AS members_resist
    FROM team_member tm
    JOIN pokemon_defense d ON d.pokedex_number = tm.pokedex_number
    WHERE tm.username = %s AND tm.team_name = %s
    GROUP BY d.attacking_type
    HAVING SUM(d.multiplier > 1) > SUM(d.multiplier < 1)
    ORDER BY members_weak DESC, d.attacking_type
"""

# Locks the team row for the rest of the transaction (and checks it's this trainer's)
LOCK_TEAM_SQL = """
    SELECT team_name FROM team
    WHERE username = %s AND team_name = %s
    FOR UPDATE
"""

# Locks the team's member rows too, so the slots we read can't change before we write
LOCK_MEMBERS_SQL = """
    SELECT slot, pokedex_number, nickname FROM team_member
    WHERE username = %s AND team_name = %s
    ORDER BY slot
    FOR UPDATE
"""


def team_url(team_name):
    # The team name goes in the query string (?name=...) instead of the path, since team names
    # can have slashes, ?s or anything else in them and url_for escapes it all here
    return url_for("teams.team_page", name=team_name)


@teams_bp.route("/team")
@login_required
def team_page():
    team_name = request.args.get("name", "")
    username = g.user["username"]

    with get_db() as conn, conn.cursor() as cur:
        cur.execute("SELECT team_name, created_date FROM team "
                    "WHERE username = %s AND team_name = %s", (username, team_name))
        team = cur.fetchone()
        if team is None:
            abort(404)
        # Use the stored spelling from here on (the lookup ignores case like the names do)
        team_name = team["team_name"]

        cur.execute(MEMBERS_SQL, (username, team_name))
        members = cur.fetchall()
        cur.execute(RATING_SQL, (username, team_name))
        rating = cur.fetchone()
        cur.execute(WEAKNESS_SQL, (username, team_name))
        weaknesses = cur.fetchall()
        # For the suggestions in the add + swap boxes
        cur.execute("SELECT name FROM pokemon ORDER BY name")
        names = [row["name"] for row in cur.fetchall()]

    used = {m["slot"] for m in members}
    open_slots = [s for s in range(1, MAX_SLOTS + 1) if s not in used]
    return render_template("team.html", team=team, members=members, rating=rating,
                           weaknesses=weaknesses, names=names, open_slots=open_slots,
                           max_slots=MAX_SLOTS, nickname_max=NICKNAME_MAX)


def run_edit(edit):
    # Runs edit(cur, username, team_name) as one transaction on the team named in the form,
    # then sends the trainer back to the team page with a message either way
    username = g.user["username"]
    team_name = request.form.get("team_name", "")

    with get_db() as conn, conn.cursor() as cur:
        cur.execute(LOCK_TEAM_SQL, (username, team_name))
        team = cur.fetchone()
        if team is None:
            conn.rollback()
            abort(404)
        team_name = team["team_name"]
        try:
            message = edit(cur, username, team_name)
            conn.commit()
        except EditError as e:
            conn.rollback()
            flash(str(e))
        except pymysql.err.IntegrityError:
            # The database's own checks (keys, CHECK on slot) as a backstop
            conn.rollback()
            flash("That change isn't allowed.")
        else:
            flash(message)

    return redirect(team_url(team_name))


def form_slot(field="slot"):
    slot = request.form.get(field, type=int)
    if slot is None or not 1 <= slot <= MAX_SLOTS:
        raise EditError(f"Slots go from 1 to {MAX_SLOTS}.")
    return slot


def form_pokemon(cur):
    # Exact name or Pokédex number, same as the create-team box (the name column's collation
    # ignores case + accents, so "flabebe" finds Flabébé)
    text = request.form.get("pokemon", "").strip()
    number = int(text) if text.isdecimal() and len(text) <= 5 else None
    cur.execute("SELECT pokedex_number, name FROM pokemon WHERE name = %s OR pokedex_number = %s",
                (text, number))
    p = cur.fetchone()
    if p is None:
        raise EditError("That Pokémon doesn't exist.")
    return p


def form_nickname():
    # Blank means no nickname (NULL), like the sample data
    nickname = request.form.get("nickname", "").strip()
    if len(nickname) > NICKNAME_MAX:
        raise EditError(f"Nicknames can be at most {NICKNAME_MAX} characters.")
    return nickname or None


def locked_members(cur, username, team_name):
    cur.execute(LOCK_MEMBERS_SQL, (username, team_name))
    return {row["slot"]: row for row in cur.fetchall()}


@teams_bp.route("/team/add", methods=["POST"])
@login_required
def add_member():
    # Goes in the lowest open slot, so a slot freed up by a removal gets filled first
    def edit(cur, username, team_name):
        members = locked_members(cur, username, team_name)
        open_slots = [s for s in range(1, MAX_SLOTS + 1) if s not in members]
        if not open_slots:
            raise EditError(f"A team can only have {MAX_SLOTS} Pokémon.")
        p = form_pokemon(cur)
        nickname = form_nickname()
        cur.execute("INSERT INTO team_member (username, team_name, slot, pokedex_number, nickname) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (username, team_name, open_slots[0], p["pokedex_number"], nickname))
        return f"Added {p['name']} in slot {open_slots[0]}."
    return run_edit(edit)


@teams_bp.route("/team/swap", methods=["POST"])
@login_required
def swap_member():
    # Swaps the Pokémon in a slot for a different one. The old nickname went with the old
    # Pokémon, so it's cleared.
    def edit(cur, username, team_name):
        slot = form_slot()
        members = locked_members(cur, username, team_name)
        if slot not in members:
            raise EditError(f"Slot {slot} is empty.")
        p = form_pokemon(cur)
        cur.execute("UPDATE team_member SET pokedex_number = %s, nickname = NULL "
                    "WHERE username = %s AND team_name = %s AND slot = %s",
                    (p["pokedex_number"], username, team_name, slot))
        return f"Slot {slot} is now {p['name']}."
    return run_edit(edit)


@teams_bp.route("/team/move", methods=["POST"])
@login_required
def move_member():
    # Moves a member to another slot. If that slot's taken, the two trade places.
    def edit(cur, username, team_name):
        slot = form_slot()
        to_slot = form_slot("to_slot")
        members = locked_members(cur, username, team_name)
        if slot not in members:
            raise EditError(f"Slot {slot} is empty.")
        if slot == to_slot:
            raise EditError(f"That's already in slot {slot}.")

        if to_slot not in members:
            cur.execute("UPDATE team_member SET slot = %s "
                        "WHERE username = %s AND team_name = %s AND slot = %s",
                        (to_slot, username, team_name, slot))
            return f"Moved slot {slot} to slot {to_slot}."

        # (username, team_name, slot) is the primary key, so updating the two rows one at a time
        # would collide on the first one, and there's no spare slot to park one in (the CHECK
        # keeps slots in 1-6). So both rows come out and go back in each other's slot, inside
        # this same transaction.
        a, b = members[slot], members[to_slot]
        cur.execute("DELETE FROM team_member "
                    "WHERE username = %s AND team_name = %s AND slot IN (%s, %s)",
                    (username, team_name, slot, to_slot))
        cur.executemany("INSERT INTO team_member "
                        "(username, team_name, slot, pokedex_number, nickname) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        [(username, team_name, to_slot, a["pokedex_number"], a["nickname"]),
                         (username, team_name, slot, b["pokedex_number"], b["nickname"])])
        return f"Swapped slots {slot} and {to_slot}."
    return run_edit(edit)


@teams_bp.route("/team/remove", methods=["POST"])
@login_required
def remove_member():
    # The other slots stay where they are, and the gap is where the next added Pokémon goes
    def edit(cur, username, team_name):
        slot = form_slot()
        members = locked_members(cur, username, team_name)
        if slot not in members:
            raise EditError(f"Slot {slot} is already empty.")
        # Teams can't be empty (same rule as creating one), so the last member stays.
        # Delete the whole team from the home page instead.
        if len(members) == 1:
            raise EditError("A team needs at least one Pokémon, so you can't remove the last one.")
        cur.execute("DELETE FROM team_member "
                    "WHERE username = %s AND team_name = %s AND slot = %s",
                    (username, team_name, slot))
        return f"Removed slot {slot}."
    return run_edit(edit)


@teams_bp.route("/team/nickname", methods=["POST"])
@login_required
def set_nickname():
    # Saving a blank nickname clears it
    def edit(cur, username, team_name):
        slot = form_slot()
        nickname = form_nickname()
        cur.execute("UPDATE team_member SET nickname = %s "
                    "WHERE username = %s AND team_name = %s AND slot = %s",
                    (nickname, username, team_name, slot))
        # rowcount is 0 for an empty slot, but also when the nickname didn't change, so check
        # the slot itself
        cur.execute("SELECT 1 FROM team_member "
                    "WHERE username = %s AND team_name = %s AND slot = %s",
                    (username, team_name, slot))
        if cur.fetchone() is None:
            raise EditError(f"Slot {slot} is empty.")
        return f'Nicknamed slot {slot} "{nickname}".' if nickname else f"Cleared slot {slot}'s nickname."
    return run_edit(edit)
