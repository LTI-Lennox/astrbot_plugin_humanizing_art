"""Only administrator-confirmed names may trigger a warning."""

from ...models.identity import normalized


def detect(db, settings, nickname, person_id):
    if not settings.nickname_check or not nickname:
        return ""
    key = normalized(nickname)
    if not key:
        return ""
    owner = person_id or ""
    if db.execute(
        "SELECT 1 FROM protected_names WHERE normalized=? AND person_id<>? LIMIT 1",
        (key, owner),
    ).fetchone():
        return "exact"
    if (
        settings.nickname_contains
        and db.execute(
            """SELECT 1 FROM protected_names WHERE person_id<>?
           AND length(normalized)>=2 AND instr(?,normalized)>0 LIMIT 1""",
            (owner, key),
        ).fetchone()
    ):
        return "contains"
    return ""
