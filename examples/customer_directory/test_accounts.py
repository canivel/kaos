import sqlite3
import unittest
from web.listing import names

class Accounts(unittest.TestCase):
    def test_archived_account_is_hidden(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE accounts (name TEXT, archived INTEGER)")
        db.executemany("INSERT INTO accounts VALUES (?, ?)", [("Maya", 0), ("Archived", 1)])
        self.assertEqual(names(db), ["Maya"])
        db.close()

    def test_export(self):
        import importlib.util
        if importlib.util.find_spec("web.export") is None:
            self.skipTest("Export not installed")
        from web.export import export_csv
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE accounts (name TEXT, archived INTEGER)")
        db.execute("INSERT INTO accounts VALUES ('Maya', 0)")
        self.assertEqual(export_csv(db), "Maya\n")
        db.close()
