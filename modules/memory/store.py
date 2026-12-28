"""LivingMemory documents, graph and scoped hybrid recall on one SQLite transaction."""

import json
import math
import re
import time
from dataclasses import dataclass
from uuid import uuid4

from ..identity.resolver import lookup
from .livingmemory import (
    GRAPH_SCHEMA_STATEMENTS,
    Hit,
    RRFFusion,
    is_single_han,
    with_cjk_bigrams,
)

MEMORY_SCHEMA = (
    """CREATE TABLE documents(
        id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL UNIQUE,
        person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
        persona TEXT NOT NULL, room TEXT NOT NULL, origin TEXT NOT NULL, uid TEXT NOT NULL,
        content TEXT NOT NULL, created INTEGER NOT NULL, provider TEXT NOT NULL, vector TEXT
    )""",
    "CREATE INDEX memory_scope ON documents(person_id,persona,room,created DESC)",
    """CREATE VIRTUAL TABLE livingmemory_memories_fts USING fts5(content, tokenize='unicode61')""",
    *GRAPH_SCHEMA_STATEMENTS,
    "CREATE INDEX graph_memory ON graph_edges(source_memory_id)",
    "CREATE INDEX graph_source ON graph_edges(source_node_id)",
    "CREATE INDEX graph_target ON graph_edges(target_node_id)",
    """CREATE TRIGGER forget_index AFTER DELETE ON documents BEGIN
        DELETE FROM livingmemory_memories_fts WHERE rowid=OLD.id;
    END""",
    """CREATE TRIGGER forget_nodes AFTER DELETE ON graph_edges BEGIN
        DELETE FROM graph_nodes WHERE id IN (OLD.source_node_id, OLD.target_node_id)
        AND NOT EXISTS (SELECT 1 FROM graph_edges WHERE source_node_id=graph_nodes.id OR target_node_id=graph_nodes.id);
    END""",
)


@dataclass(frozen=True)
class Scope:
    person: str
    persona: str
    room: str

    @property
    def args(self):
        return self.person, self.persona, self.room


WHERE = "d.person_id=? AND d.persona=? AND d.room=?"


def tokens(text):
    words = re.findall(r"[a-z0-9]+|[一-鿿]", text.casefold())
    return with_cjk_bigrams(words, text)


def facts(text):
    """Conservative first-person evidence only. Questions are not assertions."""
    for sentence in re.split(r"[，,。！!；;\n]", text):
        sentence = sentence.strip()
        if not sentence or any(c in sentence for c in "吗？?"):
            continue
        match = re.fullmatch(
            r"我(?:现在|最近|已经)?(不再喜欢|不喜欢|喜欢|爱吃|爱喝|住在|叫)(.{1,48})",
            sentence,
        )
        if match:
            relation, target = match.groups()
            yield (
                relation.replace("不再喜欢", "不喜欢"),
                target.removesuffix("了").strip(),
            )
        mood = re.fullmatch(
            r"我(?:今天|现在|最近)?(?:心情)?(?:很|有点|非常|好)?(开心|高兴|难过|伤心|焦虑|生气|紧张|平静|疲惫|兴奋|失落)[了啊呀]?",
            sentence,
        )
        if mood:
            yield "心情", mood[1]


