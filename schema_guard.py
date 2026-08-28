"""Validate model JSON responses against a small schema subset and quarantine bad rows."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

SCALAR_TYPES = {
    "string": str,
    "number": (int, float),
    "object": dict,
    "array": list,
}

STORE_SQL = """
CREATE TABLE IF NOT EXISTS accepted (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_line INTEGER NOT NULL,
    event_type TEXT,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quarantine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_line INTEGER NOT NULL,
    payload TEXT NOT NULL,
    reasons TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def load_schema(path):
    """Read a JSON schema file and make sure the root is an object."""
    with Path(path).open("r", encoding="utf-8") as handle:
        schema = json.load(handle)
    if not isinstance(schema, dict):
        raise ValueError("schema root must be an object")
    return schema


def _matches_type(value, expected):
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    py_type = SCALAR_TYPES.get(expected)
    if py_type is None:
        return True
    return isinstance(value, py_type)


def validate(value, schema, path="$"):
    """Return a list of path-prefixed problems; an empty list means the value is valid."""
    errors = []
    expected = schema.get("type")
    if expected and not _matches_type(value, expected):
        errors.append(f"{path}: expected {expected}, got {type(value).__name__}")
        return errors

    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is not in the enum")

    if isinstance(value, str):
        min_length = schema.get("minLength")
        if min_length is not None and len(value) < min_length:
            errors.append(f"{path}: shorter than {min_length} characters")
        if schema.get("format") == "date-time" and "T" not in value:
            errors.append(f"{path}: expected an ISO timestamp")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            errors.append(f"{path}: below the minimum of {minimum}")
        if maximum is not None and value > maximum:
            errors.append(f"{path}: above the maximum of {maximum}")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: missing required key")
        properties = schema.get("properties", {})
        for key, sub_schema in properties.items():
            if key in value:
                errors.extend(validate(value[key], sub_schema, f"{path}.{key}"))
        if schema.get("additionalProperties") is False:
            for key in sorted(set(value) - set(properties)):
                errors.append(f"{path}.{key}: unexpected key")

    if isinstance(value, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                errors.extend(validate(item, item_schema, f"{path}[{index}]"))

    return errors


def open_store(path):
    """Open the sqlite file and make sure both tables exist."""
    connection = sqlite3.connect(path)
    connection.executescript(STORE_SQL)
    return connection


def record_accept(connection, line_no, payload):
    event_type = payload.get("type") if isinstance(payload, dict) else None
    connection.execute(
        "INSERT INTO accepted (source_line, event_type, payload) VALUES (?, ?, ?)",
        (line_no, event_type, json.dumps(payload, sort_keys=True)),
    )


def record_quarantine(connection, line_no, payload, reasons):
    connection.execute(
        "INSERT INTO quarantine (source_line, payload, reasons) VALUES (?, ?, ?)",
        (line_no, json.dumps(payload, sort_keys=True), "; ".join(reasons)),
    )


def read_jsonl(path):
    """Yield (line number, payload, parse error) for every non-blank line."""
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                yield line_no, json.loads(raw), None
            except json.JSONDecodeError as exc:
                yield line_no, None, str(exc)


def run(input_path, schema_path, db_path):
    """Check every row, store the verdict, and return (accepted, rejected)."""
    schema = load_schema(schema_path)
    connection = open_store(db_path)
    accepted = 0
    rejected = 0
    try:
        for line_no, payload, parse_error in read_jsonl(input_path):
            if parse_error is not None:
                record_quarantine(connection, line_no, {"raw": parse_error}, [f"invalid json: {parse_error}"])
                rejected += 1
                continue
            problems = validate(payload, schema)
            if problems:
                record_quarantine(connection, line_no, payload, problems)
                rejected += 1
            else:
                record_accept(connection, line_no, payload)
                accepted += 1
        connection.commit()
    finally:
        connection.close()
    return accepted, rejected


def build_parser():
    parser = argparse.ArgumentParser(
        prog="schema-guard",
        description="Check model JSON responses against a schema and quarantine bad rows.",
    )
    parser.add_argument("input", help="jsonl file holding one model response per line")
    parser.add_argument("--schema", required=True, help="json schema file to check against")
    parser.add_argument("--db", default="quarantine.db", help="sqlite file for accepted and quarantined rows")
    parser.add_argument("--quiet", action="store_true", help="skip the summary line")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    accepted, rejected = run(args.input, args.schema, args.db)
    if not args.quiet:
        print(f"accepted {accepted} rejected {rejected}")
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
