"""Persist only bounded bot state, keyed by actor, persona and exact conversation."""

SOUL_SCHEMA = """CREATE TABLE soul_states(
    person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
    persona TEXT NOT NULL, origin TEXT NOT NULL,
    mood TEXT NOT NULL, intent TEXT NOT NULL, style TEXT NOT NULL,
    decision TEXT NOT NULL, updated INTEGER NOT NULL,
    PRIMARY KEY(person_id,persona,origin)
)"""


def merge_states(db, source, target):
    db.execute(
        """INSERT INTO soul_states
        SELECT ?,persona,origin,mood,intent,style,decision,updated,last_reply
        FROM soul_states WHERE person_id=?
        ON CONFLICT(person_id,persona,origin) DO UPDATE SET
        mood=excluded.mood,intent=excluded.intent,style=excluded.style,
        decision=excluded.decision,updated=excluded.updated,last_reply=max(soul_states.last_reply,excluded.last_reply)
        WHERE excluded.updated > soul_states.updated""",
        (target, source),
    )


def read(db, key):
    row = db.execute(
        """SELECT mood,intent,style,decision,updated,last_reply FROM soul_states
        WHERE person_id=? AND persona=? AND origin=?""",
        key,
    ).fetchone()
    return dict(row) if row else None


def save(db, key, state):
    db.execute(
        """INSERT INTO soul_states VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(person_id,persona,origin) DO UPDATE SET
        mood=excluded.mood,intent=excluded.intent,style=excluded.style,
        decision=excluded.decision,updated=excluded.updated,last_reply=max(soul_states.last_reply,excluded.last_reply)""",
        (
            *key,
            state["mood"],
            state["intent"],
            state["style"],
            state["decision"],
            state["updated"],
            state["last_reply"],
        ),
    )


def listing(db, page):
    total = db.execute("SELECT count(*) FROM soul_states").fetchone()[0]
    page = min(page, max(1, (total + 19) // 20))
    rows = db.execute(
        """SELECT s.*,p.name FROM soul_states s JOIN people p USING(person_id)
        ORDER BY updated DESC,s.rowid DESC LIMIT 20 OFFSET ?""",
        ((page - 1) * 20,),
    )
    return {"page": page, "total": total, "items": [dict(r) for r in rows]}
