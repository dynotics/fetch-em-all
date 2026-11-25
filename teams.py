"""Teams: list/create/delete, the team page, and team editing
(add, swap, replace, remove, nickname/ability), plus rating & weaknesses."""
import pymysql
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from auth import login_required
from db import execute, get_db, query
from team_analysis import analyze

bp = Blueprint("teams", __name__)

MAX_SLOTS = 6


# ---------------------------------------------------------------- helpers
def load_team(team_id, must_own=False):
    team = query(
        """SELECT t.team_id, t.team_name, t.is_public, t.owner_id, u.username AS owner
           FROM Teams t JOIN Users u ON u.user_id = t.owner_id
           WHERE t.team_id = %s""",
        (team_id,), one=True,
    )
    if team is None:
        abort(404)
    is_owner = session.get("user_id") == team["owner_id"]
    if (must_own and not is_owner) or (not is_owner and not team["is_public"]):
        abort(403)
    team["is_owner"] = is_owner
    return team


def clean_nickname(raw):
    nick = (raw or "").strip()
    if len(nick) > 30:
        raise ValueError("Nicknames can be at most 30 characters.")
    return nick or None


def pick_ability(cur, dex_no, requested):
    """Return a legal ability for dex_no: the requested one if legal, else the first regular one."""
    if requested:
        cur.execute("SELECT 1 FROM PokemonAbility WHERE dex_no = %s AND ability_name = %s",
                    (dex_no, requested))
        if cur.fetchone() is None:
            raise ValueError(f"That Pokémon can't have the ability {requested}.")
        return requested
    cur.execute("""SELECT ability_name FROM PokemonAbility WHERE dex_no = %s
                   ORDER BY is_hidden, ability_name LIMIT 1""", (dex_no,))
    row = cur.fetchone()
    if row is None:
        raise ValueError("Unknown Pokémon.")
    return row["ability_name"]


def run_edit(team_id, fn):
    """Run fn(cur) in one transaction with the team row locked; roll back on error."""
    db = get_db()
    try:
        with db.cursor() as cur:
            cur.execute("SELECT team_id FROM Teams WHERE team_id = %s AND owner_id = %s FOR UPDATE",
                        (team_id, session["user_id"]))
            if cur.fetchone() is None:
                abort(403)
            msg = fn(cur)
        db.commit()
        if msg:
            flash(msg)
    except (ValueError, pymysql.err.IntegrityError) as e:
        db.rollback()
        flash(str(e) if isinstance(e, ValueError) else "That change isn't allowed.")


def back_to_team(team_id):
    return redirect(url_for("teams.team_page", team_id=team_id))


# ---------------------------------------------------------------- team list
@bp.route("/teams")
@login_required
def my_teams():
    teams = query(
        """SELECT t.team_id, t.team_name, t.is_public, COUNT(tm.slot) AS members
           FROM Teams t LEFT JOIN TeamMember tm ON tm.team_id = t.team_id
           WHERE t.owner_id = %s
           GROUP BY t.team_id, t.team_name, t.is_public
           ORDER BY t.team_name""",
        (session["user_id"],),
    )
    return render_template("teams.html", teams=teams)


@bp.route("/teams/new", methods=["POST"])
@login_required
def new_team():
    name = request.form.get("team_name", "").strip()
    if not (1 <= len(name) <= 50):
        flash("Team name must be 1-50 characters.")
        return redirect(url_for("teams.my_teams"))
    try:
        team_id = execute("INSERT INTO Teams (owner_id, team_name, is_public) VALUES (%s, %s, %s)",
                          (session["user_id"], name, bool(request.form.get("is_public"))))
    except pymysql.err.IntegrityError:
        flash("You already have a team with that name.")
        return redirect(url_for("teams.my_teams"))
    return back_to_team(team_id)


