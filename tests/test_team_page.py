# Team page tests (Ryan Gao): Hevin's teams.py routes (view + the five edits) against the real
# app + MySQL (see base.py). Sample teams: hevin's Kanto Classics (6 members), ryan's Rain Dance
# (slots 1-4: Gyarados, Swampert, Jolteon, Scizor "Pincer").

import unittest
from urllib.parse import quote

from base import AppTestCase
from test_accounts import DEMO_PASSWORD

EDIT_ROUTES = ["/team/add", "/team/swap", "/team/move", "/team/remove", "/team/nickname"]


class TeamTestCase(AppTestCase):
    def members(self, username, team_name):
        return self.query("SELECT slot, pokedex_number, nickname FROM team_member "
                          "WHERE username = %s AND team_name = %s ORDER BY slot",
                          (username, team_name))

    def slots(self, username, team_name):
        return {m["slot"]: m["pokedex_number"] for m in self.members(username, team_name)}

    def edit(self, route, team_name="Rain Dance", **fields):
        # POSTs an edit and follows the redirect back to the team page
        fields["team_name"] = team_name
        response = self.client.post(route, data=fields)
        self.assertRedirectsTo(response, "/team?name=" + quote(team_name))
        page = self.client.get(response.headers["Location"])
        self.assertEqual(page.status_code, 200)
        return self.text(page)


class ViewTeamTests(TeamTestCase):
    def test_hevin_opens_kanto_classics_with_rating_76(self):
        self.login("hevin", DEMO_PASSWORD)
        response = self.client.get("/team?name=" + quote("Kanto Classics"))
        self.assertEqual(response.status_code, 200)
        text = self.text(response)
        self.assertIn("Kanto Classics", text)
        self.assertRegex(text, r"Rating:\s*76\b")
        rating = self.query("SELECT rating FROM team_rating "
                            "WHERE username = 'hevin' AND team_name = 'Kanto Classics'")
        self.assertEqual(rating[0]["rating"], 76)

    def test_a_team_that_does_not_exist_is_a_404(self):
        self.login("hevin", DEMO_PASSWORD)
        self.assertEqual(self.client.get("/team?name=" + quote("No Such Team")).status_code, 404)

    def test_someone_elses_team_is_a_404(self):
        self.login("dylan", DEMO_PASSWORD)
        self.assertEqual(self.client.get("/team?name=" + quote("Kanto Classics")).status_code, 404)


class AddTests(TeamTestCase):
    def setUp(self):
        super().setUp()
        self.login("ryan", DEMO_PASSWORD)

    def test_add_fills_lowest_open_slot_including_a_gap(self):
        text = self.edit("/team/add", pokemon="Pikachu")
        self.assertIn("Added Pikachu in slot 5.", text)
        self.assertEqual(self.slots("ryan", "Rain Dance")[5], 25)

        self.edit("/team/remove", slot="2")
        text = self.edit("/team/add", pokemon="133", nickname="Evee")
        self.assertIn("Added Eevee in slot 2.", text)
        members = {m["slot"]: m for m in self.members("ryan", "Rain Dance")}
        self.assertEqual(members[2]["pokedex_number"], 133)
        self.assertEqual(members[2]["nickname"], "Evee")

    def test_full_team_rejects_add(self):
        self.edit("/team/add", pokemon="Pikachu")
        self.edit("/team/add", pokemon="Raichu")
        text = self.edit("/team/add", pokemon="Eevee")
        self.assertIn("A team can only have 6 Pokémon.", text)
        self.assertEqual(len(self.members("ryan", "Rain Dance")), 6)

    def test_unknown_pokemon_is_rejected(self):
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM pokemon "
                                    "WHERE name = 'Mew' OR pokedex_number = 151")[0]["n"], 0)
        before = self.members("ryan", "Rain Dance")
        for route, fields in (("/team/add", {}), ("/team/swap", {"slot": "1"})):
            with self.subTest(route=route):
                text = self.edit(route, pokemon="Mew", **fields)
                self.assertIn("That Pokémon doesn't exist.", text)
                self.assertEqual(self.members("ryan", "Rain Dance"), before)


class SwapTests(TeamTestCase):
    def setUp(self):
        super().setUp()
        self.login("ryan", DEMO_PASSWORD)

    def test_swap_replaces_pokemon_and_clears_nickname(self):
        text = self.edit("/team/swap", slot="4", pokemon="Metagross")
        self.assertIn("Slot 4 is now Metagross.", text)
        members = {m["slot"]: m for m in self.members("ryan", "Rain Dance")}
        self.assertEqual(members[4]["pokedex_number"], 376)
        self.assertIsNone(members[4]["nickname"])   # "Pincer" went with Scizor

    def test_swapping_an_empty_slot_is_rejected(self):
        before = self.members("ryan", "Rain Dance")
        text = self.edit("/team/swap", slot="5", pokemon="Pikachu")
        self.assertIn("Slot 5 is empty.", text)
        self.assertEqual(self.members("ryan", "Rain Dance"), before)


