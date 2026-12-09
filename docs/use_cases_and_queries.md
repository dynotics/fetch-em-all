# Use cases and queries

## Pokédex, home page and teams list (Dylan Chin)

Code: `app.py` (the home page, search, the Pokémon page, and creating and deleting teams),
`templates/base.html`, `index.html`, `home.html`, `search.html` and `pokemon.html`,
`static/style.css`, and `seed.py`.

A guest's home page is the Pokédex search (`index.html`). A logged-in trainer's home page
(`home.html`) has their teams above the same search. Every query is parameterized (`%s`), so
search text and form input are never pasted into the SQL text. Jinja escapes everything it puts
into a page (no template uses `|safe`), so a team name or nickname with HTML in it shows up as
plain text. The examples come from running
these queries on the sample data in `sql/insert_data.sql` (29 Pokémon). `seed.py` loads every
Pokémon from PokéAPI in place of the sample Pokémon.

### D1. Search and filter the Pokédex — `GET /`

**Use case:** Anyone, logged in or not, looks for Pokémon by name or number and narrows the list
by type, generation and minimum base stat total.

The search box matches part of a name, or the exact Pokédex number when the text is all digits.
A blank box or filter is skipped, so an empty search lists every Pokémon. The type filter uses
`EXISTS` instead of filtering `pt` directly. Filtering `pt` would drop a dual type's other type
from the `GROUP_CONCAT`, so Charizard would show up as just Fire.
```sql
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
ORDER BY p.pokedex_number;
```
The parameters are the search text, `%text%` for the `LIKE`, the number (NULL unless the text
is 1 to 5 digits), then the type, generation and minimum, each twice.

The type and generation dropdowns come from two small queries, and they double as the lists of
valid values.
```sql
SELECT type_name FROM type ORDER BY type_name;
SELECT gen_number, region FROM generation ORDER BY gen_number;
```
A type or generation that isn't in those lists (from a hand-edited URL) is dropped with "That
type doesn't exist." or "That generation doesn't exist." A minimum that isn't a whole number
gets "Minimum base stat total has to be a whole number."

On the sample data:
- `char` finds Charmander, Charmeleon and Charizard.
- `25` finds Pikachu.
- Type Fire finds the same 5 Pokémon as Part 2 query 1, and Charizard still shows as
  Fire/Flying.
- Generation 1 with a minimum of 500 finds 11, from Venusaur (525) to Mewtwo (680).

### D2. Page through the results — `GET /?page=...&per=...`

**Use case:** Someone looking through a long list of results moves between pages and picks how
many Pokémon to show on each one.

First the page counts every match by wrapping the D1 search in a subquery, so the count always
agrees with what the pages show.
```sql
SELECT COUNT(*) AS total FROM (<the D1 search>) AS matches;
```
Then it fetches just the current page by adding `LIMIT` and `OFFSET` to the end of the search.
```sql
<the D1 search>
LIMIT %s OFFSET %s;
```
`LIMIT` is the page size (20, 40 or 60, picked under the grid), and `OFFSET` skips the pages
before this one: `(page - 1) * per`. A page number below 1 becomes 1. A page past the end (an
old link, or a search with fewer results) shows the last page. The links list the first and
last pages and the pages next to the current one, with "..." for the gaps, so page 7 of 52
shows 1 ... 6 7 8 ... 52. The page links and the page size picker keep the current search and
filters.

The 29 sample Pokémon at 20 per page make 2 pages, and page 2 has the last 9 (Mewtwo to
Metagross).

### D3. View a Pokémon — `GET /pokemon/<number>`

**Use case:** Someone opens a Pokémon from the grid, or from an evolution link, to see its
details.

The page runs five queries. A number with no Pokémon is a 404.

1. **The Pokémon, its region and its types.** The types come from a subquery that builds the
   same `Fire/Flying` string as the search, so `p.*` doesn't need a `GROUP BY`.
   ```sql
   SELECT p.*, gen.region,
          (SELECT GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/')
           FROM pokemon_type pt WHERE pt.pokedex_number = p.pokedex_number) AS types
   FROM pokemon p
   JOIN generation gen ON gen.gen_number = p.gen_number
   WHERE p.pokedex_number = %s;
   ```

