"""Team rating and weakness analysis.
The SQL does the type math; this module turns the results into a score and tips."""
from db import query

WEAKNESS_MATRIX_SQL = """
SELECT t.type_name AS attacking_type, tm.slot,
       e1.multiplier * COALESCE(e2.multiplier, 1) AS mult
FROM Types t
CROSS JOIN TeamMember tm
JOIN PokemonType p1        ON p1.dex_no = tm.dex_no AND p1.slot = 1
JOIN TypeEffectiveness e1  ON e1.attacking_type = t.type_name AND e1.defending_type = p1.type_name
LEFT JOIN PokemonType p2   ON p2.dex_no = tm.dex_no AND p2.slot = 2
LEFT JOIN TypeEffectiveness e2 ON e2.attacking_type = t.type_name AND e2.defending_type = p2.type_name
WHERE tm.team_id = %s
ORDER BY t.type_name, tm.slot
"""

WEAKNESS_SUMMARY_SQL = """
SELECT t.type_name AS attacking_type,
       SUM(e1.multiplier * COALESCE(e2.multiplier, 1) > 1)  AS weak,
       SUM(e1.multiplier * COALESCE(e2.multiplier, 1) < 1
           AND e1.multiplier * COALESCE(e2.multiplier, 1) > 0) AS resist,
       SUM(e1.multiplier * COALESCE(e2.multiplier, 1) = 0)  AS immune
FROM Types t
CROSS JOIN TeamMember tm
JOIN PokemonType p1        ON p1.dex_no = tm.dex_no AND p1.slot = 1
JOIN TypeEffectiveness e1  ON e1.attacking_type = t.type_name AND e1.defending_type = p1.type_name
LEFT JOIN PokemonType p2   ON p2.dex_no = tm.dex_no AND p2.slot = 2
LEFT JOIN TypeEffectiveness e2 ON e2.attacking_type = t.type_name AND e2.defending_type = p2.type_name
WHERE tm.team_id = %s
GROUP BY t.type_name
ORDER BY t.type_name
"""

COVERAGE_SQL = """
SELECT d.type_name AS defending_type, COALESCE(MAX(e.multiplier), 1) AS best
FROM Types d
LEFT JOIN TypeEffectiveness e
       ON e.defending_type = d.type_name
      AND e.attacking_type IN (SELECT pt.type_name
                               FROM TeamMember tm JOIN PokemonType pt ON pt.dex_no = tm.dex_no
                               WHERE tm.team_id = %s)
GROUP BY d.type_name
ORDER BY d.type_name
"""


def analyze(team_id, members):
    """members: rows from the team page query (need slot and bst)."""
    n = len(members)
    if n == 0:
        return None

    matrix = {}
    for r in query(WEAKNESS_MATRIX_SQL, (team_id,)):
        matrix.setdefault(r["attacking_type"], {})[r["slot"]] = float(r["mult"])

    summary = query(WEAKNESS_SUMMARY_SQL, (team_id,))
    coverage = query(COVERAGE_SQL, (team_id,))

    major, minor = [], []
    for row in summary:
        weak, cover = int(row["weak"]), int(row["resist"]) + int(row["immune"])
        row["weak"], row["resist"], row["immune"] = weak, int(row["resist"]), int(row["immune"])
        net = weak - cover
        if weak >= 3 or net >= 2:
            row["level"] = "major"
            major.append(row["attacking_type"])
        elif net == 1:
            row["level"] = "minor"
            minor.append(row["attacking_type"])
        else:
            row["level"] = "ok"

    covered = [c["defending_type"] for c in coverage if float(c["best"]) > 1]
    uncovered = [c["defending_type"] for c in coverage if float(c["best"]) <= 1]
    avg_bst = sum(m["bst"] for m in members) / n

    # Score out of 100
    size_pts = 10 * n / 6
    defense_pts = max(0, 40 - 7 * len(major) - 3 * len(minor))
    offense_pts = 30 * len(covered) / 18
    strength_pts = min(20, 20 * avg_bst / 600)
    score = round(size_pts + defense_pts + offense_pts + strength_pts)
    grade = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "F"

    tips = []
    if n < 6:
        tips.append(f"Fill the last {6 - n} slot{'s' if 6 - n > 1 else ''}.")
    for t in major:
        tips.append(f"Big {t} weakness: add something that resists or is immune to {t}.")
    if uncovered:
        tips.append("No super-effective same-type hits on: " + ", ".join(uncovered) + ".")

    return {
        "score": score, "grade": grade,
        "parts": [("Team size", size_pts, 10), ("Defensive balance", defense_pts, 40),
                  ("Type coverage", offense_pts, 30), ("Base stats", strength_pts, 20)],
        "summary": summary, "matrix": matrix, "major": major, "minor": minor,
        "covered": covered, "uncovered": uncovered, "avg_bst": avg_bst, "tips": tips,
    }
