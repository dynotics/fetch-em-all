DEMO_PASSWORD = "FetchDemo2026"   # demo-only: the sample trainers' password in sql/insert_data.sql

# Accounts tests (Ryan Gao): register, log in, log out, login_required and the per-request
# trainer lookup in auth.py, run against the real app + MySQL (see base.py).

import unittest
from urllib.parse import quote

from base import AppTestCase

TEAM_URL = "/team?name=" + quote("Kanto Classics")

# Every POST route behind login_required. A logged-out POST goes straight to the login page with
# no ?next=, since coming back to a POST URL with a GET would just be a 405.
PROTECTED_POSTS = ["/teams/new", "/teams/delete",
                   "/team/add", "/team/swap", "/team/move", "/team/remove", "/team/nickname"]


class SeedDataTests(AppTestCase):
    def test_seed_has_29_pokemon_3_trainers_and_4_teams(self):
        self.assertEqual(self.query("SELECT DATABASE() AS db")[0]["db"], "pokedex_test")
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM pokemon")[0]["n"], 29)
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM trainer")[0]["n"], 3)
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM team")[0]["n"], 4)

    def test_sample_trainers_can_log_in(self):
        for username in ("hevin", "ryan", "dylan"):
            with self.subTest(username=username):
                self.logout()
                response = self.login(username, DEMO_PASSWORD)
                self.assertRedirectsTo(response, "/")
                with self.client.session_transaction() as session:
                    self.assertEqual(session.get("username"), username)

    def test_sample_trainers_have_their_own_scrypt_hashes(self):
        rows = self.query("SELECT username, password_hash FROM trainer ORDER BY username")
        hashes = [row["password_hash"] for row in rows]
        for row in rows:
            with self.subTest(username=row["username"]):
                self.assertTrue(row["password_hash"].startswith("scrypt:"))
        self.assertEqual(len(set(hashes)), 3)   # random salts, so no two match


class RegisterTests(AppTestCase):
    def test_login_and_register_pages_render_when_logged_out(self):
        for path in ("/login", "/register"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def register(self, username="misty", email="misty@example.com",
                 password="cerulean1", confirm=None):
        return self.client.post("/register", data={
            "username": username, "email": email, "password": password,
            "confirm": password if confirm is None else confirm})

    def test_register_creates_trainer_and_sends_to_login(self):
        response = self.register(email="Misty@Example.com")
        self.assertRedirectsTo(response, "/login")
        rows = self.query("SELECT email, password_hash FROM trainer WHERE username = %s",
                          ("misty",))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["email"], "misty@example.com")   # stored lowercased
        self.assertTrue(rows[0]["password_hash"].startswith("scrypt:"))
        self.assertIn("Account created. Please log in.",
                      self.text(self.client.get("/login")))
        self.assertRedirectsTo(self.login("misty", "cerulean1"), "/")

    def test_register_validation(self):
        cases = [
            ({"username": ""}, "Username must be 1 to 30 characters."),
            ({"username": "x" * 31}, "Username must be 1 to 30 characters."),
            ({"email": "not-an-email"}, "Enter a valid email address."),
            ({"password": "short1"}, "Password must be at least 8 characters."),
            ({"confirm": "different1"}, "Passwords don't match."),
        ]
        for fields, message in cases:
            with self.subTest(fields=fields):
                response = self.register(**fields)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, self.text(response))
                self.assertEqual(self.query("SELECT COUNT(*) AS n FROM trainer")[0]["n"], 3)

    def test_register_rejects_taken_username_or_email(self):
        cases = [
            ({"username": "ryan"}, "That username is taken."),
            ({"email": "RYAN@example.com"}, "That email is already registered."),
            # The collation ignores case, so the SELECT finds ryan but the exact == check
            # doesn't match: the INSERT's IntegrityError backstop is what turns it down
            ({"username": "RYAN"}, "That username or email is already registered."),
        ]
        for fields, message in cases:
            with self.subTest(fields=fields):
                response = self.register(**fields)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, self.text(response))
                self.assertEqual(self.query("SELECT COUNT(*) AS n FROM trainer")[0]["n"], 3)

    def test_logged_in_trainer_is_sent_home_from_login_and_register(self):
        self.login("ryan", DEMO_PASSWORD)
        for path in ("/login", "/register"):
            with self.subTest(path=path):
                self.assertRedirectsTo(self.client.get(path), "/")


