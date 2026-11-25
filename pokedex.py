"""Pokédex list and the Pokémon detail page
(stats, abilities, evolution chain, type matchups, "Add to team")."""
from flask import Blueprint, abort, render_template, request, session

from db import query

bp = Blueprint("pokedex", __name__)

TYPES_SUBQUERY = """(SELECT GROUP_CONCAT(pt.type_name ORDER BY pt.slot SEPARATOR '/')
                     FROM PokemonType pt WHERE pt.dex_no = p.dex_no)"""


@bp.route("/pokedex")
def pokedex():
    name = request.args.get("q", "").strip()
    type_filter = request.args.get("type", "")
    rows = query(
        f"""SELECT p.dex_no, p.name, p.generation, {TYPES_SUBQUERY} AS types,
                   p.hp + p.attack + p.defense + p.sp_attack + p.sp_defense + p.speed AS bst
            FROM Pokemon p
            WHERE p.name LIKE %s
              AND (%s = '' OR EXISTS (SELECT 1 FROM PokemonType x
                                      WHERE x.dex_no = p.dex_no AND x.type_name = %s))
            ORDER BY p.dex_no""",
        (f"%{name}%", type_filter, type_filter),
    )
    types = query("SELECT type_name FROM Types ORDER BY type_name")
    return render_template("pokedex.html", rows=rows, types=types, q=name, type_filter=type_filter)


@bp.route("/pokemon/<int:dex_no>")
def pokemon(dex_no):
    # --- Basic info + stats
    mon = query(
        f"""SELECT p.*, {TYPES_SUBQUERY} AS types,
                   p.hp + p.attack + p.defense + p.sp_attack + p.sp_defense + p.speed AS bst
            FROM Pokemon p WHERE p.dex_no = %s""",
        (dex_no,), one=True,
    )
    if mon is None:
        abort(404)

    # --- Abilities
    abilities = query(
        """SELECT a.ability_name, a.description, pa.is_hidden
           FROM PokemonAbility pa JOIN Abilities a ON a.ability_name = pa.ability_name
           WHERE pa.dex_no = %s
           ORDER BY pa.is_hidden, a.ability_name""",
        (dex_no,),
    )

    # --- Evolution chain: walk up to the base form, then back down the whole tree
    chain = query(
        """WITH RECURSIVE up AS (
               SELECT %s AS dex_no
               UNION ALL
               SELECT e.from_dex FROM Evolution e JOIN up ON e.to_dex = up.dex_no
           ),
           chain AS (
               SELECT dex_no, 0 AS stage, CAST(NULL AS CHAR(60)) AS method
               FROM up WHERE dex_no NOT IN (SELECT to_dex FROM Evolution)
               UNION ALL
               SELECT e.to_dex, c.stage + 1, e.method
               FROM Evolution e JOIN chain c ON e.from_dex = c.dex_no
           )
           SELECT c.dex_no, c.stage, c.method, p.name
           FROM chain c JOIN Pokemon p ON p.dex_no = c.dex_no
           ORDER BY c.stage, c.dex_no""",
        (dex_no,),
    )
    stages = {}
    for row in chain:
        stages.setdefault(row["stage"], []).append(row)
    stages = [stages[k] for k in sorted(stages)]

    # --- Defensive matchups: damage multiplier from every attacking type
    defense = query(
        """SELECT e1.attacking_type,
                  e1.multiplier * COALESCE(e2.multiplier, 1) AS mult
           FROM PokemonType p1
           JOIN TypeEffectiveness e1 ON e1.defending_type = p1.type_name
           LEFT JOIN PokemonType p2 ON p2.dex_no = p1.dex_no AND p2.slot = 2
           LEFT JOIN TypeEffectiveness e2 ON e2.defending_type = p2.type_name
                                          AND e2.attacking_type = e1.attacking_type
           WHERE p1.dex_no = %s AND p1.slot = 1
           ORDER BY mult DESC, e1.attacking_type""",
        (dex_no,),
    )
    groups = [("4×", 4), ("2×", 2), ("½×", 0.5), ("¼×", 0.25), ("0× (immune)", 0)]
    matchups = [(label, [r["attacking_type"] for r in defense if float(r["mult"]) == m]) for label, m in groups]

    # --- Offensive (same-type) matchups: which types its own types hit super-effectively
    offense = query(
        """SELECT e.defending_type, MAX(e.multiplier) AS best
           FROM PokemonType pt
           JOIN TypeEffectiveness e ON e.attacking_type = pt.type_name
           WHERE pt.dex_no = %s
           GROUP BY e.defending_type
           HAVING MAX(e.multiplier) > 1
           ORDER BY e.defending_type""",
        (dex_no,),
    )

    # --- Teams the logged-in user can add this Pokémon to (fewer than 6 members)
    my_teams = []
    if "user_id" in session:
        my_teams = query(
            """SELECT t.team_id, t.team_name, COUNT(tm.slot) AS members
               FROM Teams t LEFT JOIN TeamMember tm ON tm.team_id = t.team_id
               WHERE t.owner_id = %s
               GROUP BY t.team_id, t.team_name
               HAVING COUNT(tm.slot) < 6
               ORDER BY t.team_name""",
            (session["user_id"],),
        )

    nav = query(
        """SELECT (SELECT MAX(dex_no) FROM Pokemon WHERE dex_no < %s) AS prev,
                  (SELECT MIN(dex_no) FROM Pokemon WHERE dex_no > %s) AS next""",
        (dex_no, dex_no), one=True,
    )
    return render_template("pokemon.html", mon=mon, abilities=abilities, stages=stages,
                           matchups=matchups, offense=offense, my_teams=my_teams, nav=nav)
