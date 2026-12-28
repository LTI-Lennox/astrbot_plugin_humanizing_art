from dataclasses import asdict, replace

from ...models.identity import Invalid, Sender, validate_id
from . import registry
from .resolver import lookup


class IdentityService:
    def __init__(self, db, settings):
        self.db = db
        self.settings = settings

    async def resolve(self, sender: Sender, *, preview=False):
        def read(db):
            return lookup(db, sender, self.settings)

        result = await self.db.run(read)
        if (
            preview
            or not sender.uid
            or not self.settings.auto_register
            or result.match != "unknown"
        ):
            return result

        def create(db):
            # Another event or a dashboard edit may have bound the account.
            current = read(db)
            if current.match != "unknown":
                return current
            return replace(
                current, person_id=registry.register_account(db, sender), match="auto"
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
        if action == "preview":
            umo = payload.get("umo")
            sender = Sender.parse(
                umo.split(":", 1)[0] if isinstance(umo, str) else "",
                payload.get("uid"),
                umo,
                payload.get("nickname", ""),
            )
            return asdict(await self.resolve(sender, preview=True))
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
        raise Invalid("未知的身份管理操作")
