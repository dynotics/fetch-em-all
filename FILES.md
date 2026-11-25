# Files in the application

| File | What's in it |
|---|---|
| `app.py` | Entry point. Creates the Flask app, registers the three blueprints, home page route, 403/404 error pages. |
| `db.py` | Database helpers: one MySQL connection per request, `query()` for SELECTs, `execute()` for writes. All SQL uses parameterized (prepared) statements. |
| `auth.py` | Register, log in, log out, and the `login_required` decorator. Passwords are stored as salted hashes. |
| `pokedex.py` | Pokédex list/search page and the Pokémon detail page (stats, abilities, evolution chain, type matchups, "Add to team" form). |
| `teams.py` | Team list, create/rename/delete team, the team page, and all team editing: add, swap Pokémon, reorder (swap slots), remove, nickname and ability. Every edit runs in one transaction with the team row locked. |
| `team_analysis.py` | SQL for the team weakness matrix, weakness summary and type coverage, plus the 0–100 team rating and improvement tips. |
| `schema.sql` | CREATE TABLE statements: keys, foreign keys, CHECK constraints, indexes. |
| `seed.sql` | Sample data: 18 types, the full 18×18 type chart, 31 Pokémon, abilities, evolutions, 3 users, 4 teams. |
| `templates/base.html` | Shared page layout and navigation bar. |
| `templates/macros.html` | Jinja macros for the colored type badges. |
| `templates/home.html` | Home page: site counts and recent public teams. |
| `templates/auth.html` | Login and register form. |
| `templates/pokedex.html` | Pokédex search page. |
| `templates/pokemon.html` | Pokémon detail page. |
| `templates/teams.html` | "My teams" page and the new-team form. |
| `templates/team.html` | Team page: member cards with edit controls, team rating, weakness table, coverage. |
| `templates/error.html` | 403/404 page. |
| `static/style.css` | All styling, including type colors. |
| `README.md` | How to set up and run. |
