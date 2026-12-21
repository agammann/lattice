import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import lattice


class ValidationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "project.sqlite3"

    def cli(self, *args, error=None):
        result = subprocess.run(
            [sys.executable, lattice.__file__, "--db", self.path, *args],
            capture_output=True, text=True, timeout=10,
        )
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(error, result.stderr.lower())
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.stdout, "")
        return result.stdout

    def test_invalid_database_is_not_overwritten(self):
        target = self.path.with_suffix(".json")
        for contents in (b"Plain text, not SQLite.\n" * 10, b"x"):
            with self.subTest(contents=contents):
                self.path.write_bytes(contents)
                self.cli("queue", error="database")
                self.cli("export", target, error="database")
                self.assertFalse(target.exists())
                self.assertEqual(self.path.read_bytes(), contents)

    def test_schema_setup_rolls_back_on_error(self):
        db = sqlite3.connect(self.path)
        try:
            db.execute("CREATE TABLE saved(value TEXT)")
            db.execute("CREATE INDEX cards ON saved(value)")
            db.execute("INSERT INTO saved VALUES ('keep')")
            db.commit()
        finally:
            db.close()
        before = self.path.read_bytes()
        self.cli("queue", error="database")
        self.assertEqual(self.path.read_bytes(), before)

    def test_blank_source_name_does_not_create_a_version(self):
        example = Path(lattice.__file__).parent / "examples" / "course-v1.txt"
        for name in ("", " \t"):
            self.cli("import", name, example, error="source name")
        db = lattice.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(lattice.export_evidence(db)["sources"], [])

    def test_blank_card_fields_leave_saved_project_intact(self):
        self.path.touch()
        example = Path(lattice.__file__).parent / "examples" / "course-v1.txt"
        self.cli("import", "course", example)
        title, body = "  A  ", "\tβ\n "
        self.cli("card", "course", title, body, "red")
        self.cli("review", "1", "Checked")
        before = self.path.read_bytes()
        for blank in ("", " \t\n", "\u2003"):
            for fields in ((blank, body), (title, blank)):
                with self.subTest(fields=fields):
                    self.cli("card", "course", *fields, "blue", error="title and card text")
                    self.assertEqual(self.path.read_bytes(), before)
        row, = json.loads(self.cli("queue"))
        self.assertEqual((row["title"], row["body"]), (title, body))
        self.assertEqual(row["review"]["note"], "Checked")
