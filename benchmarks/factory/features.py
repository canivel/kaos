"""Eight miniature repositories, five requests each. Examples stay outside the worktree."""

PROJECTS = {
    "podcast": [
        (
            "stamp",
            "seconds",
            "Format nonnegative whole seconds as minutes:seconds with two digits each minimum. Never wrap minutes.",
            [(0, "00:00"), (65, "01:05"), (7203, "120:03")],
        ),
        (
            "chapter",
            "starts, time",
            "Return index of the last sorted chapter start at or before time, or -1.",
            [([], 8, -1), ([0, 2, 2], 2, 2), ([3], 1, -1)],
        ),
        (
            "speed",
            "ms, percent",
            "Return playback duration rounded up to whole milliseconds for a positive speed percentage.",
            [(7, 150, 5), (0, 50, 0), (2, 25, 8)],
        ),
        (
            "playlist",
            "ids, hidden",
            "Return visible IDs in original order keeping first occurrence only. Hidden lists IDs to omit.",
            [([0, 4, 4, 3, 0], [3], [0, 4]), ([], [], [])],
        ),
        (
            "skip",
            "position, breaks",
            "Return position after skipping all sorted ad ranges covering it. Ranges are half open and may touch.",
            [(2, [(2, 4), (4, 7)], 7), (1, [(2, 4)], 1), (5, [], 5)],
        ),
    ],
    "books": [
        (
            "isbn",
            "text",
            "Remove spaces and hyphens, uppercase and keep leading zeros.",
            [("0 01-x", "001X"), ("  ", "")],
        ),
        (
            "catalog",
            "titles",
            "Return unique titles in original order ignoring case but keeping first spelling.",
            [(["Mi", "mi", "MI", "No"], ["Mi", "No"]), ([], [])],
        ),
        (
            "late",
            "days, rate, ceiling",
            "Return fee in cents for overdue days with first two days free. Cap total at ceiling.",
            [(-1, 5, 2, 0), (4, 3, 5, 5), (2, 2, 6, 0), (3, 3, 6, 3)],
        ),
        (
            "reserved",
            "copies, waiting",
            "Return count available after one reservation per distinct waiting ID, never negative.",
            [(1, [0, 1], 0), (5, [3, 3], 4), (0, [], 0)],
        ),
        (
            "page",
            "items, number, size",
            "Return one-based page of items. Return empty list for invalid number or size.",
            [([1, 3, 5], 2, 2, [5]), ([1], 0, 2, []), ([1, 2], 1, -1, [])],
        ),
    ],
    "transit": [
        (
            "wait",
            "now, departures",
            "Return minutes until next departure. Minutes repeat daily. Return None for no departures.",
            [(1435, [3, 50], 8), (8, [8], 0), (5, [], None)],
        ),
        (
            "zones",
            "route",
            "Collapse adjacent equal zones but keep later returns to a zone.",
            [([0, 0, 1, 0], [0, 1, 0]), ([], [])],
        ),
        (
            "fare",
            "rides, cost, cap",
            "Return total fare with every fourth ride free and daily cap applied last.",
            [(5, 3, 16, 12), (0, 1, 10, 0), (8, 4, 20, 20)],
        ),
        (
            "stops",
            "route, start, end",
            "Return hops from first occurrence of start to next strictly later end. Return -1 if impossible.",
            [([1, 2, 1], 1, 1, 2), ([1, 2], 2, 1, -1), ([], 1, 2, -1)],
        ),
        (
            "transfer",
            "times, window",
            "Count fare windows over sorted times. First ride starts a window. At expiry pay again. Window is positive.",
            [([0, 3, 5, 6], 5, 2), ([], 3, 0), ([0, 1, 2, 3], 2, 2)],
        ),
    ],
    "warehouse": [
        (
            "fifo",
            "lots, demand",
            "Consume a nonnegative demand from oldest lots first, return remaining list preserving empty positions.",
            [([3, 4, 1], 5, [0, 2, 1]), ([3], 9, [0]), ([], 2, [])],
        ),
        (
            "cartons",
            "units, size",
            "Return number of full cartons only and remainder as a two item list. Size is positive.",
            [(13, 4, [3, 1]), (0, 1, [0, 0])],
        ),
        (
            "bins",
            "labels",
            "Return a sorted list of labels occurring more than once, each once.",
            [(["z", "a", "a", "z", "z"], ["a", "z"]), ([], [])],
        ),
        (
            "peak",
            "deltas",
            "Return maximum cumulative stock starting at zero. Include initial stock in maximum.",
            [([-5, 4], 0), ([2, -1, 4], 5), ([], 0)],
        ),
        (
            "sku",
            "code, width",
            "Trim and uppercase the code, pad with leading zeros to a minimum width. Blank stays empty.",
            [(" a ", 3, "00A"), ("   ", 2, ""), ("lamp", 1, "LAMP")],
        ),
    ],
    "calendar": [
        (
            "busy",
            "events",
            "Return total minutes covered by the union of unsorted half-open meeting intervals.",
            [([(3, 7), (1, 5), (2, 4)], 6), ([], 0), ([(2, 2)], 0)],
        ),
        (
            "weekend",
            "day, offset",
            "Return whether day plus signed offset falls on Saturday or Sunday. Monday is zero.",
            [(0, -1, True), (4, 1, True), (6, 1, False)],
        ),
        (
            "reminder",
            "start, lead",
            "Return reminder minute of day, wrapping across midnight and multiple days.",
            [(2, 4, 1438), (0, 1441, 1439), (2, 2, 0)],
        ),
        (
            "free",
            "blocked, length",
            "Return earliest nonnegative integer start of a free slot of positive length. Blocked is a list of busy individual minutes.",
            [([4, 1, 0], 2, 2), ([], 3, 0), ([1], 2, 2)],
        ),
        (
            "guests",
            "yes, declined",
            "Return sorted distinct accepted names excluding all declined names.",
            [(["v", "a", "v", "c"], ["a"], ["c", "v"]), ([], [], [])],
        ),
    ],
    "store": [
        (
            "discount",
            "cents, percent",
            "Return whole cents due after discount, rounding the final price up. Percent is integer zero through 100.",
            [(1, 50, 1), (35, 100, 0), (101, 10, 91)],
        ),
        (
            "promos",
            "codes",
            "Trim and uppercase promo codes, drop blanks and repeats preserving order.",
            [([" a", "B", "a ", " "], ["A", "B"]), ([], [])],
        ),
        (
            "refunds",
            "amounts, paid",
            "Sum positive refund requests up to paid. Ignore negative requests.",
            [([-3, 2], 4, 2), ([3, 4], 6, 6), ([], 0, 0)],
        ),
        (
            "shipping",
            "cart, limit, flat",
            "Shipping is free for empty cart or total at least limit. Otherwise charge flat. Cart is a list of item prices.",
            [([], 8, 2, 0), ([3, 4], 7, 4, 0), ([0], 6, 5, 5)],
        ),
        (
            "points",
            "balance, purchases",
            "Add one point per ten whole dollars per purchase. Inputs in dollars. Ignore returns.",
            [(5, [9, 9, 12, -4], 6), (3, [], 3)],
        ),
    ],
    "alerts": [
        (
            "burst",
            "times, gap",
            "Count groups of sorted alert times. Start a new group only after gap is exceeded since previous alert.",
            [([0, 3, 6, 10], 3, 2), ([], 4, 0)],
        ),
        (
            "latest",
            "pairs",
            "Map each service to its maximum timestamp in a list of service and time pairs.",
            [([("a", 3), ("a", 1), ("b", 0)], {"a": 3, "b": 0}), ([], {})],
        ),
        (
            "window",
            "values, size",
            "Return trailing sum for every prefix, using at most size recent samples. Size is positive.",
            [([1, 3, -2, 4], 2, [1, 4, 1, 2]), ([], 2, [])],
        ),
        (
            "streak",
            "events",
            "Return longest run of consecutive False values.",
            [([False, False, True, False], 2), ([], 0), ([True], 0)],
        ),
        (
            "recover",
            "events",
            "Count transitions from down to up in a list of status strings.",
            [(["up", "down", "down", "up", "up"], 1), ([], 0)],
        ),
    ],
    "studio": [
        (
            "frames",
            "ms, fps",
            "Convert nonnegative milliseconds to completed frames at integer fps, rounding down.",
            [(999, 24, 23), (1000, 25, 25), (1, 30, 0)],
        ),
        (
            "gain",
            "samples, factor",
            "Multiply samples by integer factor then clip each to signed 16 bit range.",
            [([20000, -20000, 1], 2, [32767, -32768, 2]), ([], 3, [])],
        ),
        (
            "fade",
            "index, length",
            "Return linear fade fraction from 0 to 1 across length samples. Clamp outside. Length one returns 1.",
            [(0, 1, 1), (2, 5, 0.5), (-2, 3, 0), (5, 3, 1)],
        ),
        (
            "trim",
            "samples",
            "Remove zero samples only from the beginning and end of a list.",
            [([0, 1, 0, 3, 0], [1, 0, 3]), ([0], []), ([], [])],
        ),
        (
            "mix",
            "left, right",
            "Sum corresponding channels padding the shorter list with zeros.",
            [([1, 2], [3], [4, 2]), ([], [2, 5], [2, 5]), ([], [], [])],
        ),
    ],
}