class MoveTests(TeamTestCase):
    def setUp(self):
        super().setUp()
        self.login("ryan", DEMO_PASSWORD)

    def test_move_to_an_empty_slot(self):
        text = self.edit("/team/move", slot="1", to_slot="6")
        self.assertIn("Moved slot 1 to slot 6.", text)
        self.assertEqual(self.slots("ryan", "Rain Dance"), {2: 260, 3: 135, 4: 212, 6: 130})

    def test_move_to_a_taken_slot_trades_places(self):
        text = self.edit("/team/move", slot="4", to_slot="1")
        self.assertIn("Swapped slots 4 and 1.", text)
        members = {m["slot"]: m for m in self.members("ryan", "Rain Dance")}
        self.assertEqual((members[1]["pokedex_number"], members[1]["nickname"]), (212, "Pincer"))
        self.assertEqual((members[4]["pokedex_number"], members[4]["nickname"]), (130, None))

    def test_bad_targets_are_rejected(self):
        before = self.members("ryan", "Rain Dance")
        cases = [("0", "Slots go from 1 to 6."), ("7", "Slots go from 1 to 6."),
                 ("abc", "Slots go from 1 to 6."), ("1", "That's already in slot 1.")]
        for to_slot, message in cases:
            with self.subTest(to_slot=to_slot):
                text = self.edit("/team/move", slot="1", to_slot=to_slot)
                self.assertIn(message, text)
                self.assertEqual(self.members("ryan", "Rain Dance"), before)


class RemoveTests(TeamTestCase):
    def test_remove_from_a_team_with_several_members(self):
        self.login("ryan", DEMO_PASSWORD)
        text = self.edit("/team/remove", slot="3")
        self.assertIn("Removed slot 3.", text)
        self.assertEqual(self.slots("ryan", "Rain Dance"), {1: 130, 2: 260, 4: 212})

    def test_last_member_cannot_be_removed(self):
        self.login("ryan", DEMO_PASSWORD)
        self.client.post("/teams/new", data={"team_name": "Solo", "pokemon": "Pikachu"})
        self.assertEqual(self.slots("ryan", "Solo"), {1: 25})
        text = self.edit("/team/remove", team_name="Solo", slot="1")
        self.assertIn("A team needs at least one Pokémon, so you can't remove the last one.", text)
        self.assertEqual(self.slots("ryan", "Solo"), {1: 25})


class NicknameTests(TeamTestCase):
    def setUp(self):
        super().setUp()
        self.login("ryan", DEMO_PASSWORD)

    def nickname(self, slot):
        return {m["slot"]: m["nickname"] for m in self.members("ryan", "Rain Dance")}[slot]

    def test_set_and_clear_a_nickname(self):
        text = self.edit("/team/nickname", slot="1", nickname="  Splash  ")
        self.assertIn('Nicknamed slot 1 "Splash".', text)
        self.assertEqual(self.nickname(1), "Splash")

        text = self.edit("/team/nickname", slot="1", nickname="   ")
        self.assertIn("Cleared slot 1's nickname.", text)
        self.assertIsNone(self.nickname(1))

    def test_31_character_nickname_is_rejected(self):
        text = self.edit("/team/nickname", slot="4", nickname="x" * 31)
        self.assertIn("Nicknames can be at most 30 characters.", text)
        self.assertEqual(self.nickname(4), "Pincer")

    def test_30_character_nickname_is_allowed(self):
        self.edit("/team/nickname", slot="4", nickname="x" * 30)
        self.assertEqual(self.nickname(4), "x" * 30)

    def test_nickname_on_an_empty_slot_is_rejected(self):
        text = self.edit("/team/nickname", slot="5", nickname="Ghost")
        self.assertIn("Slot 5 is empty.", text)
        self.assertEqual(len(self.members("ryan", "Rain Dance")), 4)


class OwnershipTests(TeamTestCase):
    def test_edit_routes_404_on_someone_elses_team(self):
        before = self.members("hevin", "Kanto Classics")
        self.login("dylan", DEMO_PASSWORD)
        fields = {"team_name": "Kanto Classics", "pokemon": "Pikachu", "slot": "1",
                  "to_slot": "2", "nickname": "Mine now"}
        for route in EDIT_ROUTES:
            with self.subTest(route=route):
                response = self.client.post(route, data=fields)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self.members("hevin", "Kanto Classics"), before)


if __name__ == "__main__":
    unittest.main()
