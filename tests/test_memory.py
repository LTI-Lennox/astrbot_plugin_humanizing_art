import base64
import sqlite3
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import httpx
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from astrbot_plugin_humanizing_art.core.config_manager import Settings
from astrbot_plugin_humanizing_art.core.event_handler import IDENTITY_KEY
from astrbot_plugin_humanizing_art.models.identity import (
    Conflict,
    Identity,
    Invalid,
    Sender,
)
from astrbot_plugin_humanizing_art.modules.appearance import planner
from astrbot_plugin_humanizing_art.modules.appearance.service import (
    AppearanceService,
    image_edit,
)
from astrbot_plugin_humanizing_art.modules.identity.service import IdentityService
from astrbot_plugin_humanizing_art.modules.memory.service import MemoryService
from astrbot_plugin_humanizing_art.modules.schedule.service import ScheduleService
from astrbot_plugin_humanizing_art.modules.soul.service import (
    SoulService,
    local_decision,
)
from astrbot_plugin_humanizing_art.storage.database import _SCHEMA, Database


def source(uid="alice", group="", platform="qq"):
    return Sender.parse(
        platform,
        uid,
        platform + (":GroupMessage:" + group if group else ":FriendMessage:" + uid),
    )


class MemoryTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "memory.sqlite3"
        legacy = sqlite3.connect(path)
        for sql in _SCHEMA:
            legacy.execute(sql)
        legacy.execute("PRAGMA user_version=1")
        legacy.execute("INSERT INTO people VALUES('old','旧档案','[]',0,1,0,0)")
        legacy.commit()
        legacy.close()
        self.db = Database(path)
        await self.db.open()
        self.addAsyncCleanup(self.db.close)
        self.ids = IdentityService(
            self.db, Settings(memory_enabled=True, memory_group=True)
        )
        self.context = Mock()
        self.context.get_all_providers.return_value = []
        self.context.get_all_embedding_providers.return_value = []
        self.context.get_all_rerank_providers.return_value = []
        self.memory = MemoryService(self.ids, self.context, Mock())
        self.ids.memory = self.memory
        self.binding = {"platform": "qq", "uid": "alice"}
        await self.ids.action(
            {
                "action": "save",
                "person_id": "alice",
                "name": "甲",
                "bindings": [self.binding],
            }
        )

    async def send(self, text, sender=None, persona="A", identity=None):
        sender = sender or source()
        extra = {IDENTITY_KEY + ".sender": sender, "_trace_persona_id": persona}
        event = SimpleNamespace(
            message_str=text, get_extra=extra.get, set_extra=extra.__setitem__
        )
        prompt = "base"
        who = identity or await self.ids.resolve(sender)
        for _ in range(2):
            prompt += await self.memory.process(event, who) or ""
        return prompt

    async def preview(self, **kw):
        payload = {
            "action": "memory_search",
            "person_id": "alice",
            "room": "",
            "persona": "A",
        }
        return await self.ids.action({**payload, **kw})

    async def test_upgrade_persistence_and_default_off(self):
        self.assertEqual(await self.ids.canonical("old"), "old")
        self.ids.settings = Settings()
        await self.send("我喜欢茶")
        self.assertFalse((await self.preview())["items"])
        self.ids.settings = Settings(memory_enabled=True)
        await self.send("我喜欢红茶")
        await self.send("群发", source(group="88"))
        await self.db.close()
        await self.db.open()
        scopes = await self.preview(action="memory_scopes")
        self.assertEqual(scopes, [{"room": "", "persona": "A", "total": 1}])

    async def test_private_group_speaker_and_persona(self):
        await self.send("我喜欢私聊秘密")
        a = source(group="88")
        self.assertEqual(await self.send("我喜欢群聊秘密", a), "base")
        self.assertEqual(await self.send("秘密", source(group="99")), "base")
        self.assertEqual(await self.send("秘密", source("bob", "88")), "base")
        self.assertEqual(await self.send("秘密", a, "B"), "base")
        recall = await self.send("秘密", a)
        self.assertIn("群聊秘密", recall)
        self.assertNotIn("私聊秘密", recall)
        self.assertNotIn("群聊秘密", await self.send("秘密"))

    async def test_conflict_and_stale_owner(self):
        await self.send("不可写", identity=Identity(None, "conflict"))
        await self.send("不可写", source("bob"), identity=Identity("alice", "account"))
        self.assertFalse((await self.preview())["items"])

    async def test_merge_unbind_and_cascade(self):
        b = source("other", platform="web")
        key = (await self.ids.resolve(b)).person_id
        await self.send("我喜欢乌龙茶", b)
        await self.ids.action(
            {
                "action": "merge",
                "source": key,
                "target": "alice",
                "source_revision": 1,
                "target_revision": 1,
            }
        )
        self.assertIn("乌龙茶", await self.send("我喜欢什么"))
        self.assertEqual(len((await self.preview(person_id=key))["items"]), 2)
        await self.ids.action(
            {
                "action": "save",
                "person_id": "alice",
                "revision": 2,
                "name": "甲",
                "bindings": [self.binding],
            }
        )
        self.assertEqual(await self.send("乌龙茶", b), "base")
        await self.ids.action({"action": "delete", "person_id": "alice", "revision": 3})
        for table in (
            "graph_nodes",
            "graph_edges",
            "livingmemory_memories_fts",
            "documents",
        ):
            self.assertEqual(
                await self.db.run(
                    lambda db, t=table: db.execute(
                        "SELECT count(*) FROM " + t
                    ).fetchone()[0]
                ),
                int(table in ("documents", "livingmemory_memories_fts")),
            )

    async def test_profile_updates_time_and_delete(self):
        await self.send("我喜欢橙汁，我今天很开心")
        await self.send("我不喜欢橙汁，我现在很难过")
        rows = await self.preview(query="橙汁")
        self.assertEqual(len(rows["items"]), 1)
        self.assertEqual({f["value"] for f in rows["profile"]}, {"橙汁", "难过"})
        self.assertFalse((await self.preview(end=1))["items"])
        doc = rows["items"][0]["id"]
        with self.assertRaises(Invalid):
            await self.preview(action="memory_delete", id=doc, persona="B")
        await self.preview(action="memory_delete", id=doc)
        self.assertIn("开心", str((await self.preview())["profile"]))

    async def test_dense_hybrid_and_fallback(self):
        self.ids.settings = Settings(memory_enabled=True, memory_provider="test")
        model = Mock()
        model.meta.return_value = SimpleNamespace(id="test")
        self.context.get_all_embedding_providers.return_value = [model]
        model.get_embedding = AsyncMock(return_value=[3, 4])
        await self.send("猫咪在阳台")
        self.assertIn("猫咪在阳台", await self.send("宠物在哪里"))
        self.assertTrue((await self.preview(query="阳台"))["vector"])
        model.get_embedding.side_effect = RuntimeError()
        self.assertIn("猫咪在阳台", await self.send("阳台"))
        self.assertFalse((await self.preview(query="阳台"))["vector"])

    async def test_dashboard_pages_are_scoped_and_keep_evidence(self):
        await self.send("我喜欢柠檬茶")
        await self.send("我喜欢柠檬茶")
        await self.send("我喜欢蜂蜜茶", source(group="88"))
        await self.send("我喜欢玄米茶", persona="B")
        for _ in range(20):
            await self.send("普通消息")
        first = await self.preview(action="memory_list")
        second = await self.preview(action="memory_list", page=2)
        self.assertEqual(
            (first["total"], len(first["items"]), len(second["items"])), (22, 20, 2)
        )
        records = await self.preview(action="memory_list", query="柠檬")
        self.assertEqual(records["total"], 2)
        graph = await self.preview(action="memory_graph", query="喜欢")
        self.assertEqual(graph["total"], 1)
        edge = graph["items"][0]
        self.assertEqual(
            (edge["source"], edge["target"], edge["evidence_count"]),
            ("本人", "柠檬茶", 2),
        )
        await self.preview(action="memory_delete", id=edge["latest_id"])
        edge = (await self.preview(action="memory_graph"))["items"][0]
        self.assertEqual(edge["evidence_count"], 1)
        recall = await self.preview(query="柠檬茶")
        self.assertIsNotNone(recall["items"][0]["bm25"])
        self.assertIsNone(recall["items"][0]["cosine"])

    async def test_unfiltered_memory_list_and_optional_person(self):
        await self.send("第一杯茶")
        await self.send("群聊的茶", source(group="88"))
        await self.send("另一人的咖啡", source(uid="bob"))
        action = {"action": "memory_list"}
        unfiltered = await self.ids.action(action)
        self.assertEqual(unfiltered["total"], 3)
        self.assertEqual(len({row["person_id"] for row in unfiltered["items"]}), 2)
        self.assertEqual((await self.ids.action({**action, "query": " "})), unfiltered)
        filtered = await self.ids.action({**action, "query": "咖啡"})
        item = filtered["items"][0]
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(
            (await self.ids.action({**action, "person_id": "alice"}))["total"], 2
        )
        self.assertEqual((await self.preview(action="memory_list"))["total"], 1)
        with self.assertRaises(Invalid):
            await self.ids.action({**action, "persona": "A", "room": ""})
        await self.ids.action(
            {
                "action": "memory_delete",
                "id": item["id"],
                "person_id": item["person_id"],
                "persona": item["persona"],
                "room": item["room"],
            }
        )
        self.assertEqual((await self.ids.action(action))["total"], 2)

    async def test_models_only_show_typed_options_and_run_selected_roles(self):
        def provider(key):
            model = Mock()
            model.meta.return_value = SimpleNamespace(id=key)
            model.get_model.return_value = key + "-model"
            return model

        reranker, primary, fallback = (
            provider(key) for key in ("rank", "llm", "backup")
        )
        self.context.get_all_rerank_providers.return_value = [reranker]
        self.context.get_all_providers.return_value = [primary, fallback]
        self.ids.settings = Settings(
            memory_enabled=True,
            memory_limit=1,
            memory_rerank_provider="rank",
            memory_llm_provider="llm",
            memory_llm_fallbacks=["backup"],
        )
        catalog = await self.ids.action({"action": "memory_models"})
        self.assertEqual(catalog["embedding"], [])
        self.assertEqual(catalog["rerank"], [{"id": "rank", "model": "rank-model"}])
        with self.assertRaises(Invalid):
            self.memory.models.validate_setting("memory_provider", "rank")
        primary.text_chat = AsyncMock(side_effect=TimeoutError)
        fallback.text_chat = AsyncMock(
            return_value=SimpleNamespace(
                completion_text='[{"relation":"喜欢","value":"绿茶"},{"relation":"爱喝","value":"虚构饮料"}]'
            )
        )
        reranker.rerank = AsyncMock(
            return_value=[
                SimpleNamespace(index=1, relevance_score=0.9),
                SimpleNamespace(index=0, relevance_score=0.1),
            ]
        )
        await self.send("平时喝的是绿茶")
        await self.send("茶叶可以冲泡")
        primary.text_chat.assert_awaited()
        fallback.text_chat.assert_awaited()
        graph = await self.preview(action="memory_graph")
        self.assertEqual([edge["target"] for edge in graph["items"]], ["绿茶"])
        result = await self.preview(query="茶")
        self.assertEqual(result["rerank_status"], "available")
        self.assertEqual(result["items"][0]["rerank"], 0.9)
        self.assertEqual(len(result["items"]), 1)
        reranker.rerank.side_effect = RuntimeError
        result = await self.preview(query="茶")
        self.assertEqual(result["rerank_status"], "unavailable")
        self.assertEqual(len(result["items"]), 1)

    async def test_soul_state_and_model_fallback(self):
        self.ids.settings = Settings(
            soul_enabled=True, soul_group_mode="smart", soul_provider="model"
        )
        soul = SoulService(self.ids, self.context, Mock())
        provider = Mock()
        provider.meta.return_value = SimpleNamespace(id="model")
        provider.text_chat = AsyncMock(
            return_value=SimpleNamespace(
                completion_text='{"reply":false,"mood":"好奇","intent":"闲聊"}'
            )
        )
        self.context.get_all_providers.return_value = [provider]
        sender = source(group="room")
        who = await self.ids.resolve(sender)

        async def turn(text):
            extra = {IDENTITY_KEY + ".sender": sender, "_trace_persona_id": "A"}
            event = SimpleNamespace(
                message_str=text,
                get_extra=extra.get,
                set_extra=extra.__setitem__,
                get_group_id=lambda: "room",
                is_at_or_wake_command=False,
                stop_event=Mock(),
            )
            req = SimpleNamespace(system_prompt="base")
            await soul.process(event, req, who, "可见资料")
            await soul.process(event, req, who, "可见资料")
            return event.stop_event.called, req.system_prompt

        self.assertEqual(await turn("在吗"), (True, "base"))
        provider.text_chat.assert_awaited_once()
        self.assertIn("可见资料", provider.text_chat.call_args.kwargs["prompt"])
        provider.text_chat.side_effect = TimeoutError
        self.assertIn("关切", (await turn("我很难过"))[1])
        await self.db.close()
        await self.db.open()
        self.assertEqual((await soul.states({}))["items"][0]["mood"], "关切")
        await self.ids.action({"action": "delete", "person_id": "alice", "revision": 1})
        self.assertEqual((await soul.states({}))["total"], 0)

    async def test_soul_decision_uses_memory_and_time(self):
        old = {"mood": "愉快", "updated": 1, "decision": "回复"}
        self.assertEqual(
            local_decision("接着上次", old, True, 2000), (True, "平静", "共鸣")
        )
        self.assertFalse(local_decision("接着上次", old, False, 2000)[0])

    async def test_schedule_reuse_rollover_and_scope(self):
        self.ids.settings = Settings(schedule_enabled=True)
        plan = ScheduleService(self.ids, self.context, Mock())
        self.context.persona_manager.get_persona_v3_by_id.return_value = {
            "prompt": "温和"
        }
        zone = ZoneInfo("Asia/Shanghai")

        async def turn(day, hour, persona="A", sender=None):
            sender = sender or source()
            identity = await self.ids.resolve(sender)
            extra = {IDENTITY_KEY + ".sender": sender, "_trace_persona_id": persona}
            event = SimpleNamespace(
                get_extra=extra.get, set_extra=extra.__setitem__, message_str="你好"
            )
            req = SimpleNamespace(contexts=[], system_prompt="base")
            with patch(
                "astrbot_plugin_humanizing_art.modules.schedule.service.datetime"
            ) as clock:
                clock.now.return_value = datetime(2026, 10, day, hour, tzinfo=zone)
                await plan.process(event, req, identity, None)
            return req.system_prompt

        self.assertIn("国庆", await turn(1, 9))
        await self.db.close()
        await self.db.open()
        self.assertIn("家居服", await turn(1, 23))
        self.assertEqual((await plan.listing({}))["total"], 1)
        await turn(2, 9)
        await turn(1, 9, "B")
        await turn(1, 9, sender=source(group="room"))
        self.assertEqual((await plan.listing({}))["total"], 4)
        result = await plan.listing(
            {
                "action": "schedule_calendar",
                "month": "2026-10",
                "day": "2026-10-01",
            }
        )
        self.assertEqual(result["days"], {"2026-10-01": 3, "2026-10-02": 1})
        self.assertEqual(result["total"], 3)
        result = await plan.listing(
            {
                "action": "schedule_calendar",
                "month": "2026-10",
                "query": "B",
            }
        )
        self.assertEqual(result["days"], {"2026-10-01": 1})
        self.assertEqual(result["items"][0]["persona"], "B")
        with self.assertRaises(Invalid):
            await plan.listing(
                {"action": "schedule_calendar", "month": "2026-10", "day": "2026-11-01"}
            )
        await self.ids.action({"action": "delete", "person_id": "alice", "revision": 1})
        self.assertEqual((await plan.listing({}))["total"], 0)

    async def test_schedule_model_validation_and_fallback(self):
        schedule = ScheduleService(self.ids, self.context, Mock())
        provider = Mock()
        provider.meta.return_value = SimpleNamespace(id="planner")
        self.context.get_all_providers.return_value = [provider]
        provider.text_chat = AsyncMock(
            return_value=SimpleNamespace(
                completion_text='{"outfit":"蓝衣","slots":[{"start":"00:00","activity":"休息"},{"start":"19:00","activity":"读书","outfit":"外套"}]}'
            )
        )
        settings = Settings(schedule_provider="planner")
        now = datetime(2026, 10, 1, 19, tzinfo=ZoneInfo("Asia/Shanghai"))
        result = await schedule.generate(
            settings, now, "A", "温和", {"当前发言": "喜欢阅读"}, []
        )
        self.assertEqual(result["source"], "模型")
        self.assertEqual(result["slots"][0]["outfit"], "蓝衣")
        prompt = provider.text_chat.call_args.kwargs["prompt"]
        for expected in ("温和", "喜欢阅读", "国庆"):
            self.assertIn(expected, prompt)
        provider.text_chat.return_value.completion_text = (
            '{"outfit":"蓝衣","slots":[{"start":"09:00","activity":"散步"}]}'
        )
        self.assertEqual(
            (await schedule.generate(settings, now, "A", "", {}, []))["source"],
            "本地规则",
        )

    async def test_selfie_selects_persona_reference_and_current_slot(self):
        self.ids.settings = Settings(
            appearance_enabled=True,
            appearance_tool=True,
            appearance_endpoint="https://images.example/v1",
        )
        self.ids.config = {"appearance_api_key": "test-key"}
        self.ids.schedule = SimpleNamespace(
            resolve=AsyncMock(
                return_value={
                    "当前穿搭": "蓝外套",
                    "当前虚拟活动": "窗边看书",
                }
            )
        )
        appearance = AppearanceService(self.ids, self.context)
        for persona, color in (("", "red"), ("A", "blue"), ("B", "green")):
            stream = BytesIO()
            Image.new("RGB", (15, 15), color).save(stream, "PNG")
            await appearance.action(
                {
                    "action": "appearance_save",
                    "persona": persona,
                    "revision": 0,
                    "description": color,
                    "image": base64.b64encode(stream.getvalue()).decode(),
                }
            )
        identity = await self.ids.resolve(source())
        for persona, color in (("A", "blue"), ("B", "green"), ("C", "red")):
            extras = {"_trace_persona_id": persona}
            event = SimpleNamespace(
                get_extra=extras.get,
                set_extra=extras.__setitem__,
                unified_msg_origin="qq:FriendMessage:alice",
                is_private_chat=lambda: True,
            )
            with patch(
                "astrbot_plugin_humanizing_art.modules.appearance.service.image_edit",
                new_callable=AsyncMock,
                return_value=b"selfie",
            ) as send:
                result = await appearance.generate(
                    event, identity, "窗边自然光", tool=True
                )
                self.assertEqual(result, b"selfie")
                args = send.await_args.args
                self.assertEqual(args[3], color)
                self.assertEqual(args[4]["当前穿搭"], "蓝外套")
                self.assertEqual(args[4]["当前虚拟活动"], "窗边看书")
                self.assertEqual(args[5], "窗边自然光")
                self.assertTrue(args[2].startswith(b"\xff\xd8"))
                with self.assertRaises(Invalid):
                    await appearance.generate(event, identity, tool=True)
        self.context.persona_manager.personas_v3 = []
        refs = await appearance.action({"action": "appearance_list"})
        self.assertTrue(refs["key_set"])
        self.assertNotIn("test-key", str(refs))

    async def test_selfie_image_edit_contract(self):
        picture = BytesIO()
        Image.new("RGB", (12, 12), "blue").save(picture, "PNG")
        response = {
            "data": [{"b64_json": base64.b64encode(picture.getvalue()).decode()}]
        }

        async def receive(request):
            self.assertEqual(str(request.url), "https://images.example/v1/images/edits")
            self.assertEqual(request.headers["authorization"], "Bearer mock-key")
            payload = await request.aread()
            for marker in (
                b'name="image"; filename="reference.jpg"',
                b"gpt-image-1",
                "蓝色外套".encode(),
                "正在散步".encode(),
            ):
                self.assertIn(marker, payload)
            return httpx.Response(200, json=response)

        client = httpx.AsyncClient(transport=httpx.MockTransport(receive))
        settings = Settings(appearance_endpoint="https://images.example/v1/")
        with patch(
            "astrbot_plugin_humanizing_art.modules.appearance.service.httpx.AsyncClient",
            return_value=client,
        ):
            result = await image_edit(
                settings,
                "mock-key",
                b"reference-data",
                "",
                {"当前穿搭": "蓝色外套", "当前虚拟活动": "正在散步"},
                "",
            )
        with Image.open(BytesIO(result)) as photo:
            self.assertEqual(photo.size, (12, 12))
            self.assertEqual(photo.format, "JPEG")

    async def test_reusable_appearance_roles_and_outfit_priority(self):
        self.context.persona_manager.personas_v3 = [{"name": "甲"}, {"name": "乙"}]
        app = AppearanceService(self.ids, self.context)
        sample = BytesIO()
        Image.new("RGB", (16, 16), "red").save(sample, "PNG")
        encoded = base64.b64encode(sample.getvalue()).decode()
        ids = {}
        for kind in ("body", "face", "pose", "outfit"):
            photos = {"front": encoded}
            if kind == "body":
                photos.update(side=encoded, back=encoded)
            result = await app.planner_action(
                {
                    "action": "appearance_asset_save",
                    "name": kind,
                    "kind": kind,
                    "photos": photos,
                }
            )
            ids[kind] = result["id"]
        profile = await app.planner_action(
            {"action": "appearance_profile_save", "name": "外貌", **ids}
        )
        for persona in ("甲", "乙", ""):
            await app.planner_action(
                {
                    "action": "appearance_bind",
                    "persona": persona,
                    "profile": profile["id"],
                }
            )
        for persona in ("甲", "乙", "丙"):
            images, description = await self.db.run(
                lambda db, persona=persona: planner.selection(db, persona, False)
            )
            self.assertEqual(
                [label for label, _ in images],
                [
                    "角色身材 正面",
                    "角色身材 侧面",
                    "角色身材 背面",
                    "面部 正面",
                    "动作 正面",
                    "服装 正面",
                ],
            )
            self.assertIn("服装参考", description)
            images, _ = await self.db.run(
                lambda db, persona=persona: planner.selection(db, persona, True)
            )
            self.assertEqual(len(images), 5)
        with self.assertRaises(Conflict):
            await app.planner_action(
                {"action": "appearance_asset_delete", "id": ids["body"], "revision": 1}
            )

    async def test_validation(self):
        for value in (False, 0, 21, "2"):
            with self.assertRaises(ValueError):
                Settings(memory_limit=value)
        with self.assertRaises(Invalid):
            await self.preview(start=5, end=3)
