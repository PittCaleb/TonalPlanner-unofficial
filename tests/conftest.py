"""Database tests run on SQLite and, when TONALWEB_TEST_MYSQL_URL is set, on that MySQL database as well.

Every table in the MySQL database is dropped before each test, so its name must contain "test".
"""

import os

import pytest

from tonalweb.database import MySqlDatabase, SqliteDatabase
from tonalweb.librarydb import LibraryStore

MYSQL_URL = os.environ.get("TONALWEB_TEST_MYSQL_URL")


def empty_mysql() -> MySqlDatabase:
    if not MYSQL_URL:
        pytest.skip("TONALWEB_TEST_MYSQL_URL isn't set")
    database = MySqlDatabase(MYSQL_URL)
    assert "test" in database.name, "The test database's name must contain 'test': its tables are dropped"
    connection = database._pymysql.connect(**database._options)
    with connection, connection.cursor() as cursor:
        cursor.execute("SELECT table_name AS t FROM information_schema.tables WHERE table_schema = DATABASE()")
        for row in cursor.fetchall():
            cursor.execute(f"DROP TABLE `{row['t']}`")
    return database


@pytest.fixture
def mysql():
    return empty_mysql()


@pytest.fixture(params=["sqlite", "mysql"])
def library_database(request, tmp_path):
    return empty_mysql() if request.param == "mysql" else SqliteDatabase(tmp_path / "library.sqlite3")


@pytest.fixture(params=["sqlite", "mysql"])
def usage_database(request, tmp_path):
    return empty_mysql() if request.param == "mysql" else SqliteDatabase(tmp_path / "usage.sqlite3", private=True)


@pytest.fixture
def library_store(library_database):
    return LibraryStore(library_database, sleep=lambda s: None)
