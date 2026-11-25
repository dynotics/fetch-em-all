# Use cases and the queries they run

All queries use parameterized statements (`%s` placeholders); user input is never pasted into SQL text. Every team edit runs in a single transaction that first locks the team row and checks the logged-in user owns it:

```sql
SELECT team_id FROM Teams WHERE team_id = %s AND owner_id = %s FOR UPDATE;
```

If no row comes back, the request gets a 403. Any error rolls the whole edit back.

---

## A. Pokémon page — `GET /pokemon/<dex_no>` (pokedex.py)

### A1. Stats and basic info
Loads the Pokémon, its types as one string ("Fire/Flying"), and its base stat total (BST).
```sql
SELECT p.*,
       (SELECT GROUP_CONCAT(pt.type_name ORDER BY pt.slot SEPARATOR '/')
        FROM PokemonType pt WHERE pt.dex_no = p.dex_no) AS types,
       p.hp + p.attack + p.defense + p.sp_attack + p.sp_defense + p.speed AS bst
FROM Pokemon p WHERE p.dex_no = %s;
```
Previous/next links:
```sql
SELECT (SELECT MAX(dex_no) FROM Pokemon WHERE dex_no < %s) AS prev,
       (SELECT MIN(dex_no) FROM Pokemon WHERE dex_no > %s) AS next;
```

### A2. Abilities
Regular abilities first, then the hidden ability.
```sql
SELECT a.ability_name, a.description, pa.is_hidden
FROM PokemonAbility pa JOIN Abilities a ON a.ability_name = pa.ability_name
WHERE pa.dex_no = %s
ORDER BY pa.is_hidden, a.ability_name;
```

### A3. Evolution chain
A recursive CTE walks **up** from the current Pokémon to its base form, then walks **down** from that base form through every evolution. Because it is a tree, branching evolutions (Eevee → Espeon / Umbreon) also work. Each row gets a stage number (0 = base) and the evolution method.
```sql
WITH RECURSIVE up AS (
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
ORDER BY c.stage, c.dex_no;
```

### A4. Type matchups (damage taken)
For every attacking type, multiplies the effectiveness against the Pokémon's first type by the effectiveness against its second type. Pokémon with only one type have no slot 2 row, so the LEFT JOIN gives NULL and `COALESCE` treats it as 1. The page groups the results into 4×, 2×, ½×, ¼× and 0×.
```sql
SELECT e1.attacking_type,
       e1.multiplier * COALESCE(e2.multiplier, 1) AS mult
FROM PokemonType p1
JOIN TypeEffectiveness e1 ON e1.defending_type = p1.type_name
LEFT JOIN PokemonType p2 ON p2.dex_no = p1.dex_no AND p2.slot = 2
LEFT JOIN TypeEffectiveness e2 ON e2.defending_type = p2.type_name
                               AND e2.attacking_type = e1.attacking_type
WHERE p1.dex_no = %s AND p1.slot = 1
ORDER BY mult DESC, e1.attacking_type;
```

### A5. Type matchups (types its own types hit super-effectively)
```sql
SELECT e.defending_type, MAX(e.multiplier) AS best
FROM PokemonType pt
JOIN TypeEffectiveness e ON e.attacking_type = pt.type_name
WHERE pt.dex_no = %s
GROUP BY e.defending_type
HAVING MAX(e.multiplier) > 1
ORDER BY e.defending_type;
```

### A6. "Add to team" button
If the user is logged in, the page lists their teams that still have an open slot:
```sql
SELECT t.team_id, t.team_name, COUNT(tm.slot) AS members
FROM Teams t LEFT JOIN TeamMember tm ON tm.team_id = t.team_id
WHERE t.owner_id = %s
GROUP BY t.team_id, t.team_name
HAVING COUNT(tm.slot) < 6
ORDER BY t.team_name;
```
The form posts the team, nickname and ability to `POST /teams/add`, which runs B1. The user then lands back on the Pokémon page.

