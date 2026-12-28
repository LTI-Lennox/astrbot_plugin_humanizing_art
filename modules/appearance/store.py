"""Store a default or persona-specific reference image."""

APPEARANCE_SCHEMA = """CREATE TABLE appearance_references(
    persona TEXT PRIMARY KEY, description TEXT NOT NULL,
    image BLOB NOT NULL, revision INTEGER NOT NULL
)"""
