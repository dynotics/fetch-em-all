-- Fetch 'Em All: Pokédex Web Database Application
-- Schema (MySQL 8 / MariaDB 10.5+)

DROP DATABASE IF EXISTS fetch_em_all;
CREATE DATABASE fetch_em_all CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE fetch_em_all;

-- Registered users of the site
CREATE TABLE Users (
    user_id        INT AUTO_INCREMENT PRIMARY KEY,
    username       VARCHAR(30)  NOT NULL UNIQUE,
    password_hash  VARCHAR(255) NOT NULL,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- The 18 elemental types
CREATE TABLE Types (
    type_name  VARCHAR(10) PRIMARY KEY
);

-- Full 18 x 18 damage chart: attacking type vs. defending type
CREATE TABLE TypeEffectiveness (
    attacking_type  VARCHAR(10)  NOT NULL,
    defending_type  VARCHAR(10)  NOT NULL,
    multiplier      DECIMAL(2,1) NOT NULL,          -- 0.0, 0.5, 1.0, 2.0
    PRIMARY KEY (attacking_type, defending_type),
    FOREIGN KEY (attacking_type) REFERENCES Types(type_name),
    FOREIGN KEY (defending_type) REFERENCES Types(type_name),
    CHECK (multiplier IN (0.0, 0.5, 1.0, 2.0))
);

CREATE TABLE Pokemon (
    dex_no      INT PRIMARY KEY,
    name        VARCHAR(30)  NOT NULL UNIQUE,
    generation  TINYINT      NOT NULL,
    hp          SMALLINT     NOT NULL,
    attack      SMALLINT     NOT NULL,
    defense     SMALLINT     NOT NULL,
    sp_attack   SMALLINT     NOT NULL,
    sp_defense  SMALLINT     NOT NULL,
    speed       SMALLINT     NOT NULL,
    height_m    DECIMAL(4,1) NOT NULL,
    weight_kg   DECIMAL(5,1) NOT NULL,
    CHECK (generation BETWEEN 1 AND 9)
);

-- A Pokémon has one or two types (slot 1 = primary, slot 2 = secondary)
CREATE TABLE PokemonType (
    dex_no     INT         NOT NULL,
    slot       TINYINT     NOT NULL,
    type_name  VARCHAR(10) NOT NULL,
    PRIMARY KEY (dex_no, slot),
    UNIQUE (dex_no, type_name),
    FOREIGN KEY (dex_no)    REFERENCES Pokemon(dex_no) ON DELETE CASCADE,
    FOREIGN KEY (type_name) REFERENCES Types(type_name),
    CHECK (slot IN (1, 2))
);

-- Evolution edges: from_dex evolves into to_dex. Branching (Eevee) = several rows.
CREATE TABLE Evolution (
    from_dex  INT         NOT NULL,
    to_dex    INT         NOT NULL,
    method    VARCHAR(60) NOT NULL,           -- e.g. 'Level 16', 'Thunder Stone'
    PRIMARY KEY (from_dex, to_dex),
    UNIQUE (to_dex),                          -- each species has at most one pre-evolution
    FOREIGN KEY (from_dex) REFERENCES Pokemon(dex_no) ON DELETE CASCADE,
    FOREIGN KEY (to_dex)   REFERENCES Pokemon(dex_no) ON DELETE CASCADE,
    CHECK (from_dex <> to_dex)
);

CREATE TABLE Abilities (
    ability_name  VARCHAR(30) PRIMARY KEY,
    description   VARCHAR(255) NOT NULL
);

-- Which abilities each Pokémon can legally have
CREATE TABLE PokemonAbility (
    dex_no        INT         NOT NULL,
    ability_name  VARCHAR(30) NOT NULL,
    is_hidden     BOOLEAN     NOT NULL DEFAULT FALSE,
    PRIMARY KEY (dex_no, ability_name),
    FOREIGN KEY (dex_no)       REFERENCES Pokemon(dex_no) ON DELETE CASCADE,
    FOREIGN KEY (ability_name) REFERENCES Abilities(ability_name)
);

CREATE TABLE Teams (
    team_id     INT AUTO_INCREMENT PRIMARY KEY,
    owner_id    INT         NOT NULL,
    team_name   VARCHAR(50) NOT NULL,
    is_public   BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (owner_id, team_name),
    FOREIGN KEY (owner_id) REFERENCES Users(user_id) ON DELETE CASCADE
);

-- Up to six Pokémon per team. The composite FK to PokemonAbility
-- guarantees the chosen ability is legal for that species.
CREATE TABLE TeamMember (
    team_id       INT         NOT NULL,
    slot          TINYINT     NOT NULL,
    dex_no        INT         NOT NULL,
    nickname      VARCHAR(30) NULL,
    ability_name  VARCHAR(30) NOT NULL,
    PRIMARY KEY (team_id, slot),
    FOREIGN KEY (team_id) REFERENCES Teams(team_id) ON DELETE CASCADE,
    FOREIGN KEY (dex_no, ability_name) REFERENCES PokemonAbility(dex_no, ability_name),
    CHECK (slot BETWEEN 1 AND 6)
);

CREATE INDEX idx_pokemon_generation ON Pokemon(generation);
CREATE INDEX idx_pokemontype_type   ON PokemonType(type_name);
CREATE INDEX idx_teams_public       ON Teams(is_public, created_at);
