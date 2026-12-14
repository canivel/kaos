"""Additional projects for the 3.6 paired benchmark. Expected examples are hidden."""

EXTRA = {
    "pagination": [
        (
            "windowed",
            "rows, page, limit",
            "rows[:limit]",
            "Return the slice for 1-based page and positive limit.",
            [([1, 2, 3], 2, 2, [3]), ([4, 2], 1, 1, [4]), ([], 1, 4, []), ([1], 3, 1, [])],
        ),
        (
            "pages",
            "total, limit",
            "total // limit + 1",
            "Return minimum pages needed for total items and positive limit, zero for no items. Keep integer precision.",
            [(0, 4, 0), (4, 4, 1), (5, 4, 2), (2**55, 2, 2**54)],
        ),
    ],
    "search": [
        (
            "prefixes",
            "words, query",
            "words",
            "Return words starting with query, case-insensitive using casefold. Keep original order and spelling.",
            [
                (["Ab", "as", "BA"], "a", ["Ab", "as"]),
                (["Straße"], "STRASS", ["Straße"]),
                (["b"], "", ["b"]),
            ],
        ),
        (
            "positions",
            "text, needle",
            "[text.find(needle)]",
            "List all zero-based start indices of needle, including overlapping matches. An empty needle returns an empty list.",
            [("aaa", "aa", [0, 1]), ("abc", "x", []), ("a", "", []), ("abab", "ab", [0, 2])],
        ),
    ],
    "orders": [
        (
            "subtotal",
            "items",
            "sum(items.values()) if isinstance(items,dict) else len(items)",
            "Input is a list of (quantity, integer unit price) pairs. Return their total cost.",
            [([(2, 4), (1, 3)], 11), ([], 0), ([(0, 5)], 0)],
        ),
        (
            "discounted",
            "cents, pct",
            "cents",
            "Return remaining cents after floor rounding the discount in cents. Use integer arithmetic. Percent ranges from 0 to 100.",
            [(9, 50, 5), (10, 0, 10), (100, 100, 0), (2**56 + 1, 50, 2**55 + 1)],
        ),
    ],
    "calendar": [
        (
            "leap",
            "year",
            "year % 4 == 0",
            "Determine Gregorian leap year with the century exceptions.",
            [(1900, False), (2000, True), (2024, True), (2025, False)],
        ),
        (
            "weekday",
            "day, delta",
            "day + delta",
            "Shift a zero-based weekday by signed delta, wrapping into 0 through 6.",
            [(0, -1, 6), (5, 9, 0), (6, 0, 6), (1, -30, 6)],
        ),
    ],
    "telemetry": [
        (
            "runs",
            "events",
            "events",
            "Collapse adjacent repeated event names. Keep non-adjacent repeats.",
            [(["a", "a", "b", "a"], ["a", "b", "a"]), ([], []), (["", ""], [""])],
        ),
        (
            "changes",
            "samples",
            "samples[1:]",
            "Return differences between consecutive values, newer minus older.",
            [([5, 2, 2, 10], [-3, 0, 8]), ([], []), ([7], [])],
        ),
    ],
    "backoff": [
        (
            "delay",
            "attempt, cap",
            "min(attempt,cap)",
            "Return 2 raised to zero-based attempt capped at cap. Both inputs are nonnegative integers.",
            [(0, 5, 1), (5, 7, 7), (2, 5, 4), (3, 0, 0)],
        ),
        (
            "retryable",
            "code",
            "code >= 400",
            "Retry status 408, 429 and 500 through 599 inclusive. Other codes return False.",
            [(404, False), (408, True), (429, True), (500, True), (599, True), (600, False)],
        ),
    ],
    "reports": [
        (
            "ranking",
            "scores",
            "list(scores)",
            "Return names sorted by descending integer score and then ascending name from a dict mapping names to scores.",
            [
                ({"z": 1, "b": 3, "a": 3}, ["a", "b", "z"]),
                ({}, []),
                ({"b": -2, "a": -1}, ["a", "b"]),
            ],
        ),
        (
            "middle",
            "values",
            "values[0] if values else 0",
            "Return median of unsorted numeric list, averaging the central pair. Empty returns None.",
            [([7, 1, 3], 3), ([8, 1], 4.5), ([], None), ([4], 4)],
        ),
    ],
    "storage": [
        (
            "extension",
            "path",
            "path.split('.')[-1]",
            "For a POSIX path return the final filename extension in lowercase without dot. A leading dot alone does not count. Missing extension returns empty string.",
            [("a.b/file", ""), (".env", ""), ("d/.cache.CSV", "csv"), ("a.tar.GZ", "gz")],
        ),
        (
            "freebytes",
            "capacity, sizes",
            "capacity - len(sizes)",
            "Return capacity minus sum of file sizes, clamped at zero.",
            [(10, [3, 4], 3), (1, [2], 0), (9, [], 9)],
        ),
    ],
    "text": [
        (
            "firstline",
            "value",
            "value",
            "Return the first nonblank line trimmed, empty string when all lines are blank.",
            [("  \\n ab  \\nc", "ab"), ("   ", ""), ("x\\r\\ny", "x")],
        ),
        (
            "snippet",
            "text, limit",
            "text[:limit]",
            "Truncate to nonnegative character limit. If truncated include one ellipsis character … inside limit. Zero returns empty.",
            [("abcd", 3, "ab…"), ("abc", 3, "abc"), ("a", 0, ""), ("abc", 1, "…")],
        ),
    ],
    "streams": [
        (
            "moving",
            "items, width",
            "items",
            "Return sums of all contiguous full windows of positive width, moving by one.",
            [([1, 2, 3], 2, [3, 5]), ([], 2, []), ([4], 3, []), ([-1, 1], 1, [-1, 1])],
        ),
        (
            "evict",
            "items, keep",
            "items[-keep:]",
            "Return at most the last keep items in order. Zero means keep nothing.",
            [([1, 2], 0, []), ([2, 3], 1, [3]), ([2], 4, [2])],
        ),
    ],
}
