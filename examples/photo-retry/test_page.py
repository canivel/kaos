"""A static smoke test. The separate browser scenario exercises retry semantics."""
import unittest
from pathlib import Path


class Page(unittest.TestCase):
    def test_entry(self):
        page = Path("index.html").read_text(encoding="utf-8")
        self.assertIn('id="publish"', page)
        self.assertIn('src="upload.js"', page)
        self.assertTrue(Path("upload.js").is_file())
