import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schema_guard import main, open_store, run

SCHEMA = {
    "type": "object",
    "required": ["id", "type"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "minLength": 3},
        "type": {"type": "string", "enum": ["payment.captured", "payment.failed"]},
        "amount": {"type": "number", "minimum": 0},
    },
}


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.input_path = root / "responses.jsonl"
        self.schema_path = root / "schema.json"
        self.db_path = root / "guard.db"
        self.schema_path.write_text(json.dumps(SCHEMA), encoding="utf-8")

    def write_rows(self, rows):
        lines = [row if isinstance(row, str) else json.dumps(row) for row in rows]
        self.input_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def counts(self):
        connection = open_store(self.db_path)
        self.addCleanup(connection.close)
        accepted = connection.execute("SELECT COUNT(*) FROM accepted").fetchone()[0]
        rejected = connection.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
        return accepted, rejected

    def test_good_rows_land_in_accepted(self):
        self.write_rows([{"id": "evt_1", "type": "payment.captured", "amount": 10}])
        self.assertEqual(run(self.input_path, self.schema_path, self.db_path), (1, 0))
        self.assertEqual(self.counts(), (1, 0))

    def test_bad_rows_land_in_quarantine(self):
        self.write_rows([
            {"id": "evt_1", "type": "payment.captured"},
            {"id": "evt_2", "type": "payment.pending"},
        ])
        self.assertEqual(run(self.input_path, self.schema_path, self.db_path), (1, 1))
        connection = open_store(self.db_path)
        self.addCleanup(connection.close)
        reasons = connection.execute("SELECT reasons FROM quarantine").fetchone()[0]
        self.assertIn("enum", reasons)

    def test_broken_json_is_quarantined(self):
        self.write_rows(['{"id": "evt_1", "type": "payment.captured"}', "{not json"])
        self.assertEqual(run(self.input_path, self.schema_path, self.db_path), (1, 1))
        self.assertEqual(self.counts(), (1, 1))

    def test_blank_lines_are_skipped(self):
        self.write_rows(["", '{"id": "evt_1", "type": "payment.captured"}', ""])
        self.assertEqual(run(self.input_path, self.schema_path, self.db_path), (1, 0))

    def test_main_returns_one_when_rows_are_rejected(self):
        self.write_rows([
            {"id": "evt_1", "type": "payment.captured"},
            {"id": "x", "type": "payment.captured"},
        ])
        code = main([str(self.input_path), "--schema", str(self.schema_path), "--db", str(self.db_path), "--quiet"])
        self.assertEqual(code, 1)

    def test_main_returns_zero_when_all_rows_pass(self):
        self.write_rows([{"id": "evt_1", "type": "payment.captured"}])
        code = main([str(self.input_path), "--schema", str(self.schema_path), "--db", str(self.db_path), "--quiet"])
        self.assertEqual(code, 0)
