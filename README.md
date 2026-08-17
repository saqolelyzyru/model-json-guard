# model-json-guard

A small guard that checks model JSON responses against a schema before they reach the
ingest table. Still putting the pieces together.

python schema_guard.py responses.jsonl --schema samples/schema.json --db quarantine.db
