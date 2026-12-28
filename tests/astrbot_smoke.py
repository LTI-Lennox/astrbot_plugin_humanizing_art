"""Run as a standalone process against an isolated AstrBot 4.30.4 installation."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

NAME = "astrbot_plugin_humanizing_art"


async def run(host, archive=None, browser=False):
    os.environ["ASTRBOT_ROOT"] = str(host)
    sys.path.insert(0, str(host))
    plugin_dir = host / "data" / "plugins" / NAME
    (host / "data" / "config").mkdir(parents=True)
    if archive:
        with zipfile.ZipFile(archive) as bundle:
            assert bundle.testzip() is None
            assert all(item.startswith(NAME + "/") for item in bundle.namelist())
        # AstrBot removes its staged upload after a successful installation.
        plugin_dir.parent.mkdir(parents=True)
        shutil.copyfile(archive, host / "upload.zip")
    else:
        shutil.copytree(
            Path(__file__).resolve().parents[1],
            plugin_dir,
            ignore=shutil.ignore_patterns(
                "webui", "__pycache__", "tests", ".git", ".ruff_cache"
            ),
        )

    from astrbot.api.event import AstrMessageEvent
    from astrbot.api.provider import ProviderRequest
    from astrbot.api.star import Context
    from astrbot.core import astrbot_config, db_helper, sp
    from astrbot.core.pipeline.context_utils import call_event_hook
    from astrbot.core.platform.astrbot_message import AstrBotMessage, MessageMember
    from astrbot.core.platform.message_type import MessageType
    from astrbot.core.platform.platform_metadata import PlatformMetadata
    from astrbot.core.star.star_handler import EventType
    from astrbot.core.star.star_manager import PluginManager
    from astrbot.dashboard.api.plugins import _call_plugin_extension
    from astrbot.dashboard.services.plugin_page_service import PluginPageService
    from starlette.requests import Request

    await db_helper.initialize()
    await sp.initialize()
    ctx = Context(asyncio.Queue(), astrbot_config, db_helper, *([None] * 8))

    def model(provider_id, name):
        return SimpleNamespace(
            meta=lambda: SimpleNamespace(id=provider_id), get_model=lambda: name
        )

    ctx.get_all_embedding_providers = lambda: [
        model("embed-test", "Embedding 测试模型")
    ]
    ctx.get_all_rerank_providers = lambda: [model("rerank-test", "Rerank 测试模型")]
    ctx.get_all_providers = lambda: [
        model("llm-test", "LLM 测试模型"),
        model("backup-test", "备用测试模型"),
    ]
    mgr = PluginManager(ctx, astrbot_config)

    async def post(body, user="tester"):
        raw = json.dumps(body).encode()

        async def receive():
            return {"type": "http.request", "body": raw, "more_body": False}

        app = SimpleNamespace(
            state=SimpleNamespace(core_lifecycle=SimpleNamespace(star_context=ctx))
        )
        req = Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/plugins/extensions/" + NAME + "/identity",
                "headers": [(b"content-type", b"application/json")],
                "app": app,
                "query_string": b"",
            },
            receive,
        )
        response = await _call_plugin_extension(NAME + "/identity", req, user)
        return json.loads(response.body)

    def event(platform, uid, nickname, group=""):
        msg = AstrBotMessage()
        msg.sender = MessageMember(uid, nickname)
        msg.message = []
        msg.self_id = "bot"
        msg.type = MessageType.GROUP_MESSAGE if group else MessageType.FRIEND_MESSAGE
        msg.group_id = group
        msg.message_str = "test"
        msg.session_id = group or uid
        msg.message_id = "test"
        return AstrMessageEvent(
            "test", msg, PlatformMetadata("test", "test", platform), msg.session_id
        )

    try:
        if archive:
            info = await mgr.install_plugin_from_file(str(host / "upload.zip"))
            assert info and info["name"] == NAME
            print("PASS: AstrBot ZIP installation")
        else:
            ok, err = await mgr.reload(NAME, load_if_missing=True)
            assert ok, err
        meta = ctx.get_registered_star(NAME)
        assert meta.initialized and len(meta.star_handler_full_names) >= 4
        assert len(ctx.registered_web_apis) == 1
        assert [
            x.name for x in await PluginPageService(mgr).discover_plugin_pages(meta)
        ] == ["dashboard"]
        plugin = meta.star_cls
        assert (await post({"action": "list"}, user=""))["status"] == "error"
        assert (await post({"action": "list"}))["total"] == 0
        preference = {"action": "dashboard_page"}
        assert (await post(preference))["page"] == "identity"
        saved = await post({**preference, "page": "memory"}, user="other-admin")
        assert saved["page"] == "memory"
        assert (await post(preference))["page"] == "identity"
        assert (await post(preference, user="other-admin"))["page"] == "memory"
        assert (await post({**preference, "page": "invalid"}))["status"] == "error"
        if browser:
            from ui_smoke import check_page

            async def seed():
                e = event("qq", "10001", "林溪")
                e.message_str = "我喜欢柠檬茶"
                e.set_extra("_trace_persona_id", "测试人格")
                await plugin.guard(e, ProviderRequest())

            async def seed_calendar():
                from data.plugins.astrbot_plugin_humanizing_art.modules.schedule.store import (
                    write,
                )

                assert (
                    await post(
                        {
                            "action": "save",
                            "person_id": "calendar-fixture",
                            "name": "日程样例",
                            "bindings": [{"platform": "calendar", "uid": "fixture"}],
                        }
                    )
                )["person_id"] == "calendar-fixture"

                def save_plans(db):
                    for day, activity in (
                        ("2026-04-03", "逛书店"),
                        ("2026-05-04", "散步"),
                    ):
                        write(
                            db,
                            (
                                "calendar-fixture",
                                "测试人格",
                                "calendar:FriendMessage:fixture",
                                "Asia/Shanghai",
                            ),
                            day,
                            {
                                "day": day,
                                "source": "本地规则",
                                "holiday": "",
                                "outfit": "蓝色外套",
                                "slots": [
                                    {
                                        "start": "00:00",
                                        "activity": activity,
                                        "outfit": "蓝色外套",
                                    }
                                ],
                            },
                        )

                await plugin.db.run(save_plans, write=True)

            await check_page(
                post,
                plugin_dir,
                PluginPageService(mgr).bridge_file,
                seed,
                seed_calendar,
            )
        result = await post(
            {
                "action": "save",
                "person_id": "test-person",
                "name": "云朵",
                "aliases": ["云云"],
                "bindings": [
                    {"platform": "qqA", "uid": "123"},
                    {"platform": "webchat", "uid": "hello"},
                ],
            }
        )
        assert result["person_id"] == "test-person", result
        assert (
            await post(
                {
                    "action": "save",
                    "person_id": "duplicate",
                    "name": "云",
                    "bindings": [{"platform": "qqA", "uid": "123"}],
                }
            )
        )["status"] == "error"

        for platform, uid in [("qqA", "123"), ("webchat", "hello")]:
            e = event(platform, uid, "云云")
            origin = e.unified_msg_origin
            await plugin.observe(e)
            assert e.get_extra(NAME + ".identity").person_id == "test-person"
            assert (
                not e.is_stopped()
                and e.get_sender_id() == uid
                and e.unified_msg_origin == origin
            )
            assert not e.is_admin()
            req = ProviderRequest(system_prompt="existing")
            await plugin.guard(e, req)
            assert req.system_prompt == "existing"
            replies = [r async for r in plugin.whoami(e)]
            assert "test-person" in replies[0].chain[0].text

        current = (await post({"action": "list"}))["settings"]
        enabled = await post(
            {
                "action": "setting",
                "key": "memory_enabled",
                "value": True,
                "expected": current,
            }
        )
        assert enabled["memory_enabled"]
        for platform, uid, text in [
            ("qqA", "123", "我喜欢红茶"),
            ("webchat", "hello", "红茶"),
        ]:
            e = event(platform, uid, "云朵")
            e.message_str = text
            e.set_extra("_trace_persona_id", "tester")
            req = ProviderRequest(system_prompt="base")
            await plugin.guard(e, req)
        assert "我喜欢红茶" in req.extra_user_content_parts[-1].text
        assert req.system_prompt == "base"
        preview = await post(
            {
                "action": "memory_search",
                "person_id": "test-person",
                "persona": "tester",
                "room": "",
                "query": "红茶",
            }
        )
        assert len(preview["items"]) == 2, preview
        print("PASS: cross-platform scoped memory and dashboard search")
        spoof = event("qqA", "456", "云朵", "group")
        req = ProviderRequest(system_prompt="base")
        await plugin.guard(spoof, req)
        await plugin.guard(spoof, req)
        assert (
            req.system_prompt.count("活人术·身份提醒") == 1
            and "云朵" not in req.system_prompt
        )
        assert spoof.get_extra(NAME + ".identity").person_id != "test-person"
        replies = [r async for r in plugin.whoami(spoof)]
        assert "456" not in replies[0].chain[0].text
        current = (await post({"action": "list"}))["settings"]
        for key, value in [("soul_enabled", True), ("soul_group_mode", "smart")]:
            current = await post(
                {"action": "setting", "key": key, "value": value, "expected": current}
            )
            assert current[key] == value

        async def turn(text, persona="A", group="", direct=False):
            e = event("qqA", "123", "云朵", group)
            e.message_str = text
            e.set_extra("_trace_persona_id", persona)
            e.is_at_or_wake_command = direct
            req = ProviderRequest(system_prompt="base")
            stopped = await call_event_hook(e, EventType.OnLLMRequestEvent, req)
            assert bool(stopped) == e.is_stopped()
            if stopped:
                assert not e.get_result().chain
            return stopped, req.system_prompt

        assert "愉快" in (await turn("谢谢你"))[1]
        assert "愉快" in (await turn("然后呢"))[1]
        assert "平静" in (await turn("然后呢", "B"))[1]
        assert (await turn("路过", group="88"))[0]
        assert not (await turn("路过", group="88", direct=True))[0]
        assert (await post({"action": "soul_states"}))["total"] == 3
        for key, value in [
            ("soul_cooldown", 60),
            ("soul_wake_words", "小助手"),
            ("soul_quiet_words", "先听着"),
            ("soul_detail_chars", 120),
        ]:
            current = await post(
                {"action": "setting", "key": key, "value": value, "expected": current}
            )
            assert current[key] == value
        assert (await turn("请问", group="88"))[0]
        stopped, prompt = await turn("小助手请问", group="88")
        assert not stopped and "120 字" in prompt
        assert (await turn("先听着", group="88", direct=True))[0]
        for mode in ("direct", "silent"):
            current = await post(
                {
                    "action": "setting",
                    "key": "soul_group_mode",
                    "value": mode,
                    "expected": current,
                }
            )
            assert (await turn("请问", group="88"))[0]
            assert (await turn("请问", group="88", direct=True))[0] == (
                mode == "silent"
            )
            assert not (await turn("私聊继续"))[0]
        print("PASS: soul persona isolation, continuity and group hook cancellation")
        current = await post(
            {
                "action": "setting",
                "key": "schedule_enabled",
                "value": True,
                "expected": current,
            }
        )
        assert current["schedule_enabled"]
        ctx.persona_manager = SimpleNamespace(
            get_persona_v3_by_id=lambda key: {"prompt": "温和"}
        )
        assert "[活人术·日程]" in (await turn("今天好吗"))[1]
        assert "[活人术·日程]" in (await turn("今天如何"))[1]
        assert (await post({"action": "schedule_list"}))["total"] == 1
        print("PASS: schedule prompt and persisted daily plan")
        from unittest.mock import AsyncMock, patch

        from astrbot.api.message_components import Image as MessageImage

        test_event = event("qqA", "123", "云朵")
        with patch.object(
            plugin.identity.appearance,
            "generate",
            new_callable=AsyncMock,
            return_value=b"test-image",
        ):
            results = [result async for result in plugin.selfie_command(test_event)]
            assert isinstance(results[0].chain[0], MessageImage)
            test_event.send = AsyncMock()
            result = await plugin.selfie_tool(test_event, "窗边")
            assert "已经发送" in result
            assert isinstance(test_event.send.await_args.args[0].chain[0], MessageImage)
        print("PASS: selfie command and LLM tool deliver an image in the current event")
        for key, value in (
            ("creation_enabled", True),
            ("creation_tools", True),
            ("creation_image_endpoint", "https://images.example/v1"),
        ):
            current = await post(
                {"action": "setting", "key": key, "value": value, "expected": current}
            )
            assert current[key] == value
        assert (
            await post({"action": "creation_key", "media": "image", "key": "mock-key"})
        )["key_set"]
        with patch(
            f"data.plugins.{NAME}.modules.creation.service.draw",
            new_callable=AsyncMock,
            return_value=b"test-image",
        ) as fake:
            assert "已提交" in await plugin.creation_tool(
                test_event, "sticker", "原创小猫"
            )
            await asyncio.gather(*plugin.identity.creation.tasks)
            assert isinstance(test_event.send.await_args.args[0].chain[0], MessageImage)
            assert fake.await_args.kwargs["sticker"]
        assert (await post({"action": "creation_jobs"}))["jobs"][0]["status"] == "完成"
        print("PASS: background creation tool delivers to the originating event")
        edit = {
            "action": "setting",
            "key": "auto_register",
            "value": False,
            "expected": current,
        }
        assert (await post({**edit, "value": "false"}))["status"] == "error"
        assert (await post(edit))["auto_register"] is False
        assert (await post(edit))["status"] == "error"
        newcomer = event("qqA", "789", "new")
        await plugin.observe(newcomer)
        assert newcomer.get_extra(NAME + ".identity").person_id is None
        ok, err = await mgr.reload(NAME)
        assert ok, err
        assert (await post({"action": "list"}))["settings"]["auto_register"] is False
        assert (await post({"action": "soul_states"}))["total"] == 3
        assert len(ctx.registered_web_apis) == 1
        assert (
            await post(
                {
                    "action": "preview",
                    "uid": "hello",
                    "umo": "webchat:FriendMessage:hello",
                }
            )
        )["person_id"] == "test-person"
        await mgr._terminate_plugin(ctx.get_registered_star(NAME))
        assert not ctx.registered_web_apis
        print(
            "PASS: load, view, web API, identity, warning, command, reload and shutdown"
        )
    finally:
        active = ctx.get_registered_star(NAME)
        if active and active.initialized:
            await mgr._terminate_plugin(active)
        await sp.close()
        await db_helper.engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ha-host-") as directory:
        zip_path = next(
            (Path(a).resolve() for a in sys.argv[1:] if a.endswith(".zip")), None
        )
        asyncio.run(run(Path(directory), zip_path, "--browser" in sys.argv))
