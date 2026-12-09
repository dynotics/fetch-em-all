# Shared setup for the test suite (Ryan Gao): the real app.py + auth.py against a real MySQL
# database called pokedex_test, never the pokedex database we develop with.
#
# Run from the repo root:  python -m unittest discover -s tests -v
#
# Uses the DB_HOST / DB_PORT / DB_USER / DB_PASSWORD from .env (or the environment), but always
# forces DB_NAME to pokedex_test before the app is imported. Each run rebuilds pokedex_test from
# sql/create_tables.sql + sql/insert_data.sql (minus their DROP DATABASE, CREATE DATABASE and USE
# lines), and every test starts from a fresh copy of the sample data.

import html
import os
import pathlib
import re
import unittest
from urllib.parse import parse_qs, quote, urlsplit

import pymysql
from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEST_DB = "pokedex_test"

load_dotenv(ROOT / ".env")
os.environ["DB_NAME"] = TEST_DB                        # before app.py, auth.py + db.py read it
os.environ.setdefault("SECRET_KEY", "tests-only-secret-key")

from app import app  # noqa: E402  (the real app, after DB_NAME is pinned)
from db import get_db  # noqa: E402

# Statements the tests never run: they'd act on whatever database the script names (pokedex)
SKIPPED = re.compile(r"^\s*(DROP\s+DATABASE|CREATE\s+DATABASE|USE)\b", re.IGNORECASE)


def split_sql(text):
    # Splits a script into statements on ; outside of quotes, dropping -- comments
    statements, current, quote, i = [], [], None, 0
    while i < len(text):
        ch = text[i]
        if quote:
            current.append(ch)
            if ch == quote:
                if text[i + 1:i + 2] == quote:   # '' inside a string
                    current.append(text[i + 1])
                    i += 1
                else:
                    quote = None
        elif ch in ("'", '"', "`"):
            quote = ch
            current.append(ch)
        elif text.startswith("--", i):
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        elif ch == ";":
            statements.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    statements.append("".join(current).strip())
    return [s for s in statements if s]


def script(name):
    statements = split_sql((ROOT / "sql" / name).read_text(encoding="utf-8"))
    return [s for s in statements if not SKIPPED.match(s)]


SCHEMA = script("create_tables.sql")
DATA = script("insert_data.sql")


def connect():
    # A connection for the tests' own setup + checks, through the app's get_db() so it's the
    # same database the app talks to
    conn = get_db()
    conn.autocommit(True)
    return conn


def check_test_database(cur):
    # Runs before every destructive statement: refuses to touch anything but pokedex_test
    if os.environ.get("DB_NAME") != TEST_DB:
        raise RuntimeError(f"DB_NAME is {os.environ.get('DB_NAME')!r}, not {TEST_DB!r}")
    cur.execute("SELECT DATABASE() AS db")
    active = cur.fetchone()["db"]
    if active != TEST_DB:
        raise RuntimeError(f"Refusing to reset {active!r}: tests only run against {TEST_DB!r}")


def ensure_test_database():
    # CREATE DATABASE IF NOT EXISTS only ever adds pokedex_test, it never touches pokedex
    conn = pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        charset="utf8mb4",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS {TEST_DB} CHARACTER SET utf8mb4")
    finally:
        conn.close()


def drop_everything(cur):
    check_test_database(cur)
    cur.execute("SELECT table_name AS name, table_type AS kind FROM information_schema.tables "
                "WHERE table_schema = DATABASE()")
    objects = cur.fetchall()
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    for obj in objects:
        kind = "VIEW" if obj["kind"] == "VIEW" else "TABLE"
        cur.execute(f"DROP {kind} IF EXISTS `{obj['name']}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")


def rebuild_schema():
    ensure_test_database()
    with connect() as conn, conn.cursor() as cur:
        drop_everything(cur)
        for statement in SCHEMA:
            cur.execute(statement)


def reload_data():
    # Empties every table and puts the sample data back
    with connect() as conn, conn.cursor() as cur:
        check_test_database(cur)
        cur.execute("SELECT table_name AS name FROM information_schema.tables "
                    "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'")
        tables = [row["name"] for row in cur.fetchall()]
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for table in tables:
            cur.execute(f"DELETE FROM `{table}`")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        for statement in DATA:
            cur.execute(statement)


_schema_built = False


class AppTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global _schema_built
        if not _schema_built:          # once per run, then just the data per test
            rebuild_schema()
            _schema_built = True
        app.config.update(TESTING=True)

    def setUp(self):
        reload_data()
        self.client = app.test_client()

    # Helpers

    def query(self, sql, args=None):
        with connect() as conn, conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall()

    def text(self, response):
        # The page as text with HTML entities decoded, for checking flashed messages
        return html.unescape(response.get_data(as_text=True))

    def login(self, username, password, next_url=None):
        url = "/login" if next_url is None else "/login?next=" + quote(next_url, safe="")
        return self.client.post(url, data={"username": username, "password": password})

    def logout(self):
        return self.client.get("/logout")

    def assertRedirectsTo(self, response, target):
        # A redirect whose Location has the same path + decoded query arguments as `target`
        self.assertIn(response.status_code, (302, 303), response.status_code)
        got = urlsplit(response.headers["Location"])
        want = urlsplit(target)
        self.assertIn(got.netloc, ("", "localhost"), response.headers["Location"])
        self.assertEqual((got.path, parse_qs(got.query)), (want.path, parse_qs(want.query)),
                         response.headers["Location"])

    def assertRedirectsToLogin(self, response, next_url=None):
        # The login page, with ?next=next_url, or with no ?next= at all when next_url is None
        self.assertIn(response.status_code, (302, 303), response.status_code)
        got = urlsplit(response.headers["Location"])
        self.assertEqual(got.path, "/login", response.headers["Location"])
        expected = {} if next_url is None else {"next": [next_url]}
        self.assertEqual(parse_qs(got.query), expected, response.headers["Location"])
