"""AstrBot entry point for 活人术."""

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image, Video
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.agent.message import TextPart
from astrbot.core.star.filter.command import GreedyStr

from .core.config_manager import Settings
from .core.event_handler import add_warning, identify
from .models.identity import Invalid, Sender
from .modules.appearance.service import AppearanceService
from .modules.creation.service import KINDS, CreationService
from .modules.identity.service import IdentityService
from .modules.memory.service import MemoryService
from .modules.schedule.service import ScheduleService
from .modules.soul.service import SoulService
from .storage.database import Database
from .web_api.identity import IdentityAPI

PLUGIN = "astrbot_plugin_humanizing_art"
ROUTE = f"/{PLUGIN}/identity"


class HumanizingArt(Star):
    def __init__(self, context: Context, config=None):
        super().__init__(context, config)
        self.db = Database(StarTools.get_data_dir(PLUGIN) / "identity.sqlite3")
        self.identity = IdentityService(self.db, Settings.from_config(config), config)
        self.identity.memory = MemoryService(self.identity, context, self.logger)
        self.identity.soul = SoulService(self.identity, context, self.logger)
        self.identity.schedule = ScheduleService(self.identity, context, self.logger)
        self.identity.appearance = AppearanceService(self.identity, context)
        self.identity.creation = CreationService(
            self.identity, self.db.path.parent / "creation_tmp", self.logger
        )
        self.api = IdentityAPI(self.identity, self.logger)

    async def initialize(self):
        await self.db.open()
        try:
            self.context.register_web_api(
                ROUTE, self.api.handle, ["POST"], "活人术 · 身份管理"
            )
        except Exception:
            await self.db.close()
            raise

    async def terminate(self):
        # The 4.30 host keeps this list across reloads. Leave newer instances intact.
        routes = self.context.registered_web_apis
        routes[:] = [
            r for r in routes if not (r[0] == ROUTE and r[1] == self.api.handle)
        ]
        await self.identity.creation.close()
        await self.db.close()

    @filter.event_message_type(
        filter.EventMessageType.GROUP_MESSAGE | filter.EventMessageType.PRIVATE_MESSAGE,
        priority=50,
    )
    async def observe(self, event: AstrMessageEvent):
        """识别本条消息的发送者，保留原始事件。"""
        await identify(self.identity, event, self.logger)

    @filter.on_llm_request()
    async def guard(self, event: AstrMessageEvent, req: ProviderRequest):
        """注入身份提醒和当前范围内的历史资料。"""
        identity = await identify(self.identity, event, self.logger)
        add_warning(req, identity)
        block = None
        try:
            block = await self.identity.memory.process(event, identity)
            if block:
                req.extra_user_content_parts.append(TextPart(text=block).mark_as_temp())
        except Exception as exc:  # noqa: BLE001 - isolate host/provider errors without logging message content
            self.logger.warning(f"活人术跳过本轮记忆处理 ({type(exc).__name__})")

        try:
            await self.identity.soul.process(event, req, identity, block)
        except Exception as exc:  # noqa: BLE001 - keep host response available
            self.logger.warning(f"活人术跳过本轮魂模块 ({type(exc).__name__})")

        if not event.is_stopped() and self.identity.settings.schedule_enabled:
            try:
                await self.identity.schedule.process(event, req, identity, block)
            except Exception as exc:  # noqa: BLE001 - schedule is optional context
                self.logger.warning(f"活人术跳过本轮日程 ({type(exc).__name__})")

    @filter.command("活人自拍")
    async def selfie_command(self, event: AstrMessageEvent):
        """生成当前人格的日程自拍。"""
        who = await identify(self.identity, event, self.logger)
        try:
            picture = await self.identity.appearance.generate(event, who)
        except Invalid as exc:
            yield event.plain_result(str(exc))
        except Exception as exc:  # noqa: BLE001 - do not expose provider bodies or secrets
            self.logger.warning(f"活人术自拍失败 ({type(exc).__name__})")
            yield event.plain_result("自拍生成失败，请检查图片编辑接口后重试。")
        else:
            yield event.chain_result([Image.fromBytes(picture)])

    @filter.llm_tool(name="humanizing_art_selfie")
    async def selfie_tool(self, event: AstrMessageEvent, scene: str = ""):
        """拍一张当前 Bot 人格的自拍，按今天的日程使用服装和场景。仅在对话适合时调用一次。

        Args:
            scene(string): 可选的自拍构图或氛围，留空使用当前日程。
        """
        if event.is_stopped():
            return "当前会话已停止，未发送自拍。"
        who = await identify(self.identity, event, self.logger)
        try:
            picture = await self.identity.appearance.generate(
                event, who, scene, tool=True
            )
            if event.is_stopped():
                return "当前会话已停止，未发送自拍。"
            await event.send(event.chain_result([Image.fromBytes(picture)]))
        except Invalid as exc:
            return str(exc)
        except Exception as exc:  # noqa: BLE001 - do not expose provider details
            self.logger.warning(f"活人术自拍工具失败 ({type(exc).__name__})")
            return "自拍生成或发送失败。"
        return "自拍已经发送到当前会话，无需再次发送图片。"

    def creation_delivery(self, event):
        async def send(kind, media):
            item = (
                Video.fromFileSystem(str(media))
                if kind == "video"
                else Image.fromBytes(media)
            )
            await event.send(event.chain_result([item]))

        return send

    def start_creation(self, event, kind, prompt, *, tool=False):
        return self.identity.creation.submit(
            event, kind, prompt, self.creation_delivery(event), tool=tool
        )

    def creation_status(self, event, kind, prompt):
        try:
            job = self.start_creation(event, kind, prompt)
            return f"{KINDS[kind]}任务 {job.number} 已提交，完成后发回本会话。"
        except Invalid as exc:
            return str(exc)

    @filter.command("活人生图")
    async def draw_command(self, event: AstrMessageEvent, prompt: GreedyStr):
        """根据提示词生成图片。"""
        yield event.plain_result(self.creation_status(event, "image", prompt))

    @filter.command("活人视频")
    async def film_command(self, event: AstrMessageEvent, prompt: GreedyStr):
        """根据提示词生成视频。"""
        yield event.plain_result(self.creation_status(event, "video", prompt))

    @filter.command("活人表情")
    async def sticker_command(self, event: AstrMessageEvent, prompt: GreedyStr):
        """生成原创聊天表情包。"""
        yield event.plain_result(self.creation_status(event, "sticker", prompt))

    @filter.command("活人创作状态")
    async def creation_progress(self, event: AstrMessageEvent, number: str):
        """查看在当前会话提交的创作任务。"""
        try:
            job = self.identity.creation.find(event, number)
            percent = f" {job.progress}%" if job.progress is not None else ""
            suffix = f"。{job.error}" if job.error else ""
            result = f"{KINDS[job.kind]} {job.number} · {job.status}{percent}{suffix}"
        except Invalid as exc:
            result = str(exc)
        yield event.plain_result(result)

    @filter.command("活人重试")
    async def creation_retry(self, event: AstrMessageEvent, number: str):
        """用当前配置重试自己提交的失败任务。"""
        try:
            job = self.identity.creation.retry(
                event, number, self.creation_delivery(event)
            )
            result = f"重试任务 {job.number} 已提交，完成后发回本会话。"
        except Invalid as exc:
            result = str(exc)
        yield event.plain_result(result)

    @filter.llm_tool(name="humanizing_art_create")
    async def creation_tool(self, event: AstrMessageEvent, kind: str, prompt: str):
        """用原创提示词生成图片、无声视频，或在适合当前对话时绘制原创聊天表情包。结果会发回原会话。

        Args:
            kind(string): image 图片、video 视频、sticker 表情包。
            prompt(string): 描述原创主题、场景和画面风格。
        """
        if event.is_stopped():
            return "当前会话已停止。"
        try:
            job = self.start_creation(event, kind, prompt, tool=True)
        except Invalid as exc:
            return str(exc)
        return f"创作任务 {job.number} 已提交，完成后发送到本会话。无需再次调用。"

    @filter.command("活人识别")
    async def whoami(self, event: AstrMessageEvent):
        """私聊查询本人的平台实例、UID、UMO 和活人术身份 ID。"""
        if not event.is_private_chat() or event.get_group_id():
            message = "请私聊发送 /活人识别 查询自己的身份。"
            if event.is_admin():
                message += f"\n当前群会话 UMO：{event.unified_msg_origin}"
        else:
            identity = await identify(self.identity, event, self.logger)
            status = {
                "auto": "自动档案",
                "account": "平台账号",
                "origin": "私聊 UMO",
                "combined": "UMO + UID",
                "conflict": "绑定冲突，请管理员核对",
                "unknown": "未绑定",
                "unavailable": "识别暂不可用",
            }.get(identity.match, "无有效来源")
            uid = event.get_sender_id()
            if not uid:
                try:
                    uid = Sender.parse(
                        event.get_platform_id(), "", event.unified_msg_origin
                    ).private_umo_uid
                except Invalid:
                    pass
            message = (
                f"平台实例：{event.get_platform_id()}\n"
                f"发送者 UID：{uid or '—'}\n"
                f"会话 UMO：{event.unified_msg_origin}\n"
                f"身份 ID：{identity.person_id or '—'}\n识别方式：{status}"
            )
        event.stop_event()
        yield event.plain_result(message)
