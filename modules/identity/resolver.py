from ...models.identity import Identity, Sender
from .impersonation import detect


def lookup(db, sender: Sender, settings) -> Identity:
    """An explicit session can override an auto profile, never another manual owner."""
    candidates = [(sender.uid, sender.umo, "combined")] if sender.uid else []
    if sender.private:
        candidates.append(("", sender.umo, "origin"))
    if sender.uid:
        candidates.append((sender.uid, "", "account"))
    owners = {}
    fallback = None
    for uid, umo, method in candidates:
        row = db.execute(
            """SELECT person_id, automatic FROM bindings JOIN people USING(person_id)
               WHERE platform=? AND uid=? AND umo=?""",
            (sender.platform, uid, umo),
        ).fetchone()
        if row:
            if row["automatic"]:
                if fallback is None:
                    fallback = row["person_id"]
            else:
                owners.setdefault(row["person_id"], method)
    if len(owners) > 1:
        return Identity(None, "conflict", "conflict")
    if owners:
        person_id, method = next(iter(owners.items()))
    else:
        person_id, method = fallback, "auto" if fallback else "unknown"
    return Identity(person_id, method, detect(db, settings, sender.nickname, person_id))
