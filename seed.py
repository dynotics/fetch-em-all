# Loads the full Pokédex from PokéAPI (https://pokeapi.co) into our tables. Run it right after
# sql/create_tables.sql, in place of the Pokémon data in sql/insert_data.sql:
#   python seed.py
# It loads the generations, the types, the type chart, the abilities, every Pokémon (default
# forms, with their types and abilities), the evolutions and the Part 2 sample trainers + teams.

import json
import pathlib
import time
import urllib.request

from dotenv import load_dotenv

from db import get_db

load_dotenv()  # same DB settings as the app

API = "https://pokeapi.co/api/v2/"
CACHE = pathlib.Path(__file__).parent / ".pokeapi_cache"
PART2_DATA = pathlib.Path(__file__).parent / "sql" / "insert_data.sql"

# Extra types the API lists that aren't one of the 18 a Pokémon can have
SKIP_TYPES = {"unknown", "shadow", "stellar"}

# A Pokémon's response is 300-400 KB (mostly its move list), so for those we only cache the
# fields we use
SPECIES_FIELDS = ("id", "names", "generation", "varieties")
POKEMON_FIELDS = ("height", "weight", "stats", "types", "abilities")

GENDERS = {1: "female", 2: "male"}  # how evolution_details codes gender


def fetch(path, keep=None):
    # One cached JSON file per request, so a rerun reads from disk instead of downloading again
    cached = CACHE / (path.strip("/").replace("/", "_").replace("?", "_") + ".json")
    if cached.exists():
        return json.loads(cached.read_text())

    req = urllib.request.Request(API + path, headers={"User-Agent": "fetch-em-all-seed"})
    with urllib.request.urlopen(req) as resp:
        data = json.load(resp)
    if keep:
        data = {k: data[k] for k in keep}
    CACHE.mkdir(exist_ok=True)
    cached.write_text(json.dumps(data))
    time.sleep(0.1)  # short pause between downloads so we go easy on PokéAPI
    return data


def title(slug):
    # API names are slugs like "fire" or "kanto"
    return slug.replace("-", " ").title()


def url_id(url):
    # API links end in the id, like .../generation/3/
    return int(url.rstrip("/").rsplit("/", 1)[1])


def english(entries, key):
    # The API's text comes as a list with an entry per language (and per game for in-game text,
    # oldest first, so the last English one is the newest)
    texts = [e[key] for e in entries if e["language"]["name"] == "en"]
    return texts[-1] if texts else None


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


def load_abilities(cur):
    # Returns the API's slug for each ability -> the name we stored, for load_pokemon()
    rows, kept, names = [], {}, {}
    for a in fetch("ability/?limit=1000")["results"]:
        data = fetch(f"ability/{a['name']}")
        if not data["is_main_series"]:  # spin-off games only
            continue
        name = english(data["names"], "name") or title(data["name"])
        # A few abilities share an English name (As One has a Glastrier and a Spectrier version)
        # and ability_name is the key, so the first one wins
        if name.casefold() not in kept:
            kept[name.casefold()] = name
            # The in-game text reads plainer than short_effect (battle math like "1.5x damage at
            # 1/3 max HP"). split() + join tidies the line breaks older games' text has.
            text = english(data["flavor_text_entries"], "flavor_text") or english(data["effect_entries"], "short_effect")
            rows.append((name, " ".join(text.split()) if text else None))
        names[data["name"]] = kept[name.casefold()]

    cur.executemany("INSERT INTO ability (ability_name, description) VALUES (%s, %s)", rows)
    return names


def load_pokemon(cur, ability_names):
    pokemon, types, abilities, unknown = [], [], [], []
    for s in fetch("pokemon-species/?limit=2000")["results"]:
        species = fetch(f"pokemon-species/{s['name']}", keep=SPECIES_FIELDS)
        # Default form only, so no regional, Mega or other alternate forms
        default = next(v["pokemon"]["name"] for v in species["varieties"] if v["is_default"])
        data = fetch(f"pokemon/{default}", keep=POKEMON_FIELDS)
        number = species["id"]
        stats = {st["stat"]["name"]: st["base_stat"] for st in data["stats"]}

        pokemon.append((
            number, english(species["names"], "name"),
            data["height"] / 10, data["weight"] / 10,  # the API has decimetres + hectograms
            stats["hp"], stats["attack"], stats["defense"],
            stats["special-attack"], stats["special-defense"], stats["speed"],
            url_id(species["generation"]["url"]),
        ))
        types += [(number, title(t["type"]["name"]), t["slot"]) for t in data["types"]]

        listed = set()
        for a in data["abilities"]:
            name = ability_names.get(a["ability"]["name"])
            if name is None:
                unknown.append(f"{number} {a['ability']['name']}")
            elif name not in listed:  # (pokedex_number, ability_name) is the key
                listed.add(name)
                abilities.append((number, name, a["is_hidden"]))

    cur.executemany(
        "INSERT INTO pokemon (pokedex_number, name, height, weight, hp, attack, defense, "
        "sp_attack, sp_defense, speed, gen_number) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        pokemon,
    )
    cur.executemany("INSERT INTO pokemon_type (pokedex_number, type_name, type_slot) VALUES (%s, %s, %s)", types)
    cur.executemany("INSERT INTO pokemon_ability (pokedex_number, ability_name, is_hidden) VALUES (%s, %s, %s)", abilities)
    if unknown:
        print("Skipped abilities that aren't in the ability table:", ", ".join(unknown))
    return len(pokemon)