---

## B. Team editing (teams.py)

The team page (`GET /teams/<id>`) loads the members in slot order. Only the owner can see a private team (otherwise 403):
```sql
SELECT tm.slot, tm.nickname, tm.ability_name, p.dex_no, p.name,
       (SELECT GROUP_CONCAT(pt.type_name ORDER BY pt.slot SEPARATOR '/')
        FROM PokemonType pt WHERE pt.dex_no = p.dex_no) AS types,
       p.hp + p.attack + p.defense + p.sp_attack + p.sp_defense + p.speed AS bst
FROM TeamMember tm JOIN Pokemon p ON p.dex_no = tm.dex_no
WHERE tm.team_id = %s
ORDER BY tm.slot;
```
For the owner, it also loads the legal abilities of each member, which fill the ability dropdowns:
```sql
SELECT pa.dex_no, pa.ability_name, pa.is_hidden
FROM PokemonAbility pa
WHERE pa.dex_no IN (SELECT dex_no FROM TeamMember WHERE team_id = %s)
ORDER BY pa.is_hidden, pa.ability_name;
```

### B1. Add a Pokémon — `POST /teams/<id>/add` or `POST /teams/add`
1. Lock the team's member rows and find the first free slot. If all six are taken, the add is rejected.
   ```sql
   SELECT slot FROM TeamMember WHERE team_id = %s FOR UPDATE;
   ```
2. Check the chosen ability is legal for that species. If no ability was chosen, use its first regular ability.
   ```sql
   SELECT 1 FROM PokemonAbility WHERE dex_no = %s AND ability_name = %s;
   -- or
   SELECT ability_name FROM PokemonAbility WHERE dex_no = %s
   ORDER BY is_hidden, ability_name LIMIT 1;
   ```
3. Insert:
   ```sql
   INSERT INTO TeamMember (team_id, slot, dex_no, nickname, ability_name)
   VALUES (%s, %s, %s, %s, %s);
   ```
The composite foreign key `(dex_no, ability_name) → PokemonAbility` also enforces a legal ability at the database level, and `CHECK (slot BETWEEN 1 AND 6)` caps the team at six.

### B2. Swap a Pokémon for a different species — `POST /teams/<id>/member/<slot>/replace`
Keeps the slot. Changes the species, resets the ability to the new species' default, and clears the nickname.
```sql
UPDATE TeamMember SET dex_no = %s, ability_name = %s, nickname = NULL
WHERE team_id = %s AND slot = %s;
```

### B3. Reorder: swap two slots (▲ / ▼ buttons) — `POST /teams/<id>/swap`
`(team_id, slot)` is the primary key, so updating both rows in place would collide. Instead, the two rows are read, deleted, and re-inserted into each other's slot, all in one transaction:
```sql
SELECT slot, dex_no, nickname, ability_name FROM TeamMember
WHERE team_id = %s AND slot IN (%s, %s) FOR UPDATE;
DELETE FROM TeamMember WHERE team_id = %s AND slot IN (%s, %s);
INSERT INTO TeamMember (team_id, slot, dex_no, nickname, ability_name) VALUES (%s, %s, %s, %s, %s);  -- ×2
```

### B4. Remove a Pokémon — `POST /teams/<id>/member/<slot>/remove`
Deletes the member, then shifts later members up so slots stay 1..n. `ORDER BY slot` updates the rows in order, so no two rows ever share a slot.
```sql
DELETE FROM TeamMember WHERE team_id = %s AND slot = %s;
UPDATE TeamMember SET slot = slot - 1
WHERE team_id = %s AND slot > %s ORDER BY slot;
```

### B5. Nickname and ability — `POST /teams/<id>/member/<slot>/edit`
The nickname is trimmed (at most 30 characters; blank becomes NULL). The ability is checked as in B1.
```sql
UPDATE TeamMember SET nickname = %s, ability_name = %s
WHERE team_id = %s AND slot = %s;
```

