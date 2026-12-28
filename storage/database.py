"""SQLite unit of work. Connections are used only inside serialized worker calls."""

import asyncio
import sqlite3
import threading
from pathlib import Path

from ..modules.appearance.planner import PLANNER_SCHEMA
from ..modules.appearance.store import APPEARANCE_SCHEMA
from ..modules.memory.soul_state import SOUL_SCHEMA
from ..modules.memory.store import MEMORY_SCHEMA
from ..modules.schedule.store import SCHEDULE_SCHEMA

_SCHEMA = (
    """CREATE TABLE people (
        person_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        aliases TEXT NOT NULL,
        automatic INTEGER NOT NULL CHECK(automatic IN (0,1)),
        revision INTEGER NOT NULL DEFAULT 1,
        created INTEGER NOT NULL,
        updated INTEGER NOT NULL
    )""",
    """CREATE TABLE bindings (
        platform TEXT NOT NULL, uid TEXT NOT NULL, umo TEXT NOT NULL,
        person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
        PRIMARY KEY(platform, uid, umo),
        CHECK(uid <> '' OR umo <> '')
    )""",
    "CREATE INDEX bindings_owner ON bindings(person_id)",
    "CREATE INDEX bindings_origin ON bindings(umo, uid)",
    """CREATE TABLE protected_names (
        normalized TEXT NOT NULL,
        person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
        PRIMARY KEY(normalized, person_id)
    )""",
    "CREATE INDEX names_owner ON protected_names(person_id)",
    """CREATE TABLE redirects (
        old_id TEXT PRIMARY KEY,
        person_id TEXT NOT NULL REFERENCES people(person_id)
    )""",
    "CREATE INDEX redirects_target ON redirects(person_id)",
)


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._db = None

    def _open(self):
        with self._lock:
            if self._db is not None:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(
                self.path, isolation_level=None, check_same_thread=False
            )
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    for statement in _SCHEMA:
                        db.execute(statement)
                    db.execute("PRAGMA user_version = 1")
                    version = 1
                if version == 1:
                    for statement in MEMORY_SCHEMA:
                        db.execute(statement)
                    db.execute("PRAGMA user_version = 2")
                    version = 2
                if version == 2:
                    db.execute(
                        """CREATE TABLE dashboard_preferences (
                            username TEXT PRIMARY KEY,
                            page TEXT NOT NULL CHECK(page IN ('identity', 'memory'))
                        )"""
                    )
                    db.execute("PRAGMA user_version = 3")
                    version = 3
                if version == 3:
                    db.execute(SOUL_SCHEMA)
                    db.execute(
                        "ALTER TABLE dashboard_preferences RENAME TO old_preferences"
                    )
                    db.execute("""CREATE TABLE dashboard_preferences (
                        username TEXT PRIMARY KEY,
                        page TEXT NOT NULL CHECK(page IN ('identity','memory','soul'))
                    )""")
                    db.execute(
                        "INSERT INTO dashboard_preferences SELECT * FROM old_preferences"
                    )
                    db.execute("DROP TABLE old_preferences")
                    db.execute("PRAGMA user_version = 4")
                    version = 4
                if version == 4:
                    db.execute(
                        "ALTER TABLE soul_states ADD COLUMN last_reply INTEGER NOT NULL DEFAULT 0"
                    )
                    db.execute(
                        "UPDATE soul_states SET last_reply=updated WHERE decision='回复'"
                    )
                    db.execute("PRAGMA user_version = 5")
                    version = 5
                if version == 5:
                    db.execute(SCHEDULE_SCHEMA)
                    db.execute(
                        "ALTER TABLE dashboard_preferences RENAME TO old_preferences"
                    )
                    db.execute("""CREATE TABLE dashboard_preferences (
                        username TEXT PRIMARY KEY,
                        page TEXT NOT NULL CHECK(page IN ('identity','memory','soul','schedule'))
                    )""")
                    db.execute(
                        "INSERT INTO dashboard_preferences SELECT * FROM old_preferences"
                    )
                    db.execute("DROP TABLE old_preferences")
                    db.execute("PRAGMA user_version = 6")
                    version = 6
                if version == 6:
                    db.execute(APPEARANCE_SCHEMA)
                    db.execute(
                        "ALTER TABLE dashboard_preferences RENAME TO old_preferences"
                    )
                    db.execute("""CREATE TABLE dashboard_preferences (
                        username TEXT PRIMARY KEY,
                        page TEXT NOT NULL CHECK(page IN ('identity','memory','soul','schedule','appearance'))
                    )""")
                    db.execute(
                        "INSERT INTO dashboard_preferences SELECT * FROM old_preferences"
                    )
                    db.execute("DROP TABLE old_preferences")
                    db.execute("PRAGMA user_version = 7")
                    version = 7
                if version == 7:
                    db.execute(
                        "ALTER TABLE dashboard_preferences RENAME TO old_preferences"
                    )
                    db.execute("""CREATE TABLE dashboard_preferences (
                        username TEXT PRIMARY KEY,
                        page TEXT NOT NULL CHECK(page IN ('identity','memory','soul','schedule','appearance','creation'))
                    )""")
                    db.execute(
                        "INSERT INTO dashboard_preferences SELECT * FROM old_preferences"
                    )
                    db.execute("DROP TABLE old_preferences")
                    db.execute("PRAGMA user_version = 8")
                    version = 8
                if version == 8:
                    for statement in PLANNER_SCHEMA:
                        db.execute(statement)
                    db.execute("PRAGMA user_version = 9")
                elif version != 9:
                    raise RuntimeError("身份数据库来自更高版本，请先升级活人术")
                db.commit()
            except BaseException:
                db.close()
                raise
            self._db = db

    async def open(self):
        await asyncio.to_thread(self._open)

    def _run(self, work, write):
        with self._lock:
            if self._db is None:
                raise RuntimeError("身份数据库未就绪")
            with self._db as db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                return work(db)

    async def run(self, work, *, write=False):
        return await asyncio.to_thread(self._run, work, write)

    def _close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    async def close(self):
        await asyncio.to_thread(self._close)
