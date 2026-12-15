"""Test the available stages, including the inputs inherited from earlier workers."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
rows = [(168, 168, 6), (96, 192, 55), (24, 80, 2), (120, 121, 0), (72, 120, None)]
if Path("features.py").exists():
    from features import available

    assert available(rows, 191) == [(24, 80, 2), (120, 121, 0), (168, 168, 6)]
    assert available([(192, 180, 3), (30, 191, 7)], 191) == [(30, 191, 7)]
    print("Data passed. Late and future rows excluded. Zero retained.")

if Path("model.py").exists():
    from model import predict

    assert predict(rows, 191, 192) == (2, 2)
    assert predict(rows + [(144, 150, 8)], 191, 192) == (2, 4)
    assert predict([], 191, 193) == (None, None)
    print("Model passed. Weekly baseline and odd and even medians match.")

good = [(41, 1, 2, 1), (2, 2, 6, 2)]
bad = [(41, 1, 1, 2), (2, 2, 6, 2)]
if Path("evaluate.py").exists():
    from evaluate import accept

    assert accept(good)
    assert not accept(bad)
    assert not accept([(2, 2, 6, 2)])
    print("Evaluation passed. Evening regressions and missing peak evidence blocked.")

if Path("serve.py").exists():
    from serve import forecast

    history = rows + [(144, 150, 8)]
    assert forecast(history, 191, [193, 192], good) == [None, 4]
    assert forecast(history, 191, [192], bad) == [2]
    print("Serving passed. Preserved request order and restored baseline.")
