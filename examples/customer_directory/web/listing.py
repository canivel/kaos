import sqlite3

def names(db: sqlite3.Connection):
    return [row[0] for row in db.execute("SELECT name FROM accounts ORDER BY name")]