def node(db, kind, value):
    key = json.dumps([kind, value])
    db.execute(
        """INSERT OR IGNORE INTO graph_nodes
        (node_key,node_type,node_value,canonical_value,created_at,updated_at)
        VALUES(?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
        (key, kind, value, value.casefold()),
    )
    return db.execute("SELECT id FROM graph_nodes WHERE node_key=?", (key,)).fetchone()[
        0
    ]


def write(db, scope, sender, text, provider, vector, extra_facts=()):
    key = uuid4().hex
    doc = db.execute(
        """INSERT INTO documents
        (doc_id,person_id,persona,room,origin,uid,content,created,provider,vector)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            key,
            *scope.args,
            sender.umo,
            sender.uid,
            text,
            int(time.time()),
            provider if vector else "",
            json.dumps(vector) if vector else None,
        ),
    ).lastrowid
    db.execute(
        "INSERT INTO livingmemory_memories_fts(rowid,content) VALUES(?,?)",
        (doc, " ".join(tokens(text))),
    )
    for i, (relation, value) in enumerate(dict.fromkeys([*facts(text), *extra_facts])):
        if value:
            db.execute(
                """INSERT INTO graph_edges(edge_key,source_node_id,target_node_id,
                relation_type,source_memory_id,created_at,updated_at)
                VALUES(?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                (
                    f"{key}-{i}",
                    node(db, "subject", "本人"),
                    node(db, "object", value),
                    relation,
                    doc,
                ),
            )
    return doc


def profile(db, scope):
    # Resolve contradictory claims at read time, including after merges/deletions.
    rows = db.execute(
        """SELECT e.relation_type,n.node_value,d.id,d.created FROM documents d
        JOIN graph_edges e ON e.source_memory_id=d.id JOIN graph_nodes n ON e.target_node_id=n.id
        WHERE """
        + WHERE
        + " ORDER BY d.id DESC,e.id DESC LIMIT 256",
        scope.args,
    )
    seen = set()
    current = []
    old = set()
    for kind, value, doc, created in rows:
        slot = (
            ("single", kind)
            if kind in ("住在", "叫", "心情")
            else ("preference", value.casefold())
        )
        if slot in seen:
            old.add(doc)
        else:
            seen.add(slot)
            current.append(
                {"relation": kind, "value": value, "id": doc, "created": created}
            )
    return current[:12], old


def memory_page(db, person, scope, query, page, start, end):
    where = "d.created BETWEEN ? AND ?"
    args = (start, end)
    if scope:
        where += " AND " + WHERE
        args += scope.args
    elif person:
        where += " AND d.person_id=?"
        args += (person,)
    if query:
        where += " AND instr(lower(d.content), lower(?)) > 0"
        args += (query,)
    return read_page(
        db,
        f"""SELECT d.id,d.content,d.created,d.origin,d.uid,d.person_id,p.name AS person_name,
                   d.persona,d.room,d.vector IS NOT NULL AS indexed
            FROM documents d JOIN people p ON p.person_id=d.person_id
            WHERE {where} ORDER BY d.created DESC,d.id DESC""",
        args,
        page,
        20,
    )


def graph_page(db, scope, query, page):
    return read_page(
        db,
        f"""WITH links AS (
            SELECT s.id AS source_id,s.node_value AS source,e.relation_type AS relation,
                   n.id AS target_id,n.node_value AS target,count(DISTINCT d.id) AS evidence_count,
                   max(d.id) AS latest_id
            FROM documents d JOIN graph_edges e ON e.source_memory_id=d.id
            JOIN graph_nodes s ON s.id=e.source_node_id
            JOIN graph_nodes n ON n.id=e.target_node_id
            WHERE {WHERE} AND e.status='active'
            AND (?='' OR instr(lower(n.node_value || ' ' || e.relation_type),lower(?))>0)
            GROUP BY s.id,e.relation_type,n.id
        )
        SELECT links.*,d.content,d.created,d.origin,d.uid
        FROM links JOIN documents d ON d.id=links.latest_id
        ORDER BY links.latest_id DESC,links.source_id,links.relation,links.target_id""",
        (*scope.args, query, query),
        page,
        12,
    )


def read_page(db, sql, args, page, size):
    total = db.execute(f"SELECT count(*) FROM ({sql})", args).fetchone()[0]
    page = min(page, max(1, (total + size - 1) // size))
    rows = db.execute(f"{sql} LIMIT ? OFFSET ?", (*args, size, (page - 1) * size))
    return {
        "items": [dict(row) for row in rows],
        "total": total,
        "page": page,
        "size": size,
    }


def search(db, scope, query, limit, provider="", vector=None, start=0, end=2**62):
    clauses = WHERE + " AND d.created BETWEEN ? AND ?"
    args = (*scope.args, start, end)
    current, old = profile(db, scope)
    result = {"profile": current, "items": [], "vector": bool(vector)}
    fields = "d.id,d.content,d.created,d.origin,d.uid"

    def hit(row, score):
        return Hit(row["id"], score, row["content"], dict(row))

    if not query:
        result["items"] = [
            dict(r)
            for r in db.execute(
                f"SELECT {fields} FROM documents d WHERE {clauses} ORDER BY d.id DESC LIMIT ?",
                (*args, limit),
            )
        ]
        return result
    lex = []
    terms = [
        t
        for t in tokens(query)
        if len(t) > 1 or is_single_han(query) or t == query.casefold()
    ]
    if terms:
        expr = " OR ".join('"' + t + '"' for t in terms[:100])
        rows = db.execute(
            f"""SELECT {fields},rank FROM livingmemory_memories_fts f
            JOIN documents d ON d.id=f.rowid WHERE {clauses} AND livingmemory_memories_fts MATCH ?
            ORDER BY rank,d.id DESC LIMIT ?""",
            (*args, expr, limit * 5),
        )
        lex = [hit(r, -r["rank"]) for r in rows if r["id"] not in old]
    dense = []
    if vector:
        rows = db.execute(
            f"SELECT {fields},d.vector FROM documents d WHERE {clauses} AND provider=? AND vector IS NOT NULL",
            (*args, provider),
        )
        for r in rows:
            other = json.loads(r["vector"])
            if len(other) != len(vector) or r["id"] in old:
                continue
            score = math.fsum(a * b for a, b in zip(vector, other))
            if score >= 0.45:
                metadata = dict(r)
                del metadata["vector"]
                dense.append(hit(metadata, score))
        dense.sort(key=lambda item: -item.score)
    fused = RRFFusion().fuse(lex, dense[: limit * 5], limit)
    result["items"] = [
        dict(
            h.metadata,
            score=round(h.rrf_score, 6),
            bm25=h.bm25_score,
            cosine=h.vector_score,
        )
        for h in fused
    ]
    return result


def valid_recall(db, settings, sender, scope, data):
    if lookup(db, sender, settings).person_id != scope.person:
        return False
    ids = {row["id"] for row in [*data["items"], *data["profile"]]}
    if not ids:
        return True
    placeholders = ",".join("?" for _ in ids)
    count = db.execute(
        f"SELECT count(*) FROM documents d WHERE {WHERE} AND d.id IN ({placeholders})",
        (*scope.args, *ids),
    ).fetchone()[0]
    return count == len(ids)


def exchange(db, settings, sender, person, persona, text, vector, extra_facts=()):
    # Recheck the binding after awaiting the embedding provider.
    if not settings.memory_enabled or (
        not sender.private and not settings.memory_group
    ):
        return
    if not person or lookup(db, sender, settings).person_id != person:
        return
    scope = Scope(person, persona, "" if sender.private else sender.umo)
    result = search(
        db,
        scope,
        text,
        settings.memory_limit * (3 if settings.memory_rerank_provider else 1),
        settings.memory_provider,
        vector,
    )
    write(db, scope, sender, text, settings.memory_provider, vector, extra_facts)
    return result
