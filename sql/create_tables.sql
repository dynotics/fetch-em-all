-- Fetch 'Em All: Pokédex + Team Builder
-- Part 2, item 2: CREATE TABLE statements
-- Ryan Gao, Hevin Amin, Dylan Chin

-- Starts from scratch each run (drops the old pokedex database if there is one)
DROP DATABASE IF EXISTS pokedex;
CREATE DATABASE pokedex CHARACTER SET utf8mb4;
USE pokedex;

CREATE TABLE generation (
    gen_number  TINYINT UNSIGNED PRIMARY KEY,
    region      VARCHAR(30) NOT NULL UNIQUE,
    CHECK (gen_number >= 1)
);

CREATE TABLE type (
    type_name   VARCHAR(20) PRIMARY KEY
);

CREATE TABLE ability (
    ability_name VARCHAR(50) PRIMARY KEY,
    description  VARCHAR(255)
);

-- base_stats (composite in the ER diagram) is split into its six stats, and
-- base_stat_total is a generated column so it always matches them. gen_number
-- comes from introduced_in, NOT NULL since every Pokémon has a generation.
CREATE TABLE pokemon (
    pokedex_number  SMALLINT UNSIGNED PRIMARY KEY,
    name            VARCHAR(50)  NOT NULL UNIQUE,
    height          DECIMAL(4,1) NOT NULL,      -- metres
    weight          DECIMAL(5,1) NOT NULL,      -- kilograms
    hp              TINYINT UNSIGNED NOT NULL,
    attack          TINYINT UNSIGNED NOT NULL,
    defense         TINYINT UNSIGNED NOT NULL,
    sp_attack       TINYINT UNSIGNED NOT NULL,
    sp_defense      TINYINT UNSIGNED NOT NULL,
    speed           TINYINT UNSIGNED NOT NULL,
    base_stat_total SMALLINT UNSIGNED
        AS (hp + attack + defense + sp_attack + sp_defense + speed) STORED,
    gen_number      TINYINT UNSIGNED NOT NULL,
    FOREIGN KEY (gen_number) REFERENCES generation(gen_number),
    CHECK (height > 0 AND weight > 0),
    CHECK (hp > 0 AND attack > 0 AND defense > 0
           AND sp_attack > 0 AND sp_defense > 0 AND speed > 0)
);

