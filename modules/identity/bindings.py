"""Ownership checks for explicit binding edits."""

from ...models.identity import Binding, Conflict, Invalid


def parse_bindings(rows):
    if not isinstance(rows, list) or len(rows) > 100:
        raise Invalid("每份档案最多配置 100 条绑定")
    result = [Binding.parse(row) for row in rows]
    if len(set(result)) != len(result):
        raise Invalid("同一份档案中有重复绑定")
    return result


def replace_bindings(db, person_id, bindings):
    db.execute("DELETE FROM bindings WHERE person_id=?", (person_id,))
    for b in bindings:
        # A private UMO may not encode the UID, so some overlaps are only
        # discoverable at runtime. The resolver rejects those on the real event.
        existing = db.execute(
            """SELECT b.person_id FROM bindings b JOIN people p USING(person_id)
               WHERE b.platform=? AND b.person_id<>? AND (
                 (b.uid=? AND b.umo=?) OR
                 (p.automatic=0 AND (
                    (b.uid=? AND b.uid<>'' AND (b.umo='' OR ?='')) OR
                    (b.umo=? AND b.umo<>'' AND (b.uid='' OR ?=''))
                 ))
               ) LIMIT 1""",
            (b.platform, person_id, b.uid, b.umo, b.uid, b.umo, b.umo, b.uid),
        ).fetchone()
        if existing:
            raise Conflict(f"绑定与档案 {existing[0]} 重叠，请先解绑或合并档案")
        db.execute(
            "INSERT INTO bindings VALUES(?,?,?,?)",
            (b.platform, b.uid, b.umo, person_id),
        )
