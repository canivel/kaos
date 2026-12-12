"""Run after the export is ported. The expected file is independent of KAOS."""
import sqlite3

from legacy.export import export_csv as old_export
from web.export import export_csv as new_export

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE accounts (name TEXT, archived INTEGER)")
db.executemany("INSERT INTO accounts VALUES (?, ?)", [("Maya", 0), ("Leo", 1), ("Iris", 0)])

before, after = old_export(db), new_export(db)
print("Leo archived his account. Iris and Maya are active.\n")
print("Old CSV   ", " · ".join(before.splitlines()))
print("New CSV   ", " · ".join(after.splitlines()))
db.close()
if after != "Iris\nMaya\n":
    raise SystemExit("Expected exactly Iris and Maya, in that order.")
print("\nVerified. The new export excludes Leo.")
