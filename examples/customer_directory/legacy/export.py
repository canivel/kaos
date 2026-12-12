import sqlite3

def export_csv(db: sqlite3.Connection):
    rows = db.execute("SELECT name FROM accounts ORDER BY name")
    return "".join(name + "\n" for (name,) in rows)
