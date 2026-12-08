# Home page + Pokédex tests (Ryan Gao): creating and deleting teams (app.py's /teams/new and
# /teams/delete), the search filters and the Pokémon page, against the real app + MySQL.

import unittest

from base import AppTestCase
from test_accounts import DEMO_PASSWORD


class CreateTeamTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login("ryan", DEMO_PASSWORD)

    def create(self, team_name, pokemon):
        response = self.client.post("/teams/new", data={"team_name": team_name,
                                                        "pokemon": pokemon})
        self.assertRedirectsTo(response, "/")
        return self.text(self.client.get("/"))

    def team_count(self):
        return self.query("SELECT COUNT(*) AS n FROM team")[0]["n"]

    def test_create_by_name_or_number_puts_pokemon_in_slot_1(self):
        for team_name, pokemon, number in (("Sparks", "pikachu", 25), ("Ghosts", "94", 94)):
            with self.subTest(pokemon=pokemon):
                text = self.create(team_name, pokemon)
                self.assertIn(f'Created "{team_name}"', text)
                rows = self.query("SELECT slot, pokedex_number FROM team_member "
                                  "WHERE username = 'ryan' AND team_name = %s", (team_name,))
                self.assertEqual(rows, [{"slot": 1, "pokedex_number": number}])

    def test_bad_input_creates_nothing(self):
        cases = [("", "Pikachu", "Team names have to be 1 to 50 characters."),
                 ("   ", "Pikachu", "Team names have to be 1 to 50 characters."),
                 ("x" * 51, "Pikachu", "Team names have to be 1 to 50 characters."),
                 ("rain dance", "Pikachu", 'You already have a team called "rain dance".'),
                 ("New Team", "Mew", "That Pokémon doesn't exist.")]
        for team_name, pokemon, message in cases:
            with self.subTest(team_name=team_name, pokemon=pokemon):
                self.assertIn(message, self.create(team_name, pokemon))
                self.assertEqual(self.team_count(), 4)
                self.assertEqual(self.query("SELECT COUNT(*) AS n FROM team_member")[0]["n"], 21)

    def test_same_name_is_fine_for_a_different_trainer(self):
        self.assertIn('Created "Kanto Classics"', self.create("Kanto Classics", "Bulbasaur"))
        self.assertEqual(self.team_count(), 5)


class DeleteTeamTests(AppTestCase):
    def test_delete_removes_team_and_members(self):
        self.login("ryan", DEMO_PASSWORD)
        response = self.client.post("/teams/delete", data={"team_name": "Rain Dance"})
        self.assertRedirectsTo(response, "/")
        self.assertIn('Deleted "Rain Dance".', self.text(self.client.get("/")))
        self.assertEqual(list(self.query("SELECT * FROM team WHERE team_name = 'Rain Dance'")), [])
        self.assertEqual(list(self.query("SELECT * FROM team_member "
                                         "WHERE team_name = 'Rain Dance'")), [])

    def test_cannot_delete_another_trainers_team(self):
        self.login("dylan", DEMO_PASSWORD)
        response = self.client.post("/teams/delete", data={"team_name": "Kanto Classics"})
        self.assertRedirectsTo(response, "/")
        self.assertIn("That team doesn't exist.", self.text(self.client.get("/")))
        self.assertEqual(len(self.query("SELECT * FROM team WHERE username = 'hevin' "
                                        "AND team_name = 'Kanto Classics'")), 1)
        self.assertEqual(len(self.query("SELECT * FROM team_member WHERE username = 'hevin' "
                                        "AND team_name = 'Kanto Classics'")), 6)


class HomePageTests(AppTestCase):
    def test_guest_and_trainer_home_pages(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertNotIn("Rain Dance", self.text(self.client.get("/")))
        self.login("ryan", DEMO_PASSWORD)
        text = self.text(self.client.get("/"))
        self.assertIn("Rain Dance", text)
        self.assertNotIn("Kanto Classics", text)   # only your own teams


class PokedexTests(AppTestCase):
    def search(self, **params):
        response = self.client.get("/", query_string=params)
        self.assertEqual(response.status_code, 200)
        return self.text(response)

    def test_search_by_partial_name(self):
        text = self.search(q="char")
        for name in ("Charmander", "Charmeleon", "Charizard"):
            self.assertIn(name, text)
        self.assertNotIn("Squirtle", text)

    def test_search_by_number(self):
        text = self.search(q="25")
        self.assertIn("Pikachu", text)
        self.assertNotIn("Raichu", text)

    def test_filters(self):
        text = self.search(type="Ghost")
        self.assertIn("Gengar", text)
        self.assertNotIn("Pikachu", text)
        text = self.search(gen="3")
        self.assertIn("Blaziken", text)
        self.assertNotIn("Bulbasaur", text)
        text = self.search(min_bst="600")
        self.assertIn("Mewtwo", text)
        self.assertNotIn("Magikarp", text)

    def test_invalid_filters_show_messages(self):
        cases = [({"type": "Cosmic"}, "That type doesn't exist."),
                 ({"gen": "99"}, "That generation doesn't exist."),
                 ({"gen": "abc"}, "That generation doesn't exist."),
                 ({"min_bst": "lots"}, "Minimum base stat total has to be a whole number."),
                 ({"min_bst": "-5"}, "Minimum base stat total has to be a whole number.")]
        for params, message in cases:
            with self.subTest(params=params):
                self.assertIn(message, self.search(**params))

    def test_huge_number_search_does_not_crash(self):
        self.assertIn("No Pokémon match", self.search(q="9" * 5000))

    def test_pokemon_page(self):
        response = self.client.get("/pokemon/25")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Pikachu", self.text(response))
        self.assertEqual(self.client.get("/pokemon/151").status_code, 404)


if __name__ == "__main__":
    unittest.main()
