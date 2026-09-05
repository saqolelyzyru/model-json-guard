import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schema_guard import load_schema, validate

SCHEMA = {
    "type": "object",
    "required": ["id", "type", "created_at"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "minLength": 3},
        "type": {"type": "string", "enum": ["payment.captured", "payment.failed"]},
        "created_at": {"type": "string", "format": "date-time"},
        "amount": {"type": "number", "minimum": 0, "maximum": 100000},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
}


def payload(**overrides):
    row = {
        "id": "evt_123",
        "type": "payment.captured",
        "created_at": "2024-05-01T10:00:00Z",
        "amount": 42.5,
        "tags": ["webhook"],
    }
    row.update(overrides)
    return row


class ValidateTest(unittest.TestCase):
    def test_valid_row_has_no_problems(self):
        self.assertEqual(validate(payload(), SCHEMA), [])

    def test_missing_required_key_is_reported(self):
        row = payload()
        del row["id"]
        problems = validate(row, SCHEMA)
        self.assertTrue(any("missing required key" in item for item in problems))

    def test_wrong_scalar_type_is_reported(self):
        problems = validate(payload(amount="42"), SCHEMA)
        self.assertTrue(any("expected number" in item for item in problems))

    def test_enum_and_bounds_both_fire(self):
        problems = validate(payload(type="payment.pending", amount=-1), SCHEMA)
        self.assertEqual(len(problems), 2)

    def test_extra_keys_are_rejected(self):
        problems = validate(payload(source="retry"), SCHEMA)
        self.assertTrue(any("unexpected key" in item for item in problems))

    def test_array_items_are_checked(self):
        problems = validate(payload(tags=["ok", 7]), SCHEMA)
        self.assertTrue(any("tags[1]" in item for item in problems))

    def test_short_string_and_bad_timestamp(self):
        problems = validate(payload(id="x", created_at="yesterday"), SCHEMA)
        self.assertEqual(len(problems), 2)

    def test_boolean_is_not_an_integer(self):
        schema = {"type": "integer"}
        self.assertTrue(validate(True, schema))
        self.assertEqual(validate(5, schema), [])


class LoadSchemaTest(unittest.TestCase):
    def test_bundled_sample_schema_loads(self):
        schema = load_schema("samples/schema.json")
        self.assertEqual(schema["type"], "object")
        self.assertIn("type", schema["required"])
