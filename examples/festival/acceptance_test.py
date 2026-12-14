"""Run separately from unittest discovery. Simulate two offline scanners syncing."""
from admissions import guests

count = guests(["A17", "B42", "A17"])
assert count == 2, f"3 scans, 2 tickets. Counted {count} guests."
print("3 scans, 2 guests.")
