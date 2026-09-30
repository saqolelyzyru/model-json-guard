# model-json-guard

Model responses drift. One deploy starts sending `payment.captured` events without an
`id`, and a half-parsed webhook ends up in the ingest table. This tool checks each
JSONL row against a small schema first and parks the failures in sqlite so you can
look at them later.

## What it checks

- `type`, `enum`, `required`, `properties`, `items`, `additionalProperties`
- numeric `minimum` and `maximum` bounds
- `minLength` plus a light `format: date-time` check
- lines that are not valid JSON at all, quarantined with the parser message

Anything outside that subset is ignored on purpose. It is a guard rail, not a full
JSON Schema implementation.

## Usage

python schema_guard.py responses.jsonl --schema samples/schema.json --db quarantine.db

A run over the bundled sample:

$ python schema_guard.py samples/responses.jsonl --schema samples/schema.json --db /tmp/guard.db
accepted 4 rejected 2

Rows that pass go into `accepted`; rows that fail go into `quarantine` with the
reasons joined by `; `. The exit code is 1 when anything was rejected, so a pipeline
can stop on it.

## Project layout

- `schema_guard.py` - validator, sqlite store, and the CLI
- `tests/` - unittest coverage for validation, storage, and exit codes
- `samples/` - a schema plus a few webhook rows to poke at

## Known caveats

- The sqlite file is created on first run and never pruned.
- Rows are not deduplicated; every input line gets its own record.
- `format` only means something for `date-time`.

## Tests

python -m unittest discover -s tests -t .