class LoginTests(AppTestCase):
    def test_wrong_password_and_unknown_user_get_the_same_error(self):
        for username, password in (("ryan", "wrong-password1"), ("nobody", DEMO_PASSWORD)):
            with self.subTest(username=username):
                response = self.login(username, password)
                self.assertEqual(response.status_code, 401)
                self.assertIn("Incorrect username or password.", self.text(response))
                with self.client.session_transaction() as session:
                    self.assertNotIn("username", session)

    def test_sql_injection_in_the_login_form_fails(self):
        for username, password in (("' OR '1'='1", "' OR '1'='1"), ("ryan' -- ", "anything1")):
            with self.subTest(username=username):
                response = self.login(username, password)
                self.assertEqual(response.status_code, 401)
                self.assertIn("Incorrect username or password.", self.text(response))
                with self.client.session_transaction() as session:
                    self.assertNotIn("username", session)
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM trainer")[0]["n"], 3)

    def test_non_werkzeug_hash_is_a_failed_login_not_a_500(self):
        self.query("UPDATE trainer SET password_hash = %s WHERE username = 'ryan'",
                   ("$2b$12$C6UzMDM.H6dfI/f/IKcEeO5x6r8YJ1n2bqVq9mTzQ1oW0yR3sZ7aG",))
        response = self.login("ryan", DEMO_PASSWORD)
        self.assertEqual(response.status_code, 401)
        self.assertIn("Incorrect username or password.", self.text(response))

    def test_login_only_follows_local_next_paths(self):
        cases = [("/pokemon/25", "/pokemon/25"),
                 ("/team?name=Rain Dance", "/team?name=Rain Dance"),
                 ("//evil.example", "/"),
                 ("https://evil.example", "/"),
                 ("/\\evil.example", "/")]
        for next_url, expected in cases:
            with self.subTest(next=next_url):
                self.logout()
                self.assertRedirectsTo(self.login("ryan", DEMO_PASSWORD, next_url), expected)

    def test_login_starts_a_fresh_session(self):
        with self.client.session_transaction() as session:
            session["leftover"] = "from before"
        self.login("ryan", DEMO_PASSWORD)
        with self.client.session_transaction() as session:
            self.assertEqual(dict(session), {"username": "ryan"})


class LoginRequiredTests(AppTestCase):
    def test_logged_out_form_posts_go_to_login_without_next(self):
        for path in PROTECTED_POSTS:
            with self.subTest(path=path):
                response = self.client.post(path, data={"team_name": "Kanto Classics",
                                                        "pokemon": "Pikachu", "slot": "1",
                                                        "to_slot": "2", "nickname": "x"})
                self.assertRedirectsToLogin(response)
        # Nothing changed
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM team")[0]["n"], 4)
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM team_member")[0]["n"], 21)

    def test_logged_out_get_returns_to_the_same_team_after_login(self):
        response = self.client.get(TEAM_URL)
        self.assertRedirectsToLogin(response, TEAM_URL)

        response = self.client.post(response.headers["Location"],
                                    data={"username": "hevin", "password": DEMO_PASSWORD})
        self.assertRedirectsTo(response, TEAM_URL)
        page = self.client.get(response.headers["Location"])
        self.assertEqual(page.status_code, 200)
        self.assertIn("Kanto Classics", self.text(page))

    def test_logged_out_get_without_query_string_uses_the_path(self):
        # url_for adds next=/team (request.path) when there's no query string
        self.assertRedirectsToLogin(self.client.get("/team"), "/team")

    def test_after_logout_protected_page_redirects_to_login(self):
        self.login("hevin", DEMO_PASSWORD)
        self.assertEqual(self.client.get(TEAM_URL).status_code, 200)
        response = self.logout()
        self.assertRedirectsToLogin(response)
        with self.client.session_transaction() as session:
            self.assertNotIn("username", session)
        self.assertIn("You have been logged out.", self.text(self.client.get("/login")))
        self.assertRedirectsToLogin(self.client.get(TEAM_URL), TEAM_URL)

    def test_deleted_trainer_is_logged_out_on_next_request(self):
        self.login("hevin", DEMO_PASSWORD)
        self.assertEqual(self.client.get(TEAM_URL).status_code, 200)
        self.query("DELETE FROM trainer WHERE username = 'hevin'")

        response = self.client.get(TEAM_URL)
        self.assertRedirectsToLogin(response, TEAM_URL)
        with self.client.session_transaction() as session:
            self.assertNotIn("username", session)


class EscapingTests(AppTestCase):
    def test_html_in_a_username_renders_as_text(self):
        username = "<b>hi</b>"
        response = self.client.post("/register", data={
            "username": username, "email": "hi@example.com",
            "password": "password1", "confirm": "password1"})
        self.assertRedirectsTo(response, "/login")
        self.login(username, "password1")

        raw = self.client.get("/").get_data(as_text=True)
        self.assertIn("&lt;b&gt;hi&lt;/b&gt;", raw)
        self.assertNotIn("<b>hi</b>", raw)


if __name__ == "__main__":
    unittest.main()
