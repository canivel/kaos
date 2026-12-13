"""Independent follow-up tasks, scored with the original branch retention procedure."""
import json
from pathlib import Path

CASES = json.loads(Path(__file__).with_name("fresh.json").read_text())
NAMES = {name: name for name in CASES}
PROBES = {
    "invoice": (["python3", "-B", "-c"], """from invoice import total
answers = [total(i) for i in [0,1,10,30,50,70,123,501,1000]]
assert answers == [0,1,9,26,43,60,105,426,850]
assert all(type(a) is int for a in answers)
"""),
    "labels": (["node", "-e"], """const labels = require('./labels'), eq = require('node:assert/strict').deepEqual
eq(labels([]), [])
eq(labels([' Dev ', 'B', 'dev', ' b ', 'DEV', '', '  ', 'C']), ['Dev','B','C'])
eq(labels(['X y','x Y', 'xy']), ['X y','xy'])
"""),
    "calendar": (["node", "-e"], """const year = require('./calendar')
require('node:assert/strict').deepEqual(['2024-03-31T23:59:59Z', '2024-04-01T00:00:00Z',
'2024-03-31T23:30:00-01:00','2024-04-01T00:15:00+02:00','2025-01-02T10:00:00Z',
'2026-06-30T12:00:00Z'].map(year), [2024,2025,2025,2024,2025,2027])
"""),
    "playlist": (["python3", "-B", "-c"], """from playlist import fit
assert fit([], 10) == []
assert fit([5,4,1], 10) == [5]
assert fit([4,5,2], 11) == [4,5]
assert fit([2,3,4], 13) == [2,3,4]
assert fit([9,1], 8) == []
assert fit([5,5,5], 16) == [5,5]
"""),
}