def evolution_method(d):
    # Turns an evolution_details entry into the Part 2 style: "level-up" (with min_level set),
    # "use-item: Thunder Stone" or "friendship (day)", plus a few extras for the odd ones
    trigger = d["trigger"]["name"]
    suffix = ""
    if d.get("time_of_day"):
        suffix += f" ({d['time_of_day'].replace('-', ' ')})"  # "full-moon" for Ursaluna
    if d.get("gender"):
        suffix += f" ({GENDERS[d['gender']]})"

    if d.get("min_level"):
        # The Pokémon page shows these as "Level 16" plus the suffix, so they all start with level-up
        return ("level-up in battle" if trigger == "in-battle-level-up" else "level-up") + suffix
    if trigger == "use-item":
        return f"use-item: {title(d['item']['name'])}" + suffix
    if trigger == "trade":
        if d.get("held_item"):
            return f"trade: holding {title(d['held_item']['name'])}"
        if d.get("trade_species"):
            return f"trade: for {title(d['trade_species']['name'])}"
        return "trade"
    if trigger == "level-up":
        parts = []
        if d.get("min_happiness"):
            parts.append("friendship")
        if d.get("known_move"):
            parts.append(f"knows {title(d['known_move']['name'])}")
        if d.get("known_move_type"):
            parts.append(f"knows a {title(d['known_move_type']['name'])} move")
        if d.get("held_item"):
            parts.append(f"holding {title(d['held_item']['name'])}")
        if d.get("location"):
            parts.append(f"at {title(d['location']['name'])}")
        if d.get("party_species"):
            parts.append(f"with {title(d['party_species']['name'])} in the party")
        if d.get("min_steps"):
            parts.append(f"after {d['min_steps']} steps")
        return (" + ".join(parts) or "level-up") + suffix

    # One-off triggers, like "three-critical-hits" (Sirfetch'd) or "use-move" (Annihilape)
    text = trigger.replace("-", " ")
    if d.get("used_move"):
        text += f": {title(d['used_move']['name'])}"
    if d.get("held_item"):
        text += f" holding {title(d['held_item']['name'])}"
    return text + suffix


def load_evolutions(cur):
    rows = []

    def walk(node):
        for kid in node["evolves_to"]:
            details = kid["evolution_details"]
            # Some evolutions list a method per game (Leafeon has 8) and the API marks the default
            d = next((x for x in details if x.get("is_default")), details[0] if details else None)
            # PokéAPI puts Manaphy under Phione with no details, but neither one evolves into
            # the other
            if d:
                rows.append((url_id(kid["species"]["url"]), url_id(node["species"]["url"]),
                             evolution_method(d)[:40], d.get("min_level")))  # method is VARCHAR(40)
            walk(kid)

    for c in fetch("evolution-chain/?limit=1000")["results"]:
        walk(fetch(f"evolution-chain/{url_id(c['url'])}")["chain"])
    cur.executemany(
        "INSERT INTO evolution (to_pokedex, from_pokedex, method, min_level) VALUES (%s, %s, %s, %s)", rows
    )
    return len(rows)


def load_sample_teams(cur):
    # Puts the Part 2 sample trainers, teams and members back so there's something to demo (every
    # Pokédex number they use is in the full data). Reads them from sql/insert_data.sql, so the
    # sample accounts stay in one place.
    text = PART2_DATA.read_text()
    counts = []
    for table in ("trainer", "team", "team_member"):
        start = text.index(f"INSERT INTO {table} (")
        counts.append(cur.execute(text[start:text.index(";", start)]))
    return counts


def main():
    with get_db() as conn, conn.cursor() as cur:
        # A database that already has data would hit duplicate keys
        cur.execute("SELECT COUNT(*) AS n FROM type")
        if cur.fetchone()["n"]:
            raise SystemExit("The tables already have data. Run sql/create_tables.sql first.")

        generations = load_generations(cur)
        types, chart_rows = load_types(cur)
        ability_names = load_abilities(cur)
        pokemon = load_pokemon(cur, ability_names)
        evolutions = load_evolutions(cur)
        trainers, teams, members = load_sample_teams(cur)
        conn.commit()

    print(f"Loaded {generations} generations, {types} types, {chart_rows} type chart rows, "
          f"{len(set(ability_names.values()))} abilities, {pokemon} Pokémon, {evolutions} evolutions "
          f"and {trainers} sample trainers with {teams} teams ({members} members)")


if __name__ == "__main__":
    main()
