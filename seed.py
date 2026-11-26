# Loads the full Pokédex from PokéAPI (https://pokeapi.co) into our tables. Run it right after
# sql/create_tables.sql, in place of the Pokémon data in sql/insert_data.sql:
#   python seed.py
# So far it loads the generations, the types and the type chart.

import json
import pathlib
import time
import urllib.request

from dotenv import load_dotenv

from db import get_db

load_dotenv()  # same DB settings as the app

API = "https://pokeapi.co/api/v2/"
CACHE = pathlib.Path(__file__).parent / ".pokeapi_cache"

# Extra types the API lists that aren't one of the 18 a Pokémon can have
SKIP_TYPES = {"unknown", "shadow", "stellar"}


def fetch(path):
    # One cached JSON file per request, so a rerun reads from disk instead of downloading again
    cached = CACHE / (path.strip("/").replace("/", "_").replace("?", "_") + ".json")
    if cached.exists():
        return json.loads(cached.read_text())

    req = urllib.request.Request(API + path, headers={"User-Agent": "fetch-em-all-seed"})
    with urllib.request.urlopen(req) as resp:
        data = json.load(resp)
    CACHE.mkdir(exist_ok=True)
    cached.write_text(json.dumps(data))
    time.sleep(0.1)  # short pause between downloads so we go easy on PokéAPI
    return data


def title(slug):
    # API names are slugs like "fire" or "kanto"
    return slug.replace("-", " ").title()


def load_generations(cur):
    rows = []
    for g in fetch("generation/?limit=100")["results"]:
        data = fetch(f"generation/{g['name']}")
        rows.append((data["id"], title(data["main_region"]["name"])))
    cur.executemany("INSERT INTO generation (gen_number, region) VALUES (%s, %s)", rows)
    return len(rows)


def load_types(cur):
    names = [t["name"] for t in fetch("type/?limit=100")["results"] if t["name"] not in SKIP_TYPES]
    cur.executemany("INSERT INTO type (type_name) VALUES (%s)", [(title(n),) for n in names])

    # Every pair starts at 1x, since damage_relations only lists the ones that aren't neutral
    chart = {(a, d): 1.0 for a in names for d in names}
    for a in names:
        relations = fetch(f"type/{a}")["damage_relations"]
        for key, multiplier in (("double_damage_to", 2.0), ("half_damage_to", 0.5), ("no_damage_to", 0.0)):
            for d in relations[key]:
                if d["name"] in names:
                    chart[(a, d["name"])] = multiplier
    cur.executemany(
        "INSERT INTO effectiveness (attacking_type, defending_type, multiplier) VALUES (%s, %s, %s)",
        [(title(a), title(d), m) for (a, d), m in chart.items()],
    )
    return len(names), len(chart)


def main():
    with get_db() as conn, conn.cursor() as cur:
        # A database that already has data would just hit duplicate keys
        cur.execute("SELECT COUNT(*) AS n FROM type")
        if cur.fetchone()["n"]:
            raise SystemExit("The tables already have data. Run sql/create_tables.sql first.")

        generations = load_generations(cur)
        types, chart_rows = load_types(cur)
        conn.commit()

    print(f"Loaded {generations} generations, {types} types and {chart_rows} type chart rows")


if __name__ == "__main__":
    main()
