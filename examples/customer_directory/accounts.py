"""Accounts visible in the product."""
def active_names(db):
    rows = db.execute("SELECT name FROM accounts WHERE archived = 0 ORDER BY name")
    return [name for (name,) in rows]