### B6. Team setup (supporting)
```sql
-- my teams
SELECT t.team_id, t.team_name, t.is_public, COUNT(tm.slot) AS members
FROM Teams t LEFT JOIN TeamMember tm ON tm.team_id = t.team_id
WHERE t.owner_id = %s GROUP BY t.team_id, t.team_name, t.is_public ORDER BY t.team_name;
-- create (UNIQUE(owner_id, team_name) blocks duplicate names)
INSERT INTO Teams (owner_id, team_name, is_public) VALUES (%s, %s, %s);
-- rename / public toggle
UPDATE Teams SET team_name = %s, is_public = %s WHERE team_id = %s;
-- delete (members cascade)
DELETE FROM Teams WHERE team_id = %s;
```

---

## C. Team rating and weaknesses — shown on `GET /teams/<id>` (team_analysis.py)

### C1. Weakness matrix (one cell per attacking type × team member)
`CROSS JOIN` pairs every type with every member. Then the same two-type multiplication as A4 runs for each pair.
```sql
SELECT t.type_name AS attacking_type, tm.slot,
       e1.multiplier * COALESCE(e2.multiplier, 1) AS mult
FROM Types t
CROSS JOIN TeamMember tm
JOIN PokemonType p1        ON p1.dex_no = tm.dex_no AND p1.slot = 1
JOIN TypeEffectiveness e1  ON e1.attacking_type = t.type_name AND e1.defending_type = p1.type_name
LEFT JOIN PokemonType p2   ON p2.dex_no = tm.dex_no AND p2.slot = 2
LEFT JOIN TypeEffectiveness e2 ON e2.attacking_type = t.type_name AND e2.defending_type = p2.type_name
WHERE tm.team_id = %s
ORDER BY t.type_name, tm.slot;
```

### C2. Weakness summary (how many members are weak / resist / immune to each type)
Same joins as C1, aggregated with `GROUP BY` (MySQL counts a true comparison as 1):
```sql
SELECT t.type_name AS attacking_type,
       SUM(e1.multiplier * COALESCE(e2.multiplier, 1) > 1) AS weak,
       SUM(e1.multiplier * COALESCE(e2.multiplier, 1) < 1
           AND e1.multiplier * COALESCE(e2.multiplier, 1) > 0) AS resist,
       SUM(e1.multiplier * COALESCE(e2.multiplier, 1) = 0) AS immune
FROM Types t CROSS JOIN TeamMember tm
JOIN PokemonType p1 ON ... (same as C1)
WHERE tm.team_id = %s
GROUP BY t.type_name ORDER BY t.type_name;
```
A type is a **major weakness** if 3 or more members are weak to it, or if weak members outnumber resist/immune members by 2 or more. It is a **minor weakness** if they outnumber them by exactly 1.

### C3. Type coverage (which types the team's own types hit super-effectively)
```sql
SELECT d.type_name AS defending_type, COALESCE(MAX(e.multiplier), 1) AS best
FROM Types d
LEFT JOIN TypeEffectiveness e
       ON e.defending_type = d.type_name
      AND e.attacking_type IN (SELECT pt.type_name
                               FROM TeamMember tm JOIN PokemonType pt ON pt.dex_no = tm.dex_no
                               WHERE tm.team_id = %s)
GROUP BY d.type_name ORDER BY d.type_name;
```

### C4. Rating (computed in Python from C2, C3 and the member query)
| Part | Points | Formula |
|---|---|---|
| Team size | 10 | 10 × members / 6 |
| Defensive balance | 40 | 40 − 7 per major weakness − 3 per minor (min 0) |
| Type coverage | 30 | 30 × (types hit super-effectively) / 18 |
| Base stats | 20 | 20 × average BST / 600 (max 20) |

Grade: A ≥ 85, B ≥ 70, C ≥ 55, D ≥ 40, otherwise F. The page also lists improvement tips: fill empty slots, cover each major weakness, and the types with no super-effective coverage.
