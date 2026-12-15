"""Fresh small features. Public briefs and private acceptance examples use the matrix schema."""

PROJECTS = {
    "fulfillment": [
        (
            "pallets",
            "counts, unit",
            "Return the number of distinct products that need a partial pallet. counts maps product codes to nonnegative unit counts and each pallet holds a positive number unit. Never mix products.",
            [({"A": 4, "B": 5, "C": 1}, 4, 2), ({}, 2, 0), ({"A": 0, "B": 9}, 3, 0)],
        ),
        (
            "allocate",
            "requests, available",
            "Return an integer list. Fill each requested quantity in order from available stock. Give a partial quantity if needed. Keep a zero for every unfilled request. Inputs are nonnegative.",
            [([2, 7, 1], 4, [2, 2, 0]), ([], 3, []), ([0, 1, 4], 8, [0, 1, 4])],
        ),
        (
            "splitlabel",
            "label",
            "A string label has a warehouse and a SKU separated by the first colon. Return the trimmed SKU string including any later colons. Return an empty string when missing.",
            [("A: xy:z ", "xy:z"), ("single", ""), (" :  ", "")],
        ),
        (
            "pickroute",
            "bins",
            "Given a list of case-sensitive bin names, return a list of distinct names in order of last visit, earliest last visit first.",
            [(["Q", "B", "Q", "b"], ["B", "Q", "b"]), ([], []), (["z", "a", "z", "a"], ["z", "a"])],
        ),
        (
            "shortfall",
            "stock, target",
            "stock and target are dictionaries of product codes to counts. Return a dictionary of positive deficits for target codes, treating missing counts as zero.",
            [
                ({"a": 4, "x": 2}, {"a": 6, "b": 1}, {"a": 2, "b": 1}),
                ({"z": 3}, {"z": 1}, {}),
                ({}, {"f": 0}, {}),
            ],
        ),
    ],
    "publishing": [
        (
            "reading",
            "words, rate, images",
            "Return integer reading minutes, rounding up once at the end. Each image adds 12 seconds to reading words at a positive rate in words per minute. All inputs are integers.",
            [(0, 120, 0, 0), (96, 120, 1, 1), (180, 120, 3, 3), (1, 90, 5, 2)],
        ),
        (
            "slugs",
            "titles",
            "Given a list of lowercase titles consisting of letters and spaces, return URL slugs. Collapse whitespace to a dash and trim first. Suffix duplicate slugs in order with -2, -3 and so on.",
            [
                (
                    [" hi there ", "hi  there", "a", "hi there"],
                    ["hi-there", "hi-there-2", "a", "hi-there-3"],
                ),
                ([], []),
                (["a", "b", "a"], ["a", "b", "a-2"]),
            ],
        ),
        (
            "abstract",
            "text, limit",
            "Return a string no longer than limit characters. If truncated, end with a single Unicode ellipsis character within the limit. Zero limit returns an empty string.",
            [("Ocean", 5, "Ocean"), ("Ocean", 3, "Oc…"), ("hello", 1, "…"), ("hi", 0, "")],
        ),
        (
            "byline",
            "authors",
            "Return a string joining a list of names with commas and spaces. Use ' and ' before the last name, including a serial comma for three or more authors. Return empty string for an empty list.",
            [([], ""), (["M"], "M"), (["A", "B"], "A and B"), (["A", "B", "C"], "A, B, and C")],
        ),
        (
            "indentation",
            "lines",
            "Given a list of strings, return a list with the common leading space count of nonblank lines removed. Convert blank or all-space lines to empty strings. Spaces are ordinary ASCII spaces.",
            [
                (["  a", "    b", " "], ["a", "  b", ""]),
                ([" ", ""], ["", ""]),
                (["x", " y"], ["x", " y"]),
            ],
        ),
    ],
    "telemetry": [
        (
            "gaps",
            "times, threshold",
            "Return the list of elapsed gaps strictly above threshold between consecutive timestamps, given a sorted list of integer seconds.",
            [([1, 4, 8, 8, 15], 3, [4, 7]), ([], 1, []), ([2], 0, [])],
        ),
        (
            "excursions",
            "values, ceiling",
            "Given a list of integer measurements, return the number of contiguous runs strictly above the ceiling.",
            [([9, 11, 11, 10, 12], 10, 2), ([], 1, 0), ([3, 3, 4], 2, 1)],
        ),
        (
            "smoothing",
            "samples, width",
            "Return a list of floor averages over each complete sliding window of positive width. Samples are signed integers.",
            [([-2, 1, 2, 6], 2, [-1, 1, 4]), ([1], 2, []), ([2, 4], 1, [2, 4])],
        ),
        (
            "uptime",
            "readings",
            "Return the floor percentage of True values in a list of booleans and None. Exclude None from the denominator. Return zero if there are no valid measurements.",
            [([True, False, None, True], 66), ([None], 0), ([], 0), ([True, None], 100)],
        ),
        (
            "spike",
            "values",
            "Return the zero-based index of the first value with the largest absolute change from the previous value. Return -1 if fewer than two values.",
            [([1, 7, 1, 4], 1), ([5, 5], 1), ([], -1), ([0, 2, -8], 2)],
        ),
    ],
    "subscriptions": [
        (
            "renewal",
            "start, period, today",
            "Return the first renewal day strictly after today. The first renewal is start plus period. Day numbers are integers, period is positive, today may precede start.",
            [(4, 7, 11, 18), (20, 4, 2, 24), (1, 10, 35, 41)],
        ),
        (
            "prorate",
            "cents, used, days",
            "Return the refund in whole cents for unused days of a subscription. Round down the refund. days is positive and used ranges from zero to days.",
            [(100, 1, 3, 66), (500, 0, 7, 500), (95, 5, 5, 0)],
        ),
        (
            "seats",
            "current, events, cap",
            "Starting at current seats, apply signed integer changes from a list in order, clamping the count between zero and cap after each change. Return the final count.",
            [(1, [-6, 2], 4, 2), (2, [5, -1], 4, 3), (2, [], 3, 2)],
        ),
        (
            "charge",
            "minutes, included, block, price",
            "Return integer overage cost. The first included minutes are free. Each started extra block of minutes costs price. block is positive.",
            [(12, 12, 5, 9, 0), (18, 12, 5, 9, 18), (6, 9, 3, 11, 0), (14, 8, 3, 2, 4)],
        ),
        (
            "activeplans",
            "events",
            "Each event string begins with + to activate or - to deactivate the following plan name. Return a sorted list of currently active unique names. Repeated activation and deactivation are harmless.",
            [(["+C", "+b", "-A", "+C", "-C"], ["b"]), ([], []), (["+z", "+a"], ["a", "z"])],
        ),
    ],
    "transcripts": [
        (
            "cue",
            "ms",
            "Format nonnegative integer milliseconds as HH:MM:SS.mmm with zero padding and hours of at least two digits. Hours can exceed 99.",
            [(5, "00:00:00.005"), (3723004, "01:02:03.004"), (360000000, "100:00:00.000")],
        ),
        (
            "collapse",
            "words",
            "Return a list with consecutive repeats collapsed case-insensitively. Keep the original spelling of the first word in each run.",
            [(["Hi", "HI", "x", "hi"], ["Hi", "x", "hi"]), ([], []), (["b", "B", "B"], ["b"])],
        ),
        (
            "speaker",
            "lines",
            "Given strings of the form speaker: text, count lines per trimmed speaker name. Ignore missing colons and empty speaker names. Return a dictionary.",
            [
                (["A: ok", " B: hi: x", "A:", "bad", ":x"], {"A": 2, "B": 1}),
                ([], {}),
                (["   :A"], {}),
            ],
        ),
        (
            "offsets",
            "durations, origin",
            "Return a list of start times for clip durations in order. Start the first clip at integer origin. Include zero length clips and omit the final end time.",
            [([2, 0, 5, 1], 7, [7, 9, 9, 14]), ([], 3, []), ([9], -1, [-1])],
        ),
        (
            "visible",
            "starts, durations, instant",
            "Given equal-length lists of integer cue starts and durations, return a list of zero-based indices visible at instant. Include the start and exclude the end. Preserve index order.",
            [
                ([4, 1, 3], [2, 3, 0], 4, [0]),
                ([10, 8, 7], [3, 4, 6], 10, [0, 1, 2]),
                ([], [], 2, []),
            ],
        ),
    ],
    "deliveries": [
        (
            "attempts",
            "codes",
            "Return how many HTTP requests were attempted, stopping immediately after the first status below 500 other than 429. codes is a list of integer HTTP status codes in order.",
            [([500, 429, 404, 200], 3), ([200, 502], 1), ([], 0), ([503, 501], 2)],
        ),
        (
            "redeliver",
            "queue, failed",
            "Given a list of pending IDs and a list of failed IDs, return a list with the failed IDs moved to the end in their original queue order. Ignore failed IDs absent from queue. Queue IDs are distinct.",
            [
                (["a", "b", "c", "d"], ["d", "x", "b"], ["a", "c", "b", "d"]),
                ([2, 3, 4], [2, 2], [3, 4, 2]),
                ([], [], []),
            ],
        ),
        (
            "throttle",
            "arrivals, interval",
            "Return accepted arrival times as a list. Accept the first time and then accept when at least interval seconds have passed since the last accepted time. Arrivals are sorted integers.",
            [([1, 4, 6, 7, 11], 5, [1, 6, 11]), ([], 9, []), ([0, 0, 1], 1, [0, 1])],
        ),
        (
            "unacked",
            "sent, received",
            "Given two lists of message IDs, return the list of sent IDs with no acknowledgement anywhere in received. Remove duplicates while retaining first sent order.",
            [(["c", "a", "c", "b"], ["a", "x"], ["c", "b"]), ([], [], []), (["x", "x"], ["x"], [])],
        ),
        (
            "batches",
            "sizes, limit",
            "Return a list of batch byte totals. Add sizes in order, opening a new batch whenever the next item would exceed limit. Each size is positive and fits in one batch.",
            [([2, 3, 4, 1, 1], 5, [5, 5, 1]), ([], 4, []), ([3, 3, 2], 5, [3, 5])],
        ),
    ],
    "classroom": [
        (
            "weighted",
            "scores, weights",
            "Return the weighted mean of two equal-length lists of nonnegative integers, rounded down. Return zero for zero total weight.",
            [([90, 50], [2, 1], 76), ([99], [0], 0), ([], [], 0), ([2, 10], [1, 3], 8)],
        ),
        (
            "attendance",
            "days, grace",
            "Return integer unexcused absence count. In a string of marks, A means absent and each group of three L marks counts as one absence across the term. Other marks have no effect. Excuse up to grace absences in total.",
            [("LLAPLLLA", 1, 2), ("LALPL", 0, 2), ("A", 2, 0), ("", 0, 0)],
        ),
        (
            "ranks",
            "scores",
            "Return a list of competition ranks in original order. Each rank is one plus the number of scores strictly higher in the list.",
            [([5, 7, 7, 1], [3, 1, 1, 4]), ([], []), ([0, 0], [1, 1])],
        ),
        (
            "missing",
            "submitted, total",
            "Return a sorted list of assignment numbers from 1 through total missing from the submitted integer list. Ignore duplicates and out-of-range numbers.",
            [([0, 1, 3, 3, 7], 4, [2, 4]), ([], 0, []), ([], 2, [1, 2])],
        ),
        (
            "credits",
            "earned, modules",
            "Return a new integer credit balance. Starting at earned, add the credit value for each passing module. modules is a list of pairs [credits, passed] with a boolean passed flag.",
            [(4, [[3, False], [2, True]], 6), (7, [], 7), (0, [[2, True], [3, True]], 5)],
        ),
    ],
    "archives": [
        (
            "extension",
            "path",
            "Return the lowercase final extension of a slash-separated filename, excluding the dot. Leading dot alone does not count as an extension separator. Return empty string for no extension.",
            [("a.b/name", ""), (".hidden", ""), ("x/.old.TAR.GZ", "gz"), ("note.", "")],
        ),
        (
            "folders",
            "paths",
            "Given a list of relative slash-separated file paths, count files by first directory. For root files use the key '.'. Return a dictionary.",
            [(["a/x", "a/b/y", "c", "z/f"], {"a": 2, ".": 1, "z": 1}), ([], {}), (["x"], {".": 1})],
        ),
        (
            "ranges",
            "numbers",
            "Return a list of inclusive ranges as [first, last] pairs covering each contiguous run of unique integer numbers, sorted ascending. Input may be unsorted.",
            [([8, 2, 4, 3, 2], [[2, 4], [8, 8]]), ([], []), ([-1, 0, 1], [[-1, 1]])],
        ),
        (
            "retained",
            "sizes, quota",
            "Files arrive oldest first. Evict the oldest remaining file until total bytes fit the quota. Return the retained sizes in original order. Sizes and quota are nonnegative integers.",
            [([1, 5, 2], 4, [2]), ([0, 3, 1], 4, [0, 3, 1]), ([6], 3, []), ([], 5, [])],
        ),
        (
            "physical",
            "sizes, unit",
            "Return total allocated bytes, rounding each nonnegative file size separately up to a multiple of the positive allocation unit. Empty files occupy zero bytes.",
            [([1, 1, 4, 0], 4, 12), ([], 7, 0), ([5, 7], 3, 15)],
        ),
    ],
}
