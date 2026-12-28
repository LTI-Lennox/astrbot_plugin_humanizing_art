import asyncio
from dataclasses import asdict, replace

from ...models.identity import Conflict, Invalid, Sender, validate_id
from . import registry
from .resolver import lookup


class IdentityService:
    def __init__(self, db, settings, config=None):
        self.db = db
        self.settings = settings
        self.config = config
        self._settings_lock = asyncio.Lock()

    async def change_setting(self, key, value, expected):
        async with self._settings_lock:
            previous = asdict(self.settings)
            if not isinstance(key, str) or key not in previous:
                raise Invalid("设置项或开关值无效")
            if expected != previous:
                raise Conflict("设置已在其他页面更改，请刷新后重试")
            if self.config is None:
                raise Invalid("插件配置未加载，请重载活人术")
            try:
                updated = replace(self.settings, **{key: value})
            except ValueError as exc:
                raise Invalid(str(exc)) from exc
            memory = getattr(self, "memory", None)
            if memory:
                memory.models.validate_setting(key, value)
            try:
                saved = await self.config.save_config_async({key: value})
            except Exception:
                self.config[key] = previous[key]
                raise
            if not saved:
                raise Conflict("配置发生变化，请刷新后重试")
            self.settings = updated
            return asdict(updated)

    async def resolve(self, sender: Sender, *, preview=False):
        def read(db):
            return lookup(db, sender, self.settings)

        result = await self.db.run(read)
        if preview or not self.settings.auto_register or result.match != "unknown":
            return result

        def create(db):
            # Another event or a dashboard edit may have bound the account.
            current = read(db)
            if current.match != "unknown" or not self.settings.auto_register:
                return current
            return replace(
                current, person_id=registry.register_origin(db, sender), match="auto"
            )

        return await self.db.run(create, write=True)

    async def canonical(self, person_id):
        key = validate_id(person_id)
        return await self.db.run(lambda db: registry.canonical(db, key))

    async def list_profiles(self, query="", kind="all", page=1):
        result = await self.db.run(lambda db: registry.listing(db, query, kind, page))
        return {**result, "settings": asdict(self.settings)}

    async def action(self, payload):
        if not isinstance(payload, dict):
            raise Invalid("请求应为 JSON 对象")
        action = payload.get("action")
        if action in (
            "memory_scopes",
            "memory_search",
            "memory_delete",
            "memory_list",
            "memory_graph",
            "memory_models",
        ):
            return await self.memory.action(payload)
        if action in (
            "appearance_list",
            "appearance_get",
            "appearance_save",
            "appearance_delete",
            "appearance_key",
        ):
            return await self.appearance.action(payload)
        if action in ("creation_jobs", "creation_key"):
            return await self.creation.action(payload)
        if action in ("schedule_list", "schedule_calendar"):
            return await self.schedule.listing(payload)
        if action in (
            "appearance_planner",
            "appearance_asset_photo",
            "appearance_asset_save",
            "appearance_asset_delete",
            "appearance_profile_save",
            "appearance_profile_delete",
            "appearance_bind",
        ):
            return await self.appearance.planner_action(payload)
        if action == "soul_states":
            return await self.soul.states(payload)
        if action == "setting":
            return await self.change_setting(
                payload.get("key"), payload.get("value"), payload.get("expected")
            )
        if action == "preview":
            umo = payload.get("umo")
            sender = Sender.parse(
                umo.split(":", 1)[0] if isinstance(umo, str) else "",
                payload.get("uid"),
                umo,
                payload.get("nickname", ""),
            )
            return {
                **asdict(await self.resolve(sender, preview=True)),
                "uid": sender.uid or sender.private_umo_uid,
            }
        if action == "list":
            return await self.list_profiles(
                payload.get("query", ""),
                payload.get("kind", "all"),
                payload.get("page", 1),
            )
        if action == "save":
            return await self.db.run(lambda db: registry.save(db, payload), write=True)
        if action == "merge":
            return await self.db.run(lambda db: registry.merge(db, payload), write=True)
        if action == "delete":
            return await self.db.run(
                lambda db: registry.delete(db, payload), write=True
            )
        raise Invalid("未知的身份管理操作")
