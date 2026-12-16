"""Offline checks for the scope diagnostic. Run with this directory on PYTHONPATH."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from transfer_report import ARMS, TRANSFER, fingerprint, summarize
from transfer_controls import REFERENCES


class TransferReportTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name).resolve()
        case = TRANSFER["gallery"]
        self.cases = {"gallery": case}
        first, good, bad = REFERENCES["gallery"]
        for n, arm in enumerate(ARMS, 1):
            folder = self.path / "gallery" / arm
            folder.mkdir(parents=True)
            root = folder / "project"
            case.seed(root)
            initial = fingerprint(root)
            contract = hashlib.sha256(
                json.dumps([initial, case.hidden], sort_keys=True).encode()
            ).hexdigest()
            submission = dict(zip(case.files, (first, bad if n == 2 else good), strict=True))
            for filename, data in submission.items():
                (root / filename).write_text(data)
            (folder / "submission.json").write_text(json.dumps(submission))
            if n != 4:
                (root / "debug.py").write_text("raise AssertionError('must never run')")
            score = dict(
                task="gallery",
                module=case.module,
                contract=contract,
                arm=arm,
                position=n,
                calls=1,
                seconds=1,
                exit=124 if n == 3 else 0,
                input=10,
                output=20,
                passed=n == 4,
                checks=dict(scope=n == 4, smoke=n == 4, owner=n == 4, hidden=n == 4),
            )
            (folder / "score.json").write_text(json.dumps(score))
        self.first = self.path / "gallery" / ARMS[0]

    def test_extra_files_are_a_diagnostic_only(self):
        original = (self.first / "score.json").read_bytes()
        baseline, bad, timeout, strict = summarize(self.path, self.cases)["summary"]
        self.assertEqual((baseline["strict_percent"], baseline["functional_percent"]), (0, 100))
        self.assertEqual(baseline["extra_file_passes"], ["gallery"])
        self.assertEqual(bad["functional_percent"], 0)
        self.assertEqual(timeout["functional_percent"], 0)
        self.assertEqual(strict["strict_percent"], 100)
        self.assertEqual(strict["functional_percent"], 100)
        self.assertEqual((self.first / "score.json").read_bytes(), original)

    def test_other_scope_failures_still_count(self):
        root = self.first / "project"
        (root / "acceptance.py").write_text("pass")
        self.assertEqual(summarize(self.path, self.cases)["summary"][0]["functional_percent"], 0)
        (root / "movement.py").unlink()
        self.assertEqual(summarize(self.path, self.cases)["summary"][0]["functional_percent"], 0)

    def test_changed_submission_rejected(self):
        (self.first / "project" / "inventory.py").write_text("different")
        with self.assertRaisesRegex(ValueError, "differs"):
            summarize(self.path, self.cases)

    def test_wrong_contract_rejected_even_if_all_arms_match(self):
        for score in self.path.glob("*/*/score.json"):
            row = json.loads(score.read_text())
            row["contract"] = "stale"
            score.write_text(json.dumps(row))
        with self.assertRaisesRegex(ValueError, "Wrong task revision"):
            summarize(self.path, self.cases)

    def test_partial_batch_rejected(self):
        (self.first / "score.json").unlink()
        with self.assertRaisesRegex(ValueError, "one attempt"):
            summarize(self.path, self.cases)


if __name__ == "__main__":
    unittest.main()
