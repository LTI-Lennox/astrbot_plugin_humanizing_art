"""Profile edits, merges and queries. The caller provides a transaction."""

import json
import time
from uuid import uuid4

from ...models.identity import (
    Conflict,
    Invalid,
    clean,
    normalized,
    validate_aliases,
    validate_id,
)
from ..memory.soul_state import merge_states
from ..schedule.store import merge_plans
from .bindings import parse_bindings, replace_bindings


def canonical(db, person_id):
    row = db.execute(
        "SELECT person_id FROM redirects WHERE old_id=? UNION ALL "
        "SELECT person_id FROM people WHERE person_id=?",
        (person_id, person_id),
    ).fetchone()
    return row[0] if row else None


def _assert_revision(db, key, revision):
    row = db.execute("SELECT * FROM people WHERE person_id=?", (key,)).fetchone()
    if not row or type(revision) is not int or revision != row["revision"]:
        raise Conflict("档案已被修改或合并，请刷新后重试")
    return row


def register_origin(db, sender):
    key = "p_" + uuid4().hex
    now = int(time.time())
    # A platform nickname is untrusted and must never become a protected alias.
    db.execute(
        "INSERT INTO people VALUES(?,?,'[]',1,1,?,?)",
        (key, "未命名 · " + key[2:10], now, now),
    )
    db.execute(
        "INSERT INTO bindings VALUES(?,?,?,?)",
        (sender.platform, "" if sender.private else sender.uid, sender.umo, key),
    )
    return key


def delete(db, payload):
    key = validate_id(payload.get("person_id"))
    _assert_revision(db, key, payload.get("revision"))
    db.execute("DELETE FROM redirects WHERE person_id=?", (key,))
    db.execute("DELETE FROM people WHERE person_id=?", (key,))
    return {"person_id": key}


def _profile(db, row):
    person = dict(row)
    person["aliases"] = json.loads(person["aliases"])
    person["automatic"] = bool(person["automatic"])
    person["bindings"] = [
        dict(b)
        for b in db.execute(
            "SELECT platform,uid,umo FROM bindings WHERE person_id=? ORDER BY rowid",
            (person["person_id"],),
        )
    ]
    return person


def _protect(db, key, name, aliases):
    db.execute("DELETE FROM protected_names WHERE person_id=?", (key,))
    db.executemany(
        "INSERT INTO protected_names VALUES(?,?)",
        [(normalized(value), key) for value in [name, *aliases]],
    )


def save(db, payload):
    name = clean(payload.get("name"), "姓名", 64)
    aliases = validate_aliases(payload.get("aliases", []), name)
    bindings = parse_bindings(payload.get("bindings"))
    now = int(time.time())
    revision = payload.get("revision")
    key = payload.get("person_id", "")
    encoded = json.dumps(aliases, ensure_ascii=False)
    if revision is None:
        key = validate_id(key) if key != "" else "p_" + uuid4().hex
        if canonical(db, key):
            raise Conflict("身份 ID 已使用或曾被合并，请选择其他 ID")
        db.execute(
            "INSERT INTO people VALUES(?,?,?,0,1,?,?)",
            (key, name, encoded, now, now),
        )
    else:
        key = validate_id(key)
        _assert_revision(db, key, revision)
        db.execute(
            """UPDATE people SET name=?,aliases=?,automatic=0,
               updated=?,revision=revision+1 WHERE person_id=?""",
            (name, encoded, now, key),
        )
    replace_bindings(db, key, bindings)
    _protect(db, key, name, aliases)
    return {"person_id": key}


def merge(db, payload):
    source = validate_id(payload.get("source"))
    target = validate_id(payload.get("target"))
    if source == target:
        raise Invalid("不能将档案合并到自身")
    before = _assert_revision(db, source, payload.get("source_revision"))
    after = _assert_revision(db, target, payload.get("target_revision"))
    if after["automatic"]:
        raise Invalid("请先编辑并保存目标档案，确认其姓名")
    aliases = json.loads(after["aliases"])
    if not before["automatic"]:
        aliases.extend([before["name"], *json.loads(before["aliases"])])
    aliases = validate_aliases(aliases, after["name"])
    combined = _profile(db, after)["bindings"] + _profile(db, before)["bindings"]
    bindings = parse_bindings(combined)
    db.execute("DELETE FROM bindings WHERE person_id=?", (source,))
    replace_bindings(db, target, bindings)
    db.execute(
        "UPDATE people SET aliases=?,updated=?,revision=revision+1 WHERE person_id=?",
        (json.dumps(aliases, ensure_ascii=False), int(time.time()), target),
    )
    _protect(db, target, after["name"], aliases)
    # Keep old IDs resolvable without a chain, including after repeated merges.
    db.execute("UPDATE redirects SET person_id=? WHERE person_id=?", (target, source))
    db.execute("INSERT INTO redirects VALUES(?,?)", (source, target))
    merge_states(db, source, target)
    merge_plans(db, source, target)
    db.execute("UPDATE documents SET person_id=? WHERE person_id=?", (target, source))
    db.execute("DELETE FROM people WHERE person_id=?", (source,))
    return {"person_id": target}


def listing(db, query, kind, page):
    if (
        kind not in ("all", "manual", "auto")
        or type(page) is not int
        or not 1 <= page <= 1000000
    ):
        raise Invalid("无效的筛选或页码")
    query = clean(query, "搜索内容", 256, optional=True)
    clauses, args = [], []
    if kind != "all":
        clauses.append("automatic=?")
        args.append(int(kind == "auto"))
    if query:
        clauses.append("""(instr(lower(person_id),lower(?)) OR instr(lower(name),lower(?))
            OR instr(lower(aliases),lower(?)) OR EXISTS (
                SELECT 1 FROM bindings b WHERE b.person_id=p.person_id AND
                (instr(b.uid,?) OR instr(b.umo,?) OR instr(b.platform,?))))""")
        args.extend([query] * 6)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    total, manual = db.execute(
        "SELECT count(*),count(*) FILTER (WHERE automatic=0) FROM people"
    ).fetchone()
    count = db.execute("SELECT count(*) FROM people p" + where, args).fetchone()[0]
    size = 20
    page = min(page, max(1, (count + size - 1) // size))
    rows = db.execute(
        "SELECT * FROM people p"
        + where
        + " ORDER BY updated DESC,rowid DESC LIMIT ? OFFSET ?",
        (*args, size, (page - 1) * size),
    )
    return {
        "profiles": [_profile(db, row) for row in rows],
        "count": count,
        "page": page,
        "size": size,
        "total": total,
        "manual": manual,
        "bindings": db.execute("SELECT count(*) FROM bindings").fetchone()[0],
    }