2. **Abilities**, with the hidden one last (FALSE sorts before TRUE).
   ```sql
   SELECT a.ability_name, a.description, pa.is_hidden
   FROM pokemon_ability pa
   JOIN ability a ON a.ability_name = pa.ability_name
   WHERE pa.pokedex_number = %s
   ORDER BY pa.is_hidden, a.ability_name;
   ```

3. **The whole evolution family.** A recursive CTE walks up `evolution` to the first form, then
   back down every branch from there, so every page in a family shows all of it. `stage` is 0
   for the first form. The `CAST`s are there because MySQL types a recursive CTE's columns from
   its first `SELECT`, where `method` and `min_level` are still NULL.
   ```sql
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
   ORDER BY c.stage, c.pokedex_number;
   ```
   Charizard's page shows Charmander, then Charmeleon at level 16, then Charizard at level 36.
   Jolteon's page shows Eevee and all five of its evolutions in the sample data: Vaporeon,
   Jolteon and Flareon by stone, and Espeon and Umbreon by friendship.

4. **Damage taken** (Part 2 query 4, for any Pokémon). The `pokemon_defense` view already
   multiplies both multipliers together for a dual type. Neutral 1× rows are left out, and the
   page groups the rest into 4×, 2×, ½×, ¼× and no damage.
   ```sql
   SELECT attacking_type, multiplier
   FROM pokemon_defense
   WHERE pokedex_number = %s AND multiplier <> 1
   ORDER BY multiplier DESC, attacking_type;
   ```
   For Charizard this gives the same 10 rows as Part 2 query 4, including 4× from Rock, 2× from
   Electric and Water, and no damage from Ground.

5. **Types it hits for 2×.** `DISTINCT` because both halves of a dual type can hit the same
   type.
   ```sql
   SELECT DISTINCT e.defending_type
   FROM pokemon_type pt
   JOIN effectiveness e ON e.attacking_type = pt.type_name
   WHERE pt.pokedex_number = %s AND e.multiplier = 2.0
   ORDER BY e.defending_type;
   ```
   Charizard's Fire and Flying types hit Bug, Fighting, Grass, Ice and Steel for 2×.

For a logged-in trainer the page also runs the D4 query to fill the Add To Team form (D7).

### D4. See my teams on the home page — `GET /`

**Use case:** A trainer sees all of their teams, with how many Pokémon are on each one and its
rating.

```sql
SELECT t.team_name, t.created_date, COUNT(tm.slot) AS size, r.rating
FROM team t
JOIN team_rating r ON r.username = t.username AND r.team_name = t.team_name
LEFT JOIN team_member tm ON tm.username = t.username AND tm.team_name = t.team_name
WHERE t.username = %s
GROUP BY t.team_name, t.created_date, r.rating
ORDER BY t.team_name;
```
The size is a `LEFT JOIN` count like Part 2 query 2, and the rating comes from the
`team_rating` view (see T2). The username comes from the session. Each team name links to its
team page (T1).

For dylan this gives Eeveelutions (5 Pokémon, rating 74, created 2026-10-26) and Pseudo Squad
(6 Pokémon, rating 85, created 2026-11-01).

### D5. Create a team with its first Pokémon — `POST /teams/new`

**Use case:** A trainer starts a new team by naming it and picking its first Pokémon.

The team name is trimmed and has to be 1 to 50 characters (`VARCHAR(50)`). The Pokémon box
takes an exact name or Pokédex number, the same lookup the team page uses. The name column's
collation ignores case, so `pikachu` works.
```sql
SELECT pokedex_number, name FROM pokemon
WHERE name = %s OR pokedex_number = %s;
```
The team and its first member go in as one transaction, so a team is never empty.
```sql
INSERT INTO team (username, team_name, created_date) VALUES (%s, %s, CURDATE());
INSERT INTO team_member (username, team_name, slot, pokedex_number) VALUES (%s, %s, 1, %s);
```
Reusing one of your own team names trips the `(username, team_name)` primary key (ignoring case,
like the names), so the transaction is rolled back with 'You already have a team called
"...".' A name outside 1 to 50 characters gets "Team names have to be 1 to 50 characters.", and
an unknown Pokémon gets "That Pokémon doesn't exist." A new team shows 'Created "Starters" with
Pikachu.'