@bp.route("/teams/<int:team_id>/delete", methods=["POST"])
@login_required
def delete_team(team_id):
    load_team(team_id, must_own=True)
    execute("DELETE FROM Teams WHERE team_id = %s", (team_id,))   # members cascade
    flash("Team deleted.")
    return redirect(url_for("teams.my_teams"))


# ---------------------------------------------------------------- team page
@bp.route("/teams/<int:team_id>")
def team_page(team_id):
    team = load_team(team_id)
    members = query(
        """SELECT tm.slot, tm.nickname, tm.ability_name, p.dex_no, p.name,
                  (SELECT GROUP_CONCAT(pt.type_name ORDER BY pt.slot SEPARATOR '/')
                   FROM PokemonType pt WHERE pt.dex_no = p.dex_no) AS types,
                  p.hp + p.attack + p.defense + p.sp_attack + p.sp_defense + p.speed AS bst
           FROM TeamMember tm JOIN Pokemon p ON p.dex_no = tm.dex_no
           WHERE tm.team_id = %s
           ORDER BY tm.slot""",
        (team_id,),
    )
    abilities, all_pokemon = {}, []
    if team["is_owner"]:
        for r in query(
            """SELECT pa.dex_no, pa.ability_name, pa.is_hidden
               FROM PokemonAbility pa
               WHERE pa.dex_no IN (SELECT dex_no FROM TeamMember WHERE team_id = %s)
               ORDER BY pa.is_hidden, pa.ability_name""",
            (team_id,),
        ):
            abilities.setdefault(r["dex_no"], []).append(r)
        all_pokemon = query("SELECT dex_no, name FROM Pokemon ORDER BY dex_no")

    analysis = analyze(team_id, members)
    types = [r["type_name"] for r in query("SELECT type_name FROM Types ORDER BY type_name")]
    return render_template("team.html", team=team, members=members, abilities=abilities,
                           all_pokemon=all_pokemon, analysis=analysis, types=types,
                           max_slots=MAX_SLOTS)


@bp.route("/teams/<int:team_id>/settings", methods=["POST"])
@login_required
def team_settings(team_id):
    name = request.form.get("team_name", "").strip()

    def do(cur):
        if not (1 <= len(name) <= 50):
            raise ValueError("Team name must be 1-50 characters.")
        cur.execute("UPDATE Teams SET team_name = %s, is_public = %s WHERE team_id = %s",
                    (name, bool(request.form.get("is_public")), team_id))
        return "Team saved."
    run_edit(team_id, do)
    return back_to_team(team_id)


