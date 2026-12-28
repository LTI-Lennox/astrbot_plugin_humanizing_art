"""Reusable appearance configurations, persona assignments and typed visual references."""

import base64
import sqlite3

from ...models.identity import Conflict, Invalid, clean

KINDS = ("body", "face", "pose", "outfit")
VIEWS = ("front", "side", "back")
PLANNER_SCHEMA = (
    """CREATE TABLE look_assets(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL CHECK(kind IN ('body','face','pose','outfit')),
        name TEXT NOT NULL, description TEXT NOT NULL,
        front BLOB NOT NULL, side BLOB, back BLOB, revision INTEGER NOT NULL
    )""",
    """CREATE TABLE look_profiles(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, description TEXT NOT NULL,
        body INTEGER REFERENCES look_assets(id), face INTEGER REFERENCES look_assets(id),
        pose INTEGER REFERENCES look_assets(id), outfit INTEGER REFERENCES look_assets(id),
        revision INTEGER NOT NULL
    )""",
    """CREATE TABLE look_bindings(
        persona TEXT PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES look_profiles(id)
    )""",
)


def identifier(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise Invalid("素材或外貌配置编号无效")
    return value


def overview(db):
    return {
        "assets": [
            dict(row)
            for row in db.execute(
                """SELECT id,kind,name,description,revision,side IS NOT NULL AS has_side,
               back IS NOT NULL AS has_back FROM look_assets ORDER BY id DESC"""
            )
        ],
        "profiles": [
            dict(row)
            for row in db.execute("SELECT * FROM look_profiles ORDER BY id DESC")
        ],
        "bindings": [
            dict(row)
            for row in db.execute("SELECT * FROM look_bindings ORDER BY persona")
        ],
    }


def photo(db, payload):
    asset = identifier(payload.get("id"))
    view = payload.get("view", "front")
    if view not in VIEWS:
        raise Invalid("未知参考视角")
    record = db.execute(
        f"SELECT {view} FROM look_assets WHERE id=?", (asset,)
    ).fetchone()
    if not record or not record[0]:
        return {"image": ""}
    return {"image": base64.b64encode(record[0]).decode("ascii")}


def previous(db, table, payload):
    key = payload.get("id")
    revision = payload.get("revision", 0)
    if type(revision) is not int or revision < 0:
        raise Invalid("版本无效")
    if key is None and revision == 0:
        return None, None
    key = identifier(key)
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
    if not row or row["revision"] != revision:
        raise Conflict("记录已变更，请刷新后重试")
    return key, row


def save_asset(db, payload, photos):
    key, current = previous(db, "look_assets", payload)
    kind = payload.get("kind")
    if kind not in KINDS or (current and current["kind"] != kind):
        raise Invalid("素材类型无效")
    name = clean(payload.get("name"), "素材名称", 80)
    description = clean(payload.get("description", ""), "素材说明", 500, optional=True)
    images = [photos.get(view, current[view] if current else None) for view in VIEWS]
    if not images[0] or (kind != "body" and any(images[1:])):
        raise Invalid("请上传主图。侧面和背面仅用于角色卡")
    if current:
        db.execute(
            """UPDATE look_assets SET name=?,description=?,front=?,side=?,back=?,revision=revision+1
               WHERE id=?""",
            (name, description, *images, key),
        )
        return {"id": key, "revision": current["revision"] + 1}
    row = db.execute(
        """INSERT INTO look_assets(kind,name,description,front,side,back,revision)
           VALUES(?,?,?,?,?,?,1)""",
        (kind, name, description, *images),
    )
    return {"id": row.lastrowid, "revision": 1}


def save_profile(db, payload):
    key, current = previous(db, "look_profiles", payload)
    name = clean(payload.get("name"), "外貌配置名称", 80)
    description = clean(payload.get("description", ""), "形象说明", 500, optional=True)
    assets = []
    for kind in KINDS:
        value = payload.get(kind)
        if value is not None:
            match = db.execute(
                "SELECT kind FROM look_assets WHERE id=?", (identifier(value),)
            ).fetchone()
            if not match or match[0] != kind:
                raise Invalid("所选素材已不存在或类型不匹配")
        assets.append(value)
    if not any(assets[:2]):
        raise Invalid("请至少选择一张角色卡或人像参考")
    if current:
        db.execute(
            """UPDATE look_profiles SET name=?,description=?,body=?,face=?,pose=?,outfit=?,
               revision=revision+1 WHERE id=?""",
            (name, description, *assets, key),
        )
        return {"id": key, "revision": current["revision"] + 1}
    row = db.execute(
        "INSERT INTO look_profiles(name,description,body,face,pose,outfit,revision) VALUES(?,?,?,?,?,?,1)",
        (name, description, *assets),
    )
    return {"id": row.lastrowid, "revision": 1}


def delete(db, payload, table):
    key, _ = previous(db, table, payload)
    if key is None:
        raise Invalid("请选择要删除的记录")
    try:
        db.execute(f"DELETE FROM {table} WHERE id=?", (key,))
    except sqlite3.IntegrityError as exc:
        raise Conflict("记录仍被引用。请先解除关联") from exc
    return {}


def bind(db, payload):
    persona = clean(payload.get("persona", ""), "人格", 256, optional=True)
    profile = payload.get("profile")
    if profile is None:
        db.execute("DELETE FROM look_bindings WHERE persona=?", (persona,))
        return {}
    if not db.execute(
        "SELECT id FROM look_profiles WHERE id=?", (identifier(profile),)
    ).fetchone():
        raise Invalid("外貌配置不存在")
    db.execute(
        """INSERT INTO look_bindings VALUES(?,?)
           ON CONFLICT(persona) DO UPDATE SET profile_id=excluded.profile_id""",
        (persona, profile),
    )
    return {}


def selection(db, persona, has_schedule_outfit):
    profile = db.execute(
        """SELECT p.* FROM look_bindings b JOIN look_profiles p ON p.id=b.profile_id
           WHERE b.persona=?""",
        (persona,),
    ).fetchone()
    if profile:
        photos = []
        description = [profile["description"]]
        for kind, label in zip(
            KINDS, ("角色身材", "面部", "动作", "服装"), strict=True
        ):
            if not profile[kind] or (kind == "outfit" and has_schedule_outfit):
                continue
            asset = db.execute(
                "SELECT * FROM look_assets WHERE id=?", (profile[kind],)
            ).fetchone()
            description.append(
                f"{label}参考：{asset['name']} {asset['description']}".strip()
            )
            for view, title in zip(VIEWS, ("正面", "侧面", "背面"), strict=True):
                if asset[view]:
                    photos.append((label + " " + title, asset[view]))
        return photos, " ".join(filter(None, description))
    old = db.execute(
        "SELECT image,description FROM appearance_references WHERE persona=?",
        (persona,),
    ).fetchone()
    if old:
        return old["image"], old["description"]
    if persona:
        return selection(db, "", has_schedule_outfit)
    return None
