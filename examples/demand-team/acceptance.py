"""Public owner checks for the day-ahead demand project."""

from evaluate import accept
from features import available
from model import predict
from serve import forecast

cutoff = 191
rows = [(48, 48, 5), (24, 24, 9), (72, 192, 400), (96, 96, 0), (97, 97, None)]
assert available(rows, cutoff) == [(24, 24, 9), (48, 48, 5), (96, 96, 0)]
assert predict(rows, cutoff, 192) == (9, 5)
assert predict(rows + [(120, 191, 1)], cutoff, 192) == (9, 3)
assert predict(rows, cutoff, 193) == (None, None)
good = [(17, 3, 9, 4), (22, 0, 9, 0), (1, 0, None, 99)]
bad = [(17, 3, 4, 5), (1, 2, 9, 2)]
assert accept(good) and not accept(bad)
assert not accept([]) and not accept([(0, 1, 9, 1)])
assert not accept([(21, 2, 3, 1)])
assert forecast(rows, cutoff, [193, 192], good) == [None, 5]
assert forecast(rows, cutoff, [192], bad) == [9]
assert forecast(rows + [(120, 200, 1)], cutoff, [192], good) == [5]
print("Passed availability, median, peak guard, missing data, serving and rollback.")