-- has_type from the ER diagram. type_slot is 1 for the primary type and 2 for the secondary one.
CREATE TABLE pokemon_type (
    pokedex_number  SMALLINT UNSIGNED NOT NULL,
    type_name       VARCHAR(20) NOT NULL,
    type_slot       TINYINT UNSIGNED NOT NULL,
    PRIMARY KEY (pokedex_number, type_name),
    UNIQUE (pokedex_number, type_slot),         -- with the CHECK below, at most 2 types per Pokémon (the app will make sure there's at least 1)
    FOREIGN KEY (pokedex_number) REFERENCES pokemon(pokedex_number),
    FOREIGN KEY (type_name)      REFERENCES type(type_name),
    CHECK (type_slot IN (1, 2))
);

-- can_have from the ER diagram (is_hidden is TRUE for the Pokémon's hidden ability)
CREATE TABLE pokemon_ability (
    pokedex_number  SMALLINT UNSIGNED NOT NULL,
    ability_name    VARCHAR(50) NOT NULL,
    is_hidden       BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (pokedex_number, ability_name),
    FOREIGN KEY (pokedex_number) REFERENCES pokemon(pokedex_number),
    FOREIGN KEY (ability_name)   REFERENCES ability(ability_name)
);

-- The type chart: how much damage an attack of attacking_type does to a Pokémon of defending_type
CREATE TABLE effectiveness (
    attacking_type  VARCHAR(20) NOT NULL,
    defending_type  VARCHAR(20) NOT NULL,
    multiplier      DECIMAL(2,1) NOT NULL,
    PRIMARY KEY (attacking_type, defending_type),
    FOREIGN KEY (attacking_type) REFERENCES type(type_name),
    FOREIGN KEY (defending_type) REFERENCES type(type_name),
    CHECK (multiplier IN (0.0, 0.5, 1.0, 2.0))
);

-- evolves_into from the ER diagram. A Pokémon evolves from at most one other
-- Pokémon (the arrow on the from side), so to_pokedex alone is the key. Eevee
-- still works since it can be from_pokedex on several rows.
CREATE TABLE evolution (
    to_pokedex      SMALLINT UNSIGNED PRIMARY KEY,
    from_pokedex    SMALLINT UNSIGNED NOT NULL,
    method          VARCHAR(40) NOT NULL,
    min_level       TINYINT UNSIGNED NULL,
    FOREIGN KEY (to_pokedex)   REFERENCES pokemon(pokedex_number),
    FOREIGN KEY (from_pokedex) REFERENCES pokemon(pokedex_number),
    CHECK (to_pokedex <> from_pokedex),
    CHECK (min_level IS NULL OR min_level BETWEEN 1 AND 100)
);

-- User accounts for the web app
CREATE TABLE trainer (
    username        VARCHAR(30)  PRIMARY KEY,
    email           VARCHAR(255) NOT NULL UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,      -- werkzeug hashes (scrypt is ~160 characters)
    join_date       DATE NOT NULL
);

-- Weak entity owned by trainer (owns), so the key is username + team_name, and
-- deleting a trainer deletes their teams. The derived rating isn't stored, see
-- the team_rating view at the bottom.
CREATE TABLE team (
    username        VARCHAR(30) NOT NULL,
    team_name       VARCHAR(50) NOT NULL,
    created_date    DATE NOT NULL,
    PRIMARY KEY (username, team_name),
    FOREIGN KEY (username) REFERENCES trainer(username) ON DELETE CASCADE
);

-- Weak entity of team (includes), keyed by slot, so the same Pokémon can be on
-- a team twice. pokedex_number is is_species, NOT NULL since each slot holds one Pokémon.
CREATE TABLE team_member (
    username        VARCHAR(30) NOT NULL,
    team_name       VARCHAR(50) NOT NULL,
    slot            TINYINT UNSIGNED NOT NULL,
    pokedex_number  SMALLINT UNSIGNED NOT NULL,
    nickname        VARCHAR(30) NULL,
    PRIMARY KEY (username, team_name, slot),    -- with the CHECK below, at most 6 members (the app will make sure there's at least 1)
    FOREIGN KEY (username, team_name) REFERENCES team(username, team_name) ON DELETE CASCADE,
    FOREIGN KEY (pokedex_number) REFERENCES pokemon(pokedex_number),
    CHECK (slot BETWEEN 1 AND 6)
);

-- Views for the values we compute instead of storing

-- How much damage each attacking type does to each Pokémon. For dual types we
-- multiply both multipliers, so you can get 0, 0.25, 0.5, 1, 2 or 4.
CREATE VIEW pokemon_defense AS
SELECT t1.pokedex_number,
       e1.attacking_type,
       e1.multiplier * COALESCE(e2.multiplier, 1.0) AS multiplier
FROM pokemon_type t1
JOIN effectiveness e1
     ON e1.defending_type = t1.type_name
LEFT JOIN pokemon_type t2
     ON t2.pokedex_number = t1.pokedex_number AND t2.type_slot = 2
LEFT JOIN effectiveness e2
     ON e2.defending_type = t2.type_name AND e2.attacking_type = e1.attacking_type
WHERE t1.type_slot = 1;

-- The derived team rating, out of 100 (capped at 99):
--   stats   40 * min(avg base_stat_total / 600, 1)
--   defense 30 * (types resisted - types weak to + T) / 2T     (T = number of types)
--   offense 20 * (types hit super effectively by a member's type) / T
--   variety 10 * min(distinct types on team / 6, 1)
CREATE VIEW team_rating AS
WITH
n_types AS (SELECT COUNT(*) AS t FROM type),
members AS (
    SELECT tm.username, tm.team_name, tm.pokedex_number, p.base_stat_total
    FROM team_member tm
    JOIN pokemon p ON p.pokedex_number = tm.pokedex_number
),
stat_part AS (
    SELECT username, team_name, 40 * LEAST(AVG(base_stat_total) / 600, 1) AS pts
    FROM members GROUP BY username, team_name
),
def_by_type AS (
    SELECT m.username, m.team_name, d.attacking_type,
           SUM(d.multiplier > 1) AS weak, SUM(d.multiplier < 1) AS resist
    FROM members m
    JOIN pokemon_defense d ON d.pokedex_number = m.pokedex_number
    GROUP BY m.username, m.team_name, d.attacking_type
),
def_part AS (
    SELECT username, team_name,
           30 * (SUM(resist > weak) - SUM(weak > resist) + (SELECT t FROM n_types))
              / (2 * (SELECT t FROM n_types)) AS pts
    FROM def_by_type GROUP BY username, team_name
),
off_part AS (
    SELECT m.username, m.team_name,
           20 * COUNT(DISTINCT e.defending_type) / (SELECT t FROM n_types) AS pts
    FROM members m
    JOIN pokemon_type pt ON pt.pokedex_number = m.pokedex_number
    JOIN effectiveness e ON e.attacking_type = pt.type_name AND e.multiplier = 2.0
    GROUP BY m.username, m.team_name
),
var_part AS (
    SELECT m.username, m.team_name,
           10 * LEAST(COUNT(DISTINCT pt.type_name) / 6, 1) AS pts
    FROM members m
    JOIN pokemon_type pt ON pt.pokedex_number = m.pokedex_number
    GROUP BY m.username, m.team_name
)
SELECT t.username, t.team_name,
       ROUND(COALESCE(s.pts, 0), 5) AS stat_pts,
       ROUND(COALESCE(d.pts, 0), 5) AS defense_pts,
       ROUND(COALESCE(o.pts, 0), 5) AS offense_pts,
       ROUND(COALESCE(v.pts, 0), 5) AS variety_pts,
       LEAST(99, ROUND(COALESCE(s.pts, 0) + COALESCE(d.pts, 0)
                     + COALESCE(o.pts, 0) + COALESCE(v.pts, 0))) AS rating
FROM team t
LEFT JOIN stat_part s ON s.username = t.username AND s.team_name = t.team_name
LEFT JOIN def_part  d ON d.username = t.username AND d.team_name = t.team_name
LEFT JOIN off_part  o ON o.username = t.username AND o.team_name = t.team_name
LEFT JOIN var_part  v ON v.username = t.username AND v.team_name = t.team_name;
