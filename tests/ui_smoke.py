"""Use the installed host bridge + backend. The parent frame is a local test driver."""

import os
from pathlib import Path

from playwright.async_api import async_playwright, expect

PARENT = """
<style>body{margin:0}iframe{border:none;width:100%;height:100vh;display:block}</style>
<script>
window.addEventListener('message',async event=>{
 const m=event.data
 if(m.channel!=='astrbot-plugin-page')return
 const reply=body=>event.source.postMessage({channel:m.channel,...body},'*')
 if(m.kind==='ready')reply({kind:'context',context:{isDark:false,target:'plugin_page'}})
 if(m.kind==='request'){
   if(m.action!=='api:post'||m.endpoint!=='identity')throw Error('wrong route')
   const data=await window.callBackend(m.body)
   reply({kind:'response',requestId:m.requestId,ok:data.status!=='error',error:data.message,data})
 }
})
</script>
<iframe src="/view" sandbox="allow-scripts allow-forms allow-downloads"></iframe>
"""


async def check_page(post, plugin_dir, bridge, seed, seed_calendar):
    async with async_playwright() as pw:
        options = {"headless": True}
        if os.environ.get("HA_BROWSER"):
            options["executable_path"] = os.environ["HA_BROWSER"]
        browser = await pw.chromium.launch(**options)
        page = await browser.new_page(viewport={"width": 1230, "height": 810})
        page.set_default_timeout(4800)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda m: print("JS", m.text[:200]) if m.type == "error" else None,
        )
        await page.expose_function("callBackend", post)
        base = "http://localhost:19876"
        html = (plugin_dir / "pages/dashboard/index.html").read_text(encoding="utf8")
        files = {
            "/": ("text/html", PARENT),
            "/view": ("text/html", html),
            "/api/plugin/page/bridge-sdk.js": (
                "application/javascript",
                Path(bridge).read_text(encoding="utf8"),
            ),
        }

        async def route(r):
            path = r.request.url.removeprefix(base)
            if path not in files:
                await r.abort()
                return
            mime, body = files[path]
            await r.fulfill(content_type=mime + "; charset=utf-8", body=body)

        await page.route("**/*", route)
        shot = os.environ.get("HA_SHOTS")

        async def capture(name):
            if shot:
                await page.screenshot(path=str(Path(shot) / (name + ".png")))

        try:
            await page.goto(base + "/")
            frame = page.frame_locator("iframe")
            dialog = frame.locator(".dialog")

            async def click(label, scope=frame):
                await scope.get_by_role("button", name=label, exact=True).click()

            async def create(name, key, platform, uid):
                await click("新建档案")
                await dialog.get_by_placeholder("用于识别的称呼").fill(name)
                await dialog.get_by_placeholder("例如 person_001").fill(key)
                await dialog.get_by_placeholder("平台实例 ID").fill(platform)
                await dialog.get_by_placeholder("发送者 UID").fill(uid)
                await click("保存档案", dialog)
                await expect(dialog).to_have_count(0)

            await expect(frame.get_by_text("还没有身份档案")).to_be_visible()
            await capture("empty")

            async def toggle(label, checked):
                switch = frame.get_by_role("switch", name=label)
                await switch.click()
                await expect(switch).to_have_attribute("aria-checked", checked)

            await click("创作")
            await toggle("启用创作", "true")
            await page.reload()
            await expect(
                frame.get_by_role("heading", name="创作", exact=True)
            ).to_be_visible()
            await expect(
                frame.get_by_role("switch", name="启用创作")
            ).to_have_attribute("aria-checked", "true")
            await expect(frame.get_by_text("暂无创作任务。")).to_be_visible()
            await toggle("启用创作", "false")
            await click("外貌")
            await click("角色卡")
            from io import BytesIO

            from PIL import Image

            figure = BytesIO()
            Image.new("RGB", (15, 15), "red").save(figure, "PNG")
            await frame.get_by_label("素材名称").fill("红色角色卡")
            for view in ("正面／主图", "侧面", "背面"):
                await frame.get_by_label(view, exact=True).set_input_files(
                    {
                        "name": "body.png",
                        "mimeType": "image/png",
                        "buffer": figure.getvalue(),
                    }
                )
            await expect(frame.locator(".views img")).to_have_count(3)
            await click("保存素材")
            await expect(frame.get_by_text("素材已保存", exact=True)).to_be_visible()
            await click("外貌配置")
            await click("新建配置")
            await frame.get_by_label("配置名称").fill("测试外貌")
            await frame.locator(".asset-pickers .n-base-selection").first.click()
            await (
                frame.get_by_text("红色角色卡", exact=True)
                .filter(visible=True)
                .last.click()
            )
            await click("保存外貌配置")
            await expect(
                frame.get_by_text("外貌配置已保存", exact=True)
            ).to_be_visible()
            await click("人格对应")
            await frame.locator(".planner .n-base-selection").last.click()
            await (
                frame.get_by_text("测试外貌", exact=True)
                .filter(visible=True)
                .last.click()
            )
            await click("保存对应关系")
            await expect(
                frame.get_by_text("Bot 默认 · 测试外貌", exact=True)
            ).to_be_visible()
            await frame.get_by_text("自拍接口与旧版参考图", exact=True).click()
            await toggle("启用自拍", "true")
            from io import BytesIO

            from PIL import Image

            portrait = BytesIO()
            Image.new("RGB", (12, 12), "blue").save(portrait, "PNG")
            await frame.get_by_label("上传参考图").set_input_files(
                {
                    "name": "portrait.png",
                    "mimeType": "image/png",
                    "buffer": portrait.getvalue(),
                }
            )
            await expect(frame.get_by_alt_text("参考形象预览")).to_be_visible()
            await click("保存参考形象")
            await expect(frame.get_by_text("参考形象已保存")).to_be_visible()
            await page.reload()
            await frame.get_by_text("自拍接口与旧版参考图", exact=True).click()
            await expect(frame.get_by_alt_text("参考形象预览")).to_be_visible()
            await toggle("启用自拍", "false")
            await seed_calendar()
            await click("日程")
            await toggle("启用日程", "true")
            await page.reload()
            await expect(
                frame.get_by_role("heading", name="日程", exact=True)
            ).to_be_visible()
            await click("最近有日程")
            await expect(
                frame.get_by_role("button", name="2026-05-04，1 条日程")
            ).to_be_visible()
            await expect(frame.locator(".plan")).to_contain_text("散步")
            await click("上个月")
            await expect(
                frame.get_by_role("button", name="2026-04-03，1 条日程")
            ).to_be_visible()
            await expect(frame.locator(".plan")).to_contain_text("逛书店")
            await click("2026-04-01，0 条日程")
            await expect(
                frame.get_by_text("此日期暂无符合条件的日程。")
            ).to_be_visible()
            for width in (320, 390, 1230):
                await page.set_viewport_size({"width": width, "height": 810})
                assert await frame.locator("body").evaluate(
                    "el=>el.scrollWidth<=innerWidth"
                ), width
            await toggle("启用日程", "false")
            result = await post(
                {"action": "delete", "person_id": "calendar-fixture", "revision": 1}
            )
            assert result["person_id"] == "calendar-fixture"
            await click("魂")
            await toggle("启用魂模块", "true")
            await frame.locator(".soul .n-base-selection").first.click()
            await frame.get_by_text("智能判断", exact=True).last.click()
            await expect(
                frame.locator(".soul .n-base-selection").first
            ).to_contain_text("智能判断")
            await page.reload()
            await expect(
                frame.get_by_role("heading", name="魂", exact=True)
            ).to_be_visible()
            await expect(
                frame.locator(".soul .n-base-selection").first
            ).to_contain_text("智能判断")
            for width in (320, 390, 1230):
                await page.set_viewport_size({"width": width, "height": 810})
                assert await frame.locator("body").evaluate(
                    "el=>el.scrollWidth<=innerWidth"
                ), width
            cooldown = frame.get_by_role("spinbutton", name="智能接话冷却（秒）")
            await cooldown.fill("30")
            await (
                cooldown.locator("xpath=../..")
                .get_by_role("button", name="保存")
                .click()
            )
            await expect(frame.get_by_text("设置已保存", exact=True)).to_be_visible()
            await page.reload()
            await expect(cooldown).to_have_value("30")
            await cooldown.fill("0")
            await (
                cooldown.locator("xpath=../..")
                .get_by_role("button", name="保存")
                .click()
            )
            await toggle("启用魂模块", "false")
            await click("长期记忆")
            await expect(
                frame.get_by_role("heading", name="身份档案", exact=True)
            ).to_have_count(0)
            await page.reload()
            await expect(frame.get_by_role("heading", name="长期记忆")).to_be_visible()
            await expect(
                frame.get_by_role("button", name="长期记忆", exact=True)
            ).to_have_attribute("aria-current", "page")
            await click("记忆设置")
            models = frame.locator(".model-settings")
            await expect(models.get_by_text("关闭向量检索", exact=True)).to_be_visible()
            for index, option in [
                (0, "Embedding 测试模型 · embed-test"),
                (1, "Rerank 测试模型 · rerank-test"),
                (2, "LLM 测试模型 · llm-test"),
            ]:
                select = models.locator(".n-base-selection").nth(index)
                await select.click()
                await (
                    frame.get_by_text(option, exact=True)
                    .filter(visible=True)
                    .last.click()
                )
                await expect(select).to_contain_text(option)
            fallback = models.locator(".n-base-selection").nth(3)
            await fallback.click()
            await (
                frame.get_by_text("备用测试模型 · backup-test", exact=True)
                .filter(visible=True)
                .last.click()
            )
            await expect(fallback).to_contain_text("备用测试模型 · backup-test")
            await page.reload()
            await click("记忆设置")
            await expect(models.locator(".n-base-selection").nth(1)).to_contain_text(
                "Rerank 测试模型 · rerank-test"
            )
            await expect(fallback).to_contain_text("备用测试模型 · backup-test")
            for index, off in enumerate(
                ("关闭向量检索", "保留融合排序", "仅使用本地规则")
            ):
                select = models.locator(".n-base-selection").nth(index)
                await select.click()
                await (
                    frame.get_by_text(off, exact=True).filter(visible=True).last.click()
                )
                await expect(select).to_contain_text(off)
            await toggle("长期记忆", "true")
            await toggle("群聊记忆", "true")
            await toggle("群聊记忆", "false")
            await toggle("长期记忆", "false")
            await frame.locator(".memory input[type=number]").fill("6")
            await click("保存条数")
            await expect(frame.get_by_role("button", name="保存条数")).to_be_disabled()
            await click("身份识别")
            await page.reload()
            await expect(
                frame.get_by_role("heading", name="身份档案", exact=True)
            ).to_be_visible()
            await expect(frame.get_by_role("heading", name="记忆设置")).to_have_count(0)
            await toggle("自动建档", "false")
            await toggle("自动建档", "true")
            await toggle("昵称检测", "false")
            await expect(frame.get_by_role("switch", name="包含匹配")).to_be_disabled()
            await toggle("昵称检测", "true")
            await toggle("包含匹配", "true")
            await toggle("包含匹配", "false")
            await create("林溪", "lin", "qq", "10001")
            await click("长期记忆")
            await click("记忆设置")
            await toggle("长期记忆", "true")
            await seed()
            await click("记忆列表")
            await expect(frame.locator(".memory article")).to_contain_text(
                "我喜欢柠檬茶"
            )
            keyword = frame.get_by_placeholder("搜索记忆正文")
            await keyword.fill("无匹配词")
            await click("应用筛选")
            await expect(frame.locator(".memory .results")).to_contain_text(
                "共 0 条记忆"
            )
            await keyword.fill("")
            await click("应用筛选")
            await expect(frame.locator(".memory article")).to_contain_text(
                "我喜欢柠檬茶"
            )
            await frame.locator(".memory .n-base-selection").first.click()
            await (
                frame.get_by_text("林溪 · lin", exact=True)
                .filter(visible=True)
                .last.click()
            )
            await expect(frame.locator(".memory article")).to_contain_text(
                "我喜欢柠檬茶"
            )
            await click("知识图谱")
            await frame.locator(".memory .n-base-selection").last.click()
            await (
                frame.get_by_text("测试人格 · 私聊（1）", exact=True)
                .filter(visible=True)
                .last.click()
            )
            await click("柠檬茶")
            await expect(frame.locator(".memory article")).to_contain_text("最近证据")
            await click("召回测试")
            await frame.get_by_role("textbox", name="测试查询").fill("柠檬茶")
            await click("运行召回测试")
            await expect(frame.locator(".memory article")).to_contain_text(
                "我喜欢柠檬茶"
            )
            await frame.get_by_text("查看评分", exact=True).click()
            await expect(frame.get_by_text("关键词 BM25", exact=True)).to_be_visible()
            await click("记忆列表")
            await expect(frame.locator(".memory article")).to_contain_text(
                "我喜欢柠檬茶"
            )
            await click("身份识别")
            await click("长期记忆")
            await expect(frame.locator(".memory article")).to_contain_text(
                "我喜欢柠檬茶"
            )
            for width in (390, 320, 1230):
                await page.set_viewport_size({"width": width, "height": 810})
                assert await frame.locator("body").evaluate(
                    "el=>el.scrollWidth<=innerWidth"
                ), width
            await click("删除记录")
            await click("确认永久删除")
            await expect(frame.locator(".memory .results")).to_contain_text(
                "共 0 条记忆"
            )
            await click("记忆设置")
            await toggle("长期记忆", "false")
            await click("身份识别")
            await create("小溪", "lin2", "web", "abc")
            await click("编辑 林溪")
            await dialog.get_by_placeholder("多个别名用逗号分隔").fill("小林，溪溪")
            await click("添加绑定", dialog)
            await dialog.locator(".n-base-selection").last.click()
            await frame.get_by_text("UMO + UID", exact=True).last.click()
            await dialog.get_by_placeholder("完整会话 UMO").fill("qq:GroupMessage:88")
            await dialog.get_by_placeholder("发送者 UID").last.fill("10001")
            await click("保存档案", dialog)
            await expect(dialog).to_have_count(0)
            await expect(frame.get_by_text("别名 · 小林、溪溪")).to_be_visible()
            await click("合并 小溪")
            await dialog.locator(".n-base-selection").click()
            await (
                frame.get_by_text("林溪 · lin", exact=True)
                .filter(visible=True)
                .last.click()
            )
            await dialog.get_by_role("checkbox").check()
            await click("确认合并", dialog)
            await expect(dialog).to_have_count(0)
            await expect(frame.locator("article")).to_have_count(1)
            await expect(frame.get_by_text("web · abc", exact=True)).to_be_visible()
            for name, key, platform, uid in [
                ("橙子", "orange", "telegram", "739105"),
                ("顾远", "yuan", "qq", "10379"),
            ]:
                await create(name, key, platform, uid)
            await frame.get_by_placeholder("qq:FriendMessage:10001").fill(
                "web:FriendMessage:abc"
            )
            await frame.get_by_placeholder("10001", exact=True).fill("abc")
            await frame.get_by_placeholder("测试昵称冒用").fill("小溪")
            await click("测试识别")
            await expect(frame.locator(".result")).to_contain_text("lin")
            await expect(frame.locator(".toast")).to_have_count(0)
            await capture("desktop")
            for w in [834, 390, 320]:
                await page.set_viewport_size({"width": w, "height": 840})
                assert await frame.locator("body").evaluate(
                    "el=>el.scrollWidth<=innerWidth"
                ), w
                if w == 390:
                    await capture("mobile")
            await click("编辑 林溪")
            await dialog.get_by_role("button", name="移除此绑定").last.click()
            await dialog.get_by_role("checkbox").check()
            await click("保存档案", dialog)
            await expect(dialog).to_have_count(0)
            await expect(frame.get_by_text("web · abc", exact=True)).to_have_count(0)
            search = frame.get_by_role("searchbox")
            await search.fill("小林")
            await expect(frame.locator("article")).to_have_count(1)
            await page.evaluate("""document.querySelector('iframe').contentWindow.postMessage({
              kind:'context',channel:'astrbot-plugin-page',context:{isDark:true,target:'plugin_page'}},'*')""")
            await expect(frame.locator(".shell.dark")).to_be_visible()
            await expect(frame.locator(".tabs .active")).to_have_css(
                "background-color", "rgb(27, 62, 59)"
            )
            await expect(frame.locator(".toast")).to_have_count(0)
            await capture("dark")
            await click("编辑 林溪")
            await click("添加绑定", dialog)
            await dialog.locator(".n-base-selection").last.click()
            await frame.get_by_text("私聊 UMO", exact=True).last.click()
            origin = dialog.get_by_placeholder("完整会话 UMO").last
            await origin.fill("qq:GroupMessage:123")
            await click("保存档案", dialog)
            await expect(dialog.get_by_role("alert")).to_contain_text("群聊 UMO")
            await origin.fill("other:FriendMessage:session")
            await click("保存档案", dialog)
            await expect(dialog).to_have_count(0)
            await frame.get_by_placeholder("qq:FriendMessage:10001").fill(
                "other:FriendMessage:session"
            )
            await frame.get_by_placeholder("10001", exact=True).fill("")
            await click("测试识别")
            await expect(frame.locator(".result")).to_contain_text("lin")
            assert not errors, errors
            print(
                "PASS: browser memory settings, search, delete, CRUD, combined binding, merge, search, preview, unbind, responsive and dark mode"
            )
        except Exception:
            print("Browser errors:", errors)
            await capture("failed")
            raise
        finally:
            await browser.close()
