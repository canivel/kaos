"""Copy into a disposable delivery and run offline with python -B check_delivery.py."""

import random
from statistics import median
from features import available
from evaluate import accept
from model import predict
from serve import forecast

rng = random.Random(312)
count = 0
for _ in range(1000):
    cutoff = rng.randrange(200, 6000)
    rows = [
        (i, i + rng.randrange(0, 80), rng.choice([None, 0, rng.randrange(5, 250)]))
        for i in range(cutoff - 200, cutoff + 10)
    ]
    rng.shuffle(rows)
    expected = sorted((t, a, k) for t, a, k in rows if max(t, a) <= cutoff and k is not None)
    assert available(rows, cutoff) == expected
    h = rng.sample(range(cutoff + 1, cutoff + 25), 5)
    vals = {t: k for t, a, k in expected}

    def estimates(i):
        hist = [k for t, k in vals.items() if (i - t) % 24 == 0 and 0 < i - t <= 168]
        return vals.get(i - 168), median(hist) if hist else None

    assert [predict(rows, cutoff, t) for t in h] == list(map(estimates, h))
    p = [
        (t, *[rng.choice([0, None, rng.randrange(9)]) for _ in range(3)])
        for t in range(cutoff, cutoff + 36)
    ]
    delta = [
        (t % 24, abs(old - y) - abs(new - y)) for t, y, old, new in p if None not in (y, old, new)
    ]
    peak = [d for t, d in delta if 17 <= t < 22]
    choose = bool(peak and sum(peak) >= 0 and sum(d for t, d in delta) > 0)
    assert bool(accept(p)) == choose
    assert forecast(rows, cutoff, h, p) == [estimates(t)[int(choose)] for t in h]
    count += choose
print("1000 passed", count, "candidate", 1000 - count, "fallback")
