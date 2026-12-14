import unittest

from admissions import guests
from capacity import remaining


class TestGate(unittest.TestCase):
    def test_opening(self):
        self.assertEqual(guests([]), 0)
        self.assertEqual(remaining(800, 0), 800)
