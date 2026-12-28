import asyncio
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from astrbot_plugin_humanizing_art.core.config_manager import Settings
from astrbot_plugin_humanizing_art.models.identity import (
    Binding,
    Conflict,
    Invalid,
    Sender,
)
from astrbot_plugin_humanizing_art.modules.identity.service import IdentityService
from astrbot_plugin_humanizing_art.storage.database import Database


def sender(uid="123", platform="q", nickname="", group=""):
    origin = "GroupMessage:" + group if group else "FriendMessage:" + uid
    return Sender.parse(platform, uid, platform + ":" + origin, nickname)


def account(uid="123", platform="q"):
    return {"uid": uid, "platform": platform}


class IdentityTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Database(Path(tmp.name) / "活人术" / "identity.sqlite3")
        await self.db.open()
        self.addAsyncCleanup(self.db.close)
        self.ids = IdentityService(self.db, Settings())

    async def add(self, key, *bindings, aliases=None):
        return await self.ids.action(
            {
                "action": "save",
                "person_id": key,
                "name": key,
                "bindings": list(bindings),
                "aliases": aliases or [],
            }
        )

    async def all(self):
        return (await self.ids.list_profiles())["profiles"]

    async def test_same_person_different_accounts(self):
        await self.add("p1", account(), account("abc", "web"))
        a = await self.ids.resolve(sender())
        b = await self.ids.resolve(sender("abc", "web"))
        self.assertEqual(a.person_id, b.person_id)
        self.assertEqual(b.person_id, "p1")
        self.assertEqual((await self.ids.resolve(sender(group="room"))).person_id, "p1")

    async def test_auto_accounts_never_join_by_nickname_or_uid(self):
        a = await self.ids.resolve(sender(nickname="Bob"))
        b = await self.ids.resolve(sender(platform="q2", nickname="Bob"))
        c = await self.ids.resolve(sender("456", nickname="Bob"))
        self.assertEqual(len({a.person_id, b.person_id, c.person_id}), 3)
        self.assertFalse(c.warning)
        self.assertNotIn("Bob", json.dumps(await self.all()))
        group = await self.ids.resolve(sender(group="1"))
        self.assertNotEqual(group.person_id, a.person_id)
        self.assertNotEqual(
            (await self.ids.resolve(sender("456", group="1"))).person_id,
            group.person_id,
        )
        self.assertEqual(
            (await self.ids.resolve(sender(group="1"))).person_id, group.person_id
        )
        profiles = {p["person_id"]: p for p in await self.all()}
        self.assertEqual(
            profiles[a.person_id]["bindings"],
            [{"platform": "q", "uid": "", "umo": "q:FriendMessage:123"}],
        )
        self.assertEqual(
            profiles[group.person_id]["bindings"],
            [{"platform": "q", "uid": "123", "umo": "q:GroupMessage:1"}],
        )

    async def test_restart_and_unbind(self):
        await self.add("p1", account(), account("456"))
        p = (await self.all())[0]
        p["bindings"].pop()
        await self.ids.action({**p, "action": "save"})
        await self.db.close()
        await self.db.open()
        self.assertEqual((await self.ids.resolve(sender())).person_id, "p1")
        self.assertNotEqual((await self.ids.resolve(sender("456"))).person_id, "p1")

    async def test_combined_group_binding(self):
        await self.add("a", {"uid": "123", "umo": "q:GroupMessage:room"})
        self.assertEqual((await self.ids.resolve(sender(group="room"))).person_id, "a")
        self.assertNotEqual(
            (await self.ids.resolve(sender("9", group="room"))).person_id, "a"
        )
        self.assertNotEqual(
            (await self.ids.resolve(sender(group="else"))).person_id, "a"
        )
        self.assertNotEqual((await self.ids.resolve(sender())).person_id, "a")

    async def test_private_umo_and_auto(self):
        a = await self.ids.resolve(sender(group="g"))
        await self.add("a", {"umo": "q:FriendMessage:123"})
        self.assertEqual((await self.ids.resolve(sender())).person_id, "a")
        self.assertEqual(
            (await self.ids.resolve(sender(group="g"))).person_id, a.person_id
        )

    async def test_private_origin_without_uid(self):
        private = Sender.parse("chat", "", "chat:FriendMessage:session")
        preview = await self.ids.action({"action": "preview", "umo": private.umo})
        self.assertEqual(preview["uid"], "session")
        self.assertEqual(await self.all(), [])
        auto = await self.ids.resolve(private)
        self.assertIsNotNone(auto.person_id)
        self.assertEqual((await self.ids.resolve(private)).person_id, auto.person_id)
        with self.assertRaises(Invalid):
            Sender.parse("chat", "", "chat:GroupMessage:g")

    async def test_groups_cannot_bind_as_one_person(self):
        with self.assertRaises(Invalid):
            await self.add("a", {"umo": "q:GroupMessage:r"})
        with self.assertRaises(Invalid):
            Sender.parse("q", "1", "q:FriendMessage:r", private=False)
        self.assertEqual(await self.all(), [])

    async def test_detect_ambiguous_origin_at_runtime(self):
        await self.add("a", account())
        await self.add("b", {"umo": "q:FriendMessage:session:42"})
        result = await self.ids.resolve(
            Sender.parse("q", "123", "q:FriendMessage:session:42")
        )
        self.assertEqual((result.match, result.person_id), ("conflict", None))
        self.assertEqual(len(await self.all()), 2)

    async def test_duplicate_and_overlapping_ownership(self):
        await self.add("a", account())
        for row in (account(), {"umo": "q:GroupMessage:room", "uid": "123"}):
            with self.assertRaises(Conflict):
                await self.add("b", row)
        with self.assertRaises(Invalid):
            await self.add("c", account("2"), account("2"))
        self.assertEqual(len(await self.all()), 1)

    async def test_optimistic_lock_and_atomic_validation(self):
        await self.add("manual", account("1"))
        await self.add("taken", account("2"))
        write = {
            "action": "save",
            "person_id": "manual",
            "name": "new",
            "revision": 1,
            "bindings": [account("2")],
        }
        with self.assertRaises(Conflict):
            await self.ids.action(write)
        self.assertEqual((await self.ids.resolve(sender("1"))).person_id, "manual")
        write["bindings"] = [account("1")]
        await self.ids.action(write)
        with self.assertRaises(Conflict):
            await self.ids.action(write)

    async def test_nickname_normalization_and_protection(self):
        await self.add("Alice", account(), aliases=["小明", "小明", "aLiCe"])
        self.assertEqual((await self.all())[0]["aliases"], ["小明"])
        self.assertEqual((await self.ids.resolve(sender(nickname="小明"))).warning, "")
        impostor = sender("b", nickname=" Ａl IＣＥ ")
        self.assertEqual((await self.ids.resolve(impostor)).warning, "exact")
        self.assertEqual(
            (await self.ids.resolve(sender("b", nickname="小\u200b明"))).warning,
            "exact",
        )
        self.assertEqual(
            (await self.ids.resolve(sender("b", nickname="小明2"))).warning, ""
        )
        other = IdentityService(self.db, Settings(nickname_contains=True))
        self.assertEqual(
            (await other.resolve(sender("b", nickname="小明2"))).warning, "contains"
        )
        other = IdentityService(self.db, Settings(nickname_check=False))
        self.assertEqual((await other.resolve(impostor)).warning, "")

    async def test_concurrent_first_seen_is_unique(self):
        second = Database(self.db.path)
        await second.open()
        self.addAsyncCleanup(second.close)
        services = [self.ids, IdentityService(second, Settings())]
        people = await asyncio.gather(
            *(services[i % 2].resolve(sender()) for i in range(50))
        )
        self.assertEqual(len({p.person_id for p in people}), 1)
        self.assertEqual(len(await self.all()), 1)

    async def test_dry_run_and_auto_off(self):
        result = await self.ids.action(
            {"action": "preview", "uid": "123", "umo": "q:FriendMessage:123"}
        )
        self.assertEqual(result["match"], "unknown")
        disabled = IdentityService(self.db, Settings(auto_register=False))
        self.assertEqual((await disabled.resolve(sender())).person_id, None)
        self.assertEqual(await self.all(), [])

    async def test_auto_merge_and_chain(self):
        auto = (await self.ids.resolve(sender())).person_id
        await self.add("Alice", account("a"))
        await self.add("Betty", account("b"))
        for source, target, rev in [(auto, "Alice", 1), ("Alice", "Betty", 2)]:
            await self.ids.action(
                {
                    "action": "merge",
                    "source": source,
                    "target": target,
                    "source_revision": rev,
                    "target_revision": 1,
                }
            )
        self.assertEqual(len(await self.all()), 1)
        self.assertEqual(await self.ids.canonical(auto), "Betty")
        self.assertEqual(await self.ids.canonical("Alice"), "Betty")
        self.assertEqual((await self.ids.resolve(sender())).person_id, "Betty")
        self.assertEqual((await self.all())[0]["aliases"], ["Alice"])
        with self.assertRaises(Conflict):
            await self.add("Alice")

    async def test_delete_clears_bindings_and_redirects(self):
        await self.add("source", account("123"))
        await self.add("target", account("456"))
        await self.ids.action(
            {
                "action": "merge",
                "source": "source",
                "target": "target",
                "source_revision": 1,
                "target_revision": 1,
            }
        )
        payload = {"action": "delete", "person_id": "target", "revision": 1}
        with self.assertRaises(Conflict):
            await self.ids.action(payload)
        await self.ids.action({**payload, "revision": 2})
        self.assertEqual(await self.all(), [])
        self.assertIsNone(await self.ids.canonical("source"))
        self.assertIsNone(await self.ids.canonical("target"))
        self.assertIsNone((await self.ids.resolve(sender(), preview=True)).person_id)
        self.assertEqual((await self.ids.resolve(sender())).match, "auto")

    async def test_stale_merge_keeps_both(self):
        await self.add("a", account())
        await self.add("b", account("456"))
        with self.assertRaises(Conflict):
            await self.ids.action(
                {
                    "action": "merge",
                    "source": "a",
                    "target": "b",
                    "source_revision": 1,
                    "target_revision": 3,
                }
            )
        self.assertEqual(len(await self.all()), 2)

    async def test_paging_and_search(self):
        for i in range(21):
            await self.ids.resolve(sender(str(1000 + i)))
        self.assertEqual(len(await self.all()), 20)
        self.assertEqual(len((await self.ids.list_profiles(page=2))["profiles"]), 1)
        self.assertEqual((await self.ids.list_profiles(kind="manual"))["count"], 0)
        self.assertEqual((await self.ids.list_profiles(query="q"))["count"], 21)
        self.assertEqual(
            (await self.ids.list_profiles(query="' OR 1=1 --"))["count"], 0
        )

    async def test_malformed_inputs(self):
        for obj in [
            {},
            {"uid": "unknown", "platform": "q"},
            {"uid": "a", "umo": "x:GroupMessage:"},
            {"uid": "0", "platform": "q"},
            {"umo": "q:OtherMessage:1"},
            {"umo": "q:FriendMessage:u", "platform": "r"},
            {"platform": "q", "uid": 123},
            {"platform": "q", "uid": "\n"},
            {"uid": "x", "platform": "q", "unsupported": 1},
        ]:
            with self.subTest(obj=obj), self.assertRaises(Invalid):
                Binding.parse(obj)
        with self.assertRaises(ValueError):
            Settings.from_config({"auto_register": "false"})
        with self.assertRaises(Invalid):
            await self.ids.action({"action": "delete_all"})

    async def test_reject_future_schema(self):
        await self.db.close()
        with sqlite3.connect(self.db.path) as db:
            db.execute("PRAGMA user_version=99")
        db.close()
        with self.assertRaises(RuntimeError):
            await self.db.open()
