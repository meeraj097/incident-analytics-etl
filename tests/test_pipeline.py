import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path
from src.pipeline import COLUMNS, ROOT, load, report


class LoadTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "test.db"
        self.source = ROOT / "data/incidents.csv"
        self.batch = load(self.source, self.db)

    def test_replay(self):
        self.assertEqual(load(self.source, self.db)["status"], "already_loaded")
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM batches").fetchone()[0], 1)

    def test_grain_and_quarantine(self):
        self.assertEqual(self.batch["rejected"], 1)
        blr, hyd = report(self.db)
        self.assertEqual((hyd["incidents"], hyd["resolved"], hyd["mean_resolution_minutes"]), (2, 1, 30))
        self.assertEqual(blr["mean_resolution_minutes"], 60)

    def test_correction(self):
        path = self.db.with_suffix(".csv")
        path.write_text(",".join(COLUMNS) + "\nINC-101,hyd,dns,2026-10-01T03:30:00Z,2026-10-01T04:30:00Z,2026-10-01T04:31:00Z\n")
        load(path, self.db)
        self.assertEqual(report(self.db)[1]["mean_resolution_minutes"], 60)
        path.write_text(path.read_text().replace("04:30:00Z", "04:25:00Z"))
        self.assertEqual(load(path, self.db)["rejected"], 1)
        self.assertEqual(report(self.db)[1]["mean_resolution_minutes"], 60)

    def test_bad_batch_rolls_back(self):
        path = self.db.with_suffix(".csv")
        path.write_text(self.source.read_text().replace("INC-102", "EXTRA") + '"broken')
        with self.assertRaises(csv.Error):
            load(path, self.db)
        self.assertEqual(report(self.db)[1]["incidents"], 2)