### D6. Delete a team — `POST /teams/delete`

**Use case:** A trainer deletes one of their teams.

The Delete button asks to confirm first. The username comes from the session, so a trainer can
only delete their own teams. The members go with the team through `ON DELETE CASCADE` on
`team_member`.
```sql
DELETE FROM team WHERE username = %s AND team_name = %s;
```
If no row was deleted, the trainer sees "That team doesn't exist." instead of 'Deleted "...".'

### D7. Add a Pokémon to a team from its page — `GET /pokemon/<number>`

**Use case:** A trainer looking at a Pokémon adds it to one of their teams from that page.

The Pokémon page loads the trainer's teams with the D4 query and lists them with their sizes,
like "Eeveelutions (5 / 6)". Full teams stay in the list but can't be picked, and the button
greys out when every team is full. The form sends the team name, this Pokémon's number and an
optional nickname to the team page's `POST /team/add`, so it works the same as T3: one
transaction, the lowest open slot, and the team page afterwards.

A trainer with no teams gets a team name box instead, which posts to `POST /teams/new` (D5)
with this Pokémon as the first member. Guests don't see the form.

## Team page (Hevin Amin)

Code: `teams.py` (the `teams` blueprint), `templates/team.html`, and the team-name links in
`templates/home.html`.

Every page and action below needs a logged-in trainer. They all use Ryan's `login_required`
from `auth.py`, which sends anyone who isn't logged in to the login page. The username in every
query is `g.user["username"]`, which comes from the session. It never comes from the URL or the
form. So a trainer can only see or edit their own teams: asking for someone else's team finds
no row and gets a 404. All queries are parameterized (`%s`), so user input is never pasted into
the SQL text.

### T1. Open a team from the home page

**Use case:** A trainer clicks one of their team names on their home page.

Each team name in the "My teams" table on `home.html` is now a link to
`GET /team?name=<team name>`. The name goes in the query string instead of the path because team
names can contain `/`, `?`, `#` and other characters. `url_for` escapes all of them there.

### T2. View a team: members, rating and weaknesses

**Use case:** A trainer looks at one of their teams to see who's on it, how good it is, and what
it's weak to.

`GET /team?name=...` runs four queries.

1. **Find the team.** If no row comes back, the page is a 404. The match ignores case like the
   rest of the schema, so the page uses the stored `team_name` from here on.
   ```sql
   SELECT team_name, created_date FROM team
   WHERE username = %s AND team_name = %s;
   ```

2. **Members in slot order with their types** (Part 2 query 3, with the trainer and team as
   parameters). `GROUP_CONCAT` turns a dual type into one string like `Fire/Flying`, in
   `type_slot` order. `pokedex_number` is selected for the link to each Pokémon's page.
   ```sql
   SELECT tm.slot, p.pokedex_number, p.name, tm.nickname,
          GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/') AS types,
          p.base_stat_total
   FROM team_member tm
   JOIN pokemon p       ON p.pokedex_number = tm.pokedex_number
   JOIN pokemon_type pt ON pt.pokedex_number = p.pokedex_number
   WHERE tm.username = %s AND tm.team_name = %s
   GROUP BY tm.slot, p.pokedex_number, p.name, tm.nickname, p.base_stat_total
   ORDER BY tm.slot;
   ```

3. **Rating breakdown** (Part 2 query 5 for one team). The rating is derived, not stored, so it
   comes from the `team_rating` view in `create_tables.sql`. The page shows the four parts
   (base stats /40, defense /30, offense /20, type variety /10) and the total out of 100 (capped
   at 99).
   ```sql
   SELECT stat_pts, defense_pts, offense_pts, variety_pts, rating
   FROM team_rating
   WHERE username = %s AND team_name = %s;
   ```

