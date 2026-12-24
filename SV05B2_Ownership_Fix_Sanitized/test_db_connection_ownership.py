"""Connection lifetime and transaction ownership regressions."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from db_connections import managed_connection
import milestone1


class ConnectionOwnership(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.sqlite"
        with managed_connection(self.path) as c:
            c.execute("CREATE TABLE sample (value INTEGER)")

    def test_owned_connection_commits_and_closes(self):
        with managed_connection(self.path) as c:
            c.execute("INSERT INTO sample VALUES (1)")
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")
        with closing(sqlite3.connect(self.path)) as reader:
            self.assertEqual(reader.execute("SELECT value FROM sample").fetchall(), [(1,)])

    def test_owned_connection_rolls_back_and_closes_on_error(self):
        with self.assertRaisesRegex(ValueError, "test"):
            with managed_connection(self.path) as c:
                c.execute("INSERT INTO sample VALUES (2)")
                raise ValueError("test")
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")
        with closing(sqlite3.connect(self.path)) as reader:
            self.assertEqual(reader.execute("SELECT * FROM sample").fetchall(), [])

    def test_borrowed_connection_remains_open_and_uncommitted(self):
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("BEGIN")
            with managed_connection(c, row_factory=sqlite3.Row) as borrowed:
                self.assertIs(borrowed, c)
                self.assertIsInstance(c.execute("SELECT 1").fetchone(), sqlite3.Row)
                c.execute("INSERT INTO sample VALUES (3)")
            self.assertIsNone(c.row_factory)
            self.assertTrue(c.in_transaction)
            c.rollback()
            self.assertEqual(c.execute("SELECT * FROM sample").fetchall(), [])

    def test_borrowed_connection_remains_open_on_error(self):
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("BEGIN")
            with self.assertRaises(ValueError):
                with milestone1._conn(c):
                    raise ValueError("test")
            self.assertTrue(c.in_transaction)
            self.assertIsNone(c.row_factory)
            self.assertEqual(c.execute("SELECT 1").fetchone(), (1,))
            c.rollback()


if __name__ == "__main__":
    unittest.main()
