-- Fetch 'Em All: Pokédex + Team Builder
-- Part 2, item 4: SQL queries and their results
-- Ryan Gao, Hevin Amin, Dylan Chin
--
-- Run after create_tables.sql and insert_data.sql.
-- The results under each query come from running this file on
-- MariaDB 10.11 (MySQL-compatible).

USE pokedex;

-- 1. All Fire-type Pokémon in Pokédex order (dual types like Charizard count too)
SELECT p.pokedex_number, p.name, p.gen_number
FROM pokemon p
JOIN pokemon_type pt ON pt.pokedex_number = p.pokedex_number
WHERE pt.type_name = 'Fire'
ORDER BY p.pokedex_number;

-- Result (5 rows):
-- +----------------+------------+------------+
-- | pokedex_number | name       | gen_number |
-- +----------------+------------+------------+
-- |              4 | Charmander |          1 |
-- |              5 | Charmeleon |          1 |
-- |              6 | Charizard  |          1 |
-- |            136 | Flareon    |          1 |
-- |            257 | Blaziken   |          3 |
-- +----------------+------------+------------+

-- 2. Trainers who have built a team, and how many Pokémon are on each one
--    (LEFT JOIN so an empty team would still show up with 0)
SELECT tr.username, tr.email, t.team_name, COUNT(tm.slot) AS team_size
FROM trainer tr
JOIN team t ON t.username = tr.username
LEFT JOIN team_member tm ON tm.username = t.username AND tm.team_name = t.team_name
GROUP BY tr.username, tr.email, t.team_name
ORDER BY tr.username, t.team_name;

-- Result (4 rows):
-- +----------+-------------------+----------------+-----------+
-- | username | email             | team_name      | team_size |
-- +----------+-------------------+----------------+-----------+
-- | dylan    | dylan@example.com | Eeveelutions   |         5 |
-- | dylan    | dylan@example.com | Pseudo Squad   |         6 |
-- | hevin    | hevin@example.com | Kanto Classics |         6 |
-- | ryan     | ryan@example.com  | Rain Dance     |         4 |
-- +----------+-------------------+----------------+-----------+

-- 3. Hevin's team in slot order, with each Pokémon's types
SELECT tm.slot, p.name, COALESCE(tm.nickname, '-') AS nickname,
       GROUP_CONCAT(pt.type_name ORDER BY pt.type_slot SEPARATOR '/') AS types,
       p.base_stat_total
FROM team_member tm
JOIN pokemon p       ON p.pokedex_number = tm.pokedex_number
JOIN pokemon_type pt ON pt.pokedex_number = p.pokedex_number
WHERE tm.username = 'hevin' AND tm.team_name = 'Kanto Classics'
GROUP BY tm.slot, p.name, tm.nickname, p.base_stat_total
ORDER BY tm.slot;

-- Result (6 rows):
-- +------+-----------+----------+--------------+-----------------+
-- | slot | name      | nickname | types        | base_stat_total |
-- +------+-----------+----------+--------------+-----------------+
-- |    1 | Charizard | Blaze    | Fire/Flying  |             534 |
-- |    2 | Blastoise | -        | Water        |             530 |
-- |    3 | Venusaur  | -        | Grass/Poison |             525 |
-- |    4 | Pikachu   | Sparky   | Electric     |             320 |
-- |    5 | Snorlax   | -        | Normal       |             540 |
-- |    6 | Gengar    | Shadow   | Ghost/Poison |             500 |
-- +------+-----------+----------+--------------+-----------------+


-- 4. Charizard's type matchups, leaving out the neutral (1x) ones
SELECT d.attacking_type, d.multiplier
FROM pokemon_defense d
JOIN pokemon p ON p.pokedex_number = d.pokedex_number
WHERE p.name = 'Charizard' AND d.multiplier <> 1
ORDER BY d.multiplier DESC, d.attacking_type;

-- Result (10 rows):
-- +----------------+------------+
-- | attacking_type | multiplier |
-- +----------------+------------+
-- | Rock           |       4.00 |
-- | Electric       |       2.00 |
-- | Water          |       2.00 |
-- | Fairy          |       0.50 |
-- | Fighting       |       0.50 |
-- | Fire           |       0.50 |
-- | Steel          |       0.50 |
-- | Bug            |       0.25 |
-- | Grass          |       0.25 |
-- | Ground         |       0.00 |
-- +----------------+------------+


-- 5. Every team's rating out of 100 (capped at 99), best first, with the four parts it's made of
SELECT username, team_name, stat_pts, defense_pts, offense_pts, variety_pts, rating
FROM team_rating
ORDER BY rating DESC, username, team_name;

-- Result (4 rows):
-- +----------+----------------+----------+-------------+-------------+-------------+--------+
-- | username | team_name      | stat_pts | defense_pts | offense_pts | variety_pts | rating |
-- +----------+----------------+----------+-------------+-------------+-------------+--------+
-- | ryan     | Rain Dance     | 35.00000 |    25.83330 |    16.66670 |    10.00000 |     88 |
-- | dylan    | Pseudo Squad   | 39.20000 |    19.16670 |    16.66670 |    10.00000 |     85 |
-- | hevin    | Kanto Classics | 32.76667 |    19.16670 |    14.44440 |    10.00000 |     76 |
-- | dylan    | Eeveelutions   | 35.00000 |    16.66670 |    14.44440 |     8.33330 |     74 |
-- +----------+----------------+----------+-------------+-------------+-------------+--------+


-- 6. Types hevin's team is weak to, meaning more of the team takes 2x or 4x
--    damage from them than resists them
SELECT d.attacking_type,
       SUM(d.multiplier > 1) AS members_weak,
       SUM(d.multiplier < 1) AS members_resist
FROM team_member tm
JOIN pokemon_defense d ON d.pokedex_number = tm.pokedex_number
WHERE tm.username = 'hevin' AND tm.team_name = 'Kanto Classics'
GROUP BY d.attacking_type
HAVING SUM(d.multiplier > 1) > SUM(d.multiplier < 1)
ORDER BY members_weak DESC, d.attacking_type;

-- Result (4 rows):
-- +----------------+--------------+----------------+
-- | attacking_type | members_weak | members_resist |
-- +----------------+--------------+----------------+
-- | Ground         |            2 |              1 |
-- | Psychic        |            2 |              0 |
-- | Dark           |            1 |              0 |
-- | Rock           |            1 |              0 |
-- +----------------+--------------+----------------+