4. **Weaknesses** (Part 2 query 6). Uses the `pokemon_defense` view, which already multiplies
   both of a dual type's multipliers. Lists the attacking types that hit more members for 2× or
   4× than the team resists. In MySQL a comparison is 1 or 0, so `SUM(d.multiplier > 1)`
   counts the members that are weak.
   ```sql
   SELECT d.attacking_type,
          SUM(d.multiplier > 1) AS members_weak,
          SUM(d.multiplier < 1) AS members_resist
   FROM team_member tm
   JOIN pokemon_defense d ON d.pokedex_number = tm.pokedex_number
   WHERE tm.username = %s AND tm.team_name = %s
   GROUP BY d.attacking_type
   HAVING SUM(d.multiplier > 1) > SUM(d.multiplier < 1)
   ORDER BY members_weak DESC, d.attacking_type;
   ```

The page also loads `SELECT name FROM pokemon ORDER BY name` to suggest names in the add and
swap boxes. Any exact name or Pokédex number still works there.

For hevin's sample team "Kanto Classics", these are the results of Part 2 queries 3, 5 and 6:
6 members, a rating of 76 (32.77 + 19.17 + 14.44 + 10), and weaknesses to Ground, Psychic,
Dark and Rock.

### How every edit runs (T3 to T7)

Each edit is a `POST` with the team name in a hidden form field. The edit runs as **one
transaction** in `run_edit()`:

1. Lock the team row. If no row comes back, the team doesn't exist or isn't this trainer's, so
   the request gets a 404.
   ```sql
   SELECT team_name FROM team
   WHERE username = %s AND team_name = %s
   FOR UPDATE;
   ```
2. Lock and read the team's members. Every slot check below uses these rows.
   ```sql
   SELECT slot, pokedex_number, nickname FROM team_member
   WHERE username = %s AND team_name = %s
   ORDER BY slot
   FOR UPDATE;
   ```
3. Run the edit's own statements (below), then `COMMIT`.

If the app turns the edit down (for example, the team is full) or MySQL rejects it, the whole
transaction is rolled back, so nothing is half-changed. Because the team row stays locked until
the commit, two edits to the same team (two tabs, or a double click) run one after the other.
They can't both claim the same open slot.

Some rules are also enforced by the schema as a backstop. The `team_member` primary key
`(username, team_name, slot)` allows only one Pokémon per slot, `CHECK (slot BETWEEN 1 AND 6)`
caps a team at six, and the foreign key on `pokedex_number` only allows real Pokémon.

The Pokémon box accepts an exact name or a Pokédex number, the same as the create-team box.
The name column's collation ignores case and accents.
```sql
SELECT pokedex_number, name FROM pokemon
WHERE name = %s OR pokedex_number = %s;
```

### T3. Add a Pokémon to the next open slot — `POST /team/add`

**Use case:** A trainer adds a Pokémon (and an optional nickname) to a team that has fewer than
six.

The lowest slot from 1 to 6 that isn't in the locked member rows is the next open slot. If all
six are taken, the add is turned down ("A team can only have 6 Pokémon."). A slot freed by a
removal gets filled first. A blank nickname is stored as NULL.
```sql
INSERT INTO team_member (username, team_name, slot, pokedex_number, nickname)
VALUES (%s, %s, %s, %s, %s);
```

### T4. Swap a member for a different Pokémon — `POST /team/swap`

**Use case:** A trainer replaces the Pokémon in one slot with another one, keeping the slot.

The slot has to have a member. The nickname belonged to the old Pokémon, so it's cleared.
```sql
UPDATE team_member SET pokedex_number = %s, nickname = NULL
WHERE username = %s AND team_name = %s AND slot = %s;
```

### T5. Move a member to another slot — `POST /team/move`

**Use case:** A trainer reorders the team by moving a member to a different slot.

- **Target slot is empty:** the row just changes slot.
  ```sql
  UPDATE team_member SET slot = %s
  WHERE username = %s AND team_name = %s AND slot = %s;
  ```
