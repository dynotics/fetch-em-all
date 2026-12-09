# fetch-em-all
Fetch 'Em All: a Pokédex & team builder by Ryan Gao, Hevin Amin and Dylan Chin

Guests can search the Pokédex and open any Pokémon's page. Trainers who register and log in can
also build teams of up to six Pokémon and see each team's rating and type weaknesses. Every use
case and the queries it runs are in `docs/use_cases_and_queries.md`.

## Setup
1. Install MySQL and start it (on a Mac: `brew install mysql`, then `brew services start mysql`)
2. Load the database (press Enter at the password prompt if root has no password):
   ```
   mysql -u root -p < sql/create_tables.sql
   mysql -u root -p < sql/insert_data.sql
   ```
   That's the sample data with 29 Pokémon. For all 1,025, load `create_tables.sql` and then run
   `python seed.py` (after steps 3 and 4) instead of loading `insert_data.sql`. The first run
   downloads everything from PokéAPI and caches it in `.pokeapi_cache/`. Or load our final
   database (all 1,025 Pokémon plus the sample trainers and teams) from the backup in the
   hand-in zip: `mysql -u root -p < fetch_em_all_backup.sql`
3. Make a virtual environment and install the packages:
   ```
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and fill in your MySQL password and a `SECRET_KEY`
5. Run it with `flask --app app run --debug --port 5001` and open http://127.0.0.1:5001 (on Macs, for me AirPlay already uses port 5000)
6. Register a trainer, or log in as one of the sample trainers (hevin, ryan or dylan) with the
   demo password from A5 in the use cases doc

## Tests
```
python -m unittest discover -s tests -v
```
The 49 tests run against a separate `pokedex_test` database, so they never touch `pokedex`.
A6 in the use cases doc has the details.

## Files
- `README.md`: this file. Setup, tests, the file list, who did what and our evaluation.
- `app.py`: the Flask app. The guest and trainer home pages, the Pokédex search with its filters
  and pages, each Pokémon's page with its Add To Team form, and creating and deleting teams. It
  also registers the `auth` and `teams` blueprints.
- `auth.py`: registering, logging in and out, looking up the logged-in trainer on every request,
  and the `login_required` check.
- `teams.py`: the team page (members, rating and weaknesses) and its edits: add, swap, move,
  remove and nickname, each as one transaction.
- `db.py`: opens a MySQL connection (PyMySQL, rows as dicts, autocommit off) with the settings
  from `.env`.
- `seed.py`: loads all 1,025 Pokémon from PokéAPI with their types, abilities and evolutions,
  the full type chart, and the Part 2 sample trainers and teams.
- `requirements.txt`: the Python packages.
- `.env.example`: a template for `.env` (the database settings and the session `SECRET_KEY`).
- `.gitignore`: keeps `.env`, the venv and the PokéAPI cache out of git.
- `sql/create_tables.sql`: creates the `pokedex` database, its 11 tables and the
  `pokemon_defense` and `team_rating` views.
- `sql/insert_data.sql`: the sample data. 29 Pokémon with their types, abilities and
  evolutions, the generations, types and type chart, and 3 trainers with 4 teams.
- `sql/queries.sql`: our Part 2 queries with their results.
- `fetch_em_all_backup.sql` (in the hand-in zip, not in git): a mysqldump of our final database
  with every table, view and row. Loading it recreates `pokedex`.
- `docs/use_cases_and_queries.md`: every use case and the queries it runs.
- `docs/relational_schema.pdf`: our relational schema diagram.
- `templates/base.html`: the layout every page uses. The header with the log in, register and
  log out links, the flash messages and the pixel icons.
- `templates/index.html`: the guest home page (the Pokédex search).
- `templates/home.html`: the trainer home page. My teams, the new team form and the Pokédex
  search.
- `templates/search.html`: the search box, filters, Pokémon grid and page links, shared by both
  home pages.
- `templates/pokemon.html`: a Pokémon's page. Its info with type badges, base stat bars,
  abilities, evolution chain, type matchups and the Add To Team form.
- `templates/team.html`: a team's page. The six slots with their edit forms, the rating bars
  and the weaknesses table.
- `templates/login.html`, `templates/register.html`: the log in and register forms.
- `static/style.css`: every style on the site (the pixel-art look).
- `static/sprites/`: a sprite for each Pokémon, named by Pokédex number (1,025 PNGs).
- `static/fonts/Jersey10-Regular.ttf`, `static/fonts/OFL.txt`: the pixel font and its license.
- `tests/base.py`: the test setup. It rebuilds `pokedex_test` from the SQL files and gives each
  test a fresh copy of the sample data.
- `tests/test_accounts.py`, `tests/test_home_and_pokedex.py`, `tests/test_team_page.py`: the
  49 tests.

## Who did what (Part 3)
**Dylan Chin**
- Set up the Flask app on main (`app.py`, `db.py`) and the page layout.
- Built the Pokédex search with its filters and pages, and the guest and trainer home pages.
- Rebuilt the Pokémon page on our Part 2 tables, starting from Hevin's prototype and their
  recursive evolution query, and added the Add To Team form to it.
- Hooked Ryan's login into the app: the log in, register and log out links in the header, and
  our layout on the login and register pages.
- Built creating and deleting teams.
- Wrote `seed.py`, which loads all 1,025 Pokémon from PokéAPI, and added the sprites.
- Restyled the whole site as pixel art, including the team page.
- Merged everyone's branches into main.
- Wrote the Pokédex and teams list section of the use cases doc, and this README.

**Hevin Amin**
- Wrote the first prototype of the Flask app on the `hevin` branch: a search page, a Pokémon
  page with the recursive evolution query our final Pokémon page is built on, a team builder,
  team analysis queries, and its own templates and CSS.
- Moved the team page onto our Part 2 tables in `teams.py`. It shows a team's rating from the
  `team_rating` view and its weaknesses from Part 2 query 6, and it adds, swaps, moves, removes
  and nicknames members, each as one transaction that locks the team first.
- Wrote the team page section of the use cases doc.

**Ryan Gao**
- Built the accounts system in `auth.py` and the register and log in pages: registering,
  logging in and out, loading the logged-in trainer on every request, and the `login_required`
  check, with scrypt password hashes and parameterized queries.
- Changed the schema to fit longer password hashes, gave the sample trainers real hashes for
  the demo, and fixed the login redirect after a form post.
- Wrote the 49 tests in `tests/`, which run the accounts, the home page and Pokédex, and the
  team page against a separate test database.
- Wrote the accounts section of the use cases doc.

## Evaluation
**What works:** every use case in the use cases doc, for guests and for trainers. All 49 tests
pass, including the error cases: bad search filters, a seventh Pokémon, removing a team's last
member, someone else's team, wrong passwords and SQL injection attempts.

**Limitations:**
- The sample data only has 29 Pokémon. The full Pokédex needs `seed.py` and an internet
  connection the first time.
- Teams can't be renamed, and there's no way to change a password or delete an account.
- The team rating is our own 40/30/20/10 formula from the proposal, so it's a rough guide.
- Only each Pokémon's default form is loaded (no Mega or regional forms).