# ---------------------------------------------------------------- editing
@bp.route("/teams/add", methods=["POST"])
@bp.route("/teams/<int:team_id>/add", methods=["POST"])
@login_required
def add_member(team_id=None):
    """Used both by the team page and the "Add to team" button on a Pokémon page
    (which posts to /teams/add with team_id in the form)."""
    team_id = team_id or request.form.get("team_id", type=int)
    dex_no = request.form.get("dex_no", type=int)

    def do(cur):
        cur.execute("SELECT name FROM Pokemon WHERE dex_no = %s", (dex_no,))
        mon = cur.fetchone()
        if mon is None:
            raise ValueError("Pick a Pokémon to add.")
        cur.execute("SELECT slot FROM TeamMember WHERE team_id = %s FOR UPDATE", (team_id,))
        used = {r["slot"] for r in cur.fetchall()}
        free = [s for s in range(1, MAX_SLOTS + 1) if s not in used]
        if not free:
            raise ValueError("This team already has 6 Pokémon.")
        ability = pick_ability(cur, dex_no, request.form.get("ability_name"))
        cur.execute("""INSERT INTO TeamMember (team_id, slot, dex_no, nickname, ability_name)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (team_id, free[0], dex_no, clean_nickname(request.form.get("nickname")), ability))
        return f"Added {mon['name']} to slot {free[0]}."
    run_edit(team_id, do)
    if request.form.get("from_pokemon"):
        return redirect(url_for("pokedex.pokemon", dex_no=dex_no))
    return back_to_team(team_id)


@bp.route("/teams/<int:team_id>/member/<int:slot>/edit", methods=["POST"])
@login_required
def edit_member(team_id, slot):
    """Change nickname and/or ability."""
    def do(cur):
        cur.execute("SELECT dex_no FROM TeamMember WHERE team_id = %s AND slot = %s", (team_id, slot))
        row = cur.fetchone()
        if row is None:
            raise ValueError("That slot is empty.")
        ability = pick_ability(cur, row["dex_no"], request.form.get("ability_name"))
        cur.execute("""UPDATE TeamMember SET nickname = %s, ability_name = %s
                       WHERE team_id = %s AND slot = %s""",
                    (clean_nickname(request.form.get("nickname")), ability, team_id, slot))
        return "Saved."
    run_edit(team_id, do)
    return back_to_team(team_id)


@bp.route("/teams/<int:team_id>/member/<int:slot>/replace", methods=["POST"])
@login_required
def replace_member(team_id, slot):
    """Swap the Pokémon in a slot for a different species (nickname cleared, default ability)."""
    dex_no = request.form.get("dex_no", type=int)

    def do(cur):
        cur.execute("SELECT name FROM Pokemon WHERE dex_no = %s", (dex_no,))
        mon = cur.fetchone()
        if mon is None:
            raise ValueError("Pick a Pokémon.")
        ability = pick_ability(cur, dex_no, None)
        cur.execute("""UPDATE TeamMember SET dex_no = %s, ability_name = %s, nickname = NULL
                       WHERE team_id = %s AND slot = %s""", (dex_no, ability, team_id, slot))
        if cur.rowcount == 0:
            raise ValueError("That slot is empty.")
        return f"Slot {slot} is now {mon['name']}."
    run_edit(team_id, do)
    return back_to_team(team_id)


@bp.route("/teams/<int:team_id>/swap", methods=["POST"])
@login_required
def swap_members(team_id):
    """Swap the positions of two slots (used by the ▲/▼ buttons)."""
    a = request.form.get("slot_a", type=int)
    b = request.form.get("slot_b", type=int)

    def do(cur):
        if a == b or not all(s and 1 <= s <= MAX_SLOTS for s in (a, b)):
            raise ValueError("Invalid slots.")
        cur.execute("""SELECT slot, dex_no, nickname, ability_name FROM TeamMember
                       WHERE team_id = %s AND slot IN (%s, %s) FOR UPDATE""", (team_id, a, b))
        rows = cur.fetchall()
        if len(rows) != 2:
            raise ValueError("Both slots must have a Pokémon.")
        # PK is (team_id, slot), so delete both rows and re-insert them in each other's slot
        cur.execute("DELETE FROM TeamMember WHERE team_id = %s AND slot IN (%s, %s)", (team_id, a, b))
        for r in rows:
            cur.execute("""INSERT INTO TeamMember (team_id, slot, dex_no, nickname, ability_name)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (team_id, b if r["slot"] == a else a, r["dex_no"], r["nickname"], r["ability_name"]))
        return None
    run_edit(team_id, do)
    return back_to_team(team_id)


@bp.route("/teams/<int:team_id>/member/<int:slot>/remove", methods=["POST"])
@login_required
def remove_member(team_id, slot):
    def do(cur):
        cur.execute("DELETE FROM TeamMember WHERE team_id = %s AND slot = %s", (team_id, slot))
        if cur.rowcount == 0:
            raise ValueError("That slot is already empty.")
        # Close the gap so slots stay 1..n
        cur.execute("""UPDATE TeamMember SET slot = slot - 1
                       WHERE team_id = %s AND slot > %s ORDER BY slot""", (team_id, slot))
        return "Removed."
    run_edit(team_id, do)
    return back_to_team(team_id)
