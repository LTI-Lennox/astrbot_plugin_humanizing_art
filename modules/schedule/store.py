"""Persist daily plans in the identity transaction."""

import json

SCHEDULE_SCHEMA = """CREATE TABLE daily_schedules (
    person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
    persona TEXT NOT NULL, origin TEXT NOT NULL, timezone TEXT NOT NULL,
    day TEXT NOT NULL, plan TEXT NOT NULL,
    PRIMARY KEY(person_id,persona,origin,timezone,day)
)"""


def read(db, key, day):
    row = db.execute(
        """SELECT plan FROM daily_schedules
           WHERE person_id=? AND persona=? AND origin=? AND timezone=? AND day=?""",
        (*key, day),
    ).fetchone()
    return json.loads(row["plan"]) if row else None


def history(db, key, start, day):
    return [
        json.loads(row["plan"])
        for row in db.execute(
            """SELECT plan FROM daily_schedules
               WHERE person_id=? AND persona=? AND origin=? AND timezone=?
                 AND day>=? AND day<? ORDER BY day DESC""",
            (*key, start, day),
        )
    ]


def write(db, key, day, plan):
    db.execute(
        "INSERT OR IGNORE INTO daily_schedules VALUES(?,?,?,?,?,?)",
        (*key, day, json.dumps(plan, ensure_ascii=False)),
    )
    return read(db, key, day)


def merge_plans(db, source, target):
    db.execute(
        """INSERT OR IGNORE INTO daily_schedules
           SELECT ?,persona,origin,timezone,day,plan FROM daily_schedules WHERE person_id=?""",
        (target, source),
    )


SEARCH = """FROM daily_schedules d JOIN people p USING(person_id)
    WHERE (instr(lower(p.name), lower(?)) OR instr(lower(d.persona), lower(?))
        OR instr(lower(d.origin), lower(?)) OR instr(d.day, ?))"""


def listing(db, page, query, day=None):
    criteria = SEARCH + (" AND d.day=?" if day else "")
    params = (query,) * 4 + ((day,) if day else ())
    total = db.execute("SELECT count(*) " + criteria, params).fetchone()[0]
    page = min(page, max(1, (total + 9) // 10))
    rows = db.execute(
        "SELECT p.name,d.person_id,d.persona,d.origin,d.timezone,d.day,d.plan "
        + criteria
        + " ORDER BY d.day DESC,d.rowid DESC LIMIT 10 OFFSET ?",
        (*params, (page - 1) * 10),
    )
    return {
        "items": [{**dict(row), "plan": json.loads(row["plan"])} for row in rows],
        "page": page,
        "total": total,
    }


def month_view(db, today, month, day, page, query):
    params = (query,) * 4
    latest = db.execute("SELECT max(d.day) " + SEARCH, params).fetchone()[0]
    if not month:
        month = today[:7]
        if latest and latest[:7] < month:
            month = latest[:7]
    days = {
        row["day"]: row["total"]
        for row in db.execute(
            "SELECT d.day,count(*) AS total "
            + SEARCH
            + " AND d.day BETWEEN ? AND ? GROUP BY d.day ORDER BY d.day",
            (*params, month + "-01", month + "-31"),
        )
    }
    if not day:
        day = (
            today
            if today in days
            else max(days, default=today if today.startswith(month) else month + "-01")
        )
    detail = listing(db, page, query, day)
    return {
        **detail,
        "month": month,
        "day": day,
        "today": today,
        "latest": latest,
        "days": days,
    }