- **Target slot is taken:** the two members trade places. Because `slot` is part of the
  primary key, updating the rows one at a time would collide on the first update. There's also
  no spare slot to park one in, since the CHECK keeps slots between 1 and 6. So both rows are
  deleted and inserted again in each other's slot, using the values read in step 2, all in the
  same transaction.
  ```sql
  DELETE FROM team_member
  WHERE username = %s AND team_name = %s AND slot IN (%s, %s);

  INSERT INTO team_member (username, team_name, slot, pokedex_number, nickname)
  VALUES (%s, %s, %s, %s, %s),   -- member A into B's slot
         (%s, %s, %s, %s, %s);   -- member B into A's slot
  ```

Moving to the same slot, or to a slot outside 1 to 6, is turned down.

### T6. Remove a member (but not the last one) — `POST /team/remove`

**Use case:** A trainer takes a Pokémon off a team.

Teams are never empty: creating a team inserts its first Pokémon in the same transaction. To
keep it that way, if the locked rows from step 2 show only one member, the removal is turned
down. To get rid of a team entirely, the trainer deletes the whole team from the home page.
The other members keep their slots, and the gap becomes the next open slot for T3.
```sql
DELETE FROM team_member
WHERE username = %s AND team_name = %s AND slot = %s;
```

### T7. Set or clear a nickname — `POST /team/nickname`

**Use case:** A trainer gives a team member a nickname, or removes it.

The nickname is trimmed and can be at most 30 characters (`VARCHAR(30)`). Saving a blank
nickname sets it to NULL, which clears it. The `SELECT` afterwards checks the slot actually has
a member. `rowcount` alone can't tell, because it's also 0 when the nickname didn't change.
```sql
UPDATE team_member SET nickname = %s
WHERE username = %s AND team_name = %s AND slot = %s;

SELECT 1 FROM team_member
WHERE username = %s AND team_name = %s AND slot = %s;
```

## Accounts (Ryan Gao)

Code: `auth.py` (the `auth` blueprint), `templates/login.html`, `templates/register.html`, and
the tests in `tests/`.

Accounts are stored in `trainer`. The logged-in trainer's username is kept in Flask's signed
session cookie, and every query is parameterized (`%s`), so form input is never pasted into
the SQL text.

### A1. Register — `GET/POST /register`

**Use case:** A new visitor creates a trainer account.

A logged-in trainer who opens `/register` is sent home. On `POST` the username is trimmed and
must be 1 to 30 characters (`VARCHAR(30)`). The email is trimmed, lowercased, must contain `@`
and can be at most 255 characters. The password needs at least 8 characters and must match
the confirmation. Any problem re-renders the form with a 400 and keeps the username and email
filled in.

If the input is valid, one query looks for a trainer who already has that username or email.
An exact match on either gives "That username is taken." or "That email is already
registered."
```sql
SELECT username, email FROM trainer WHERE username = %s OR email = %s;
```

Then the trainer is inserted with a hashed password (see A5) and today's date, committed, and
sent to the login page with "Account created. Please log in."
```sql
INSERT INTO trainer (username, email, password_hash, join_date) VALUES (%s, %s, %s, %s);
```

The `INSERT` is wrapped in a `pymysql.err.IntegrityError` backstop. It catches two people
registering the same name at the same moment. It also catches a username that differs only in
case (`RYAN` when `ryan` exists): the collation ignores case, so the primary key rejects it even
though the exact comparison above didn't match. Either way the transaction is rolled back and
the form shows "That username or email is already registered."

### A2. Log in — `GET/POST /login`

**Use case:** A trainer signs in.

A logged-in trainer who opens `/login` is sent home. On `POST` one query fetches the stored
hash, and `check_password_hash` compares it with the password typed in.
```sql
SELECT username, password_hash FROM trainer WHERE username = %s;
```

- A wrong password and an unknown username get the same 401 and the same message, "Incorrect
  username or password.", so the form doesn't reveal which usernames exist. A stored value
  that isn't a Werkzeug hash counts as a failed login, not a 500.
- On success, `session.clear()` runs before the username is stored, so nothing from an
  earlier session carries over into the new one.
