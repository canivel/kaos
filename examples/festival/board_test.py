from board import spaces

assert spaces(800, ["A17", "B42", "A17"]) == 798
assert spaces(1, ["A17", "B42"]) == 0
print("798 spaces left. Counts stay at zero when full.")