- The trainer is then sent to `?next=` only if it's a local path: it must start with `/`, must
  not start with `//`, and must not contain `\`. Anything else, like `//evil.example` or
  `https://evil.example`, goes to `/` instead.

### A3. Every request — `load_logged_in_trainer`

**Use case:** Each page knows who is logged in, and an account that no longer exists stops
working straight away.

Before every request, the username in the session is looked up again and the row goes in
`g.user`. Guests get `g.user = None`.
```sql
SELECT username, email, join_date FROM trainer WHERE username = %s;
```
If the trainer has been deleted since logging in, no row comes back, so the session is
cleared and the request carries on as a guest. A protected page then redirects to the login
page.

### A4. Log out, and pages that need a login

**Use case:** A trainer signs out, and guests are kept out of trainer-only pages.

`/logout` (GET or POST) clears the whole session and sends the trainer to the login page with
"You have been logged out."

`login_required` guards the routes that need a trainer: `POST /teams/new` and
`POST /teams/delete` in `app.py`, and `GET /team` plus `POST /team/add`, `/team/swap`,
`/team/move`, `/team/remove` and `/team/nickname` in `teams.py`. For a guest:

- A `GET` redirects to `/login?next=<the page>`, using `request.full_path` when there's a query
  string and `request.path` otherwise, so `/team?name=Rain Dance` comes back to the same team
  after logging in.
- Any other method, such as a form `POST`, redirects to `/login` with no `next`. Those URLs only
  accept `POST`, so sending the browser back to one with a `GET` after login would be a 405.

`login_required` only checks that someone is logged in. Each team query also filters on
`g.user["username"]`, so another trainer's team simply isn't found (a 404, see the team page
section above).

### A5. How passwords are stored

Passwords are never stored as typed. We use Werkzeug's `generate_password_hash`, which defaults
to scrypt, instead of a fast unsalted hash like MD5.

- **Unsalted MD5:** the same password always gives the same hash. Two trainers with the same
  password would have identical rows, and one precomputed table cracks every account that uses
  a common password. MD5 is also fast to compute, so a GPU can test billions of guesses per
  second against a leaked table.
- **Werkzeug scrypt:** every hash gets its own random salt, so identical passwords produce
  different hashes. scrypt is also deliberately slow and memory-hungry, which makes each guess
  expensive. The method, salt and hash are stored together as one string,
  `scrypt:32768:8:1$<salt>$<hash>`, around 160 characters. That's why
  `trainer.password_hash` is `VARCHAR(255)` rather than the old bcrypt-sized `CHAR(60)`.

The three sample trainers (hevin, ryan and dylan) share the demo-only password
`FetchDemo2026`. Each has its own scrypt hash in `sql/insert_data.sql`.

### A6. Tests

The tests use Python's `unittest` and run the real `app.py`, `auth.py` and `teams.py` against a
separate MySQL database, `pokedex_test`. They never touch the `pokedex` database we develop
with. From the repo root:
```
python -m unittest discover -s tests -v
```
`tests/base.py` reads the connection settings from `.env` but always sets `DB_NAME` to
`pokedex_test`. Each run rebuilds that database from `sql/create_tables.sql` and
`sql/insert_data.sql`, leaving out their `DROP DATABASE`, `CREATE DATABASE` and `USE` lines.
Before any `DROP` or `DELETE`, it checks that the active database really is `pokedex_test` and
stops if it isn't. Every test starts from a fresh copy of the sample data (29 Pokémon, 3
trainers, 4 teams).

Coverage:
- **Accounts** (`test_accounts.py`): registration and its validation, duplicate username and
  email, login, the shared error message, SQL injection, safe `next` paths, a fresh session,
  logout, the `login_required` redirects, a deleted trainer losing their login, and HTML
  escaping of usernames.
- **Team page** (`test_team_page.py`): viewing a team (Kanto Classics' rating of 76), add, swap,
  move, remove and nickname, including their error cases, and a 404 for a team that doesn't
  exist or belongs to someone else.
- **Home page and Pokédex** (`test_home_and_pokedex.py`): creating and deleting teams, name,
  number and filter searches with their error messages, and the Pokémon page.
