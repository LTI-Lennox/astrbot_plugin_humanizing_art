"""AstrBot entry point for 活人术."""

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star, StarTools

from .core.config_manager import Settings
from .core.event_handler import add_warning, identify
from .models.identity import Invalid, Sender
from .modules.identity.service import IdentityService
from .storage.database import Database
from .web_api.identity import IdentityAPI

PLUGIN = "astrbot_plugin_humanizing_art"
ROUTE = f"/{PLUGIN}/identity"


class HumanizingArt(Star):
    def __init__(self, context: Context, config=None):
        super().__init__(context, config)
        self.db = Database(StarTools.get_data_dir(PLUGIN) / "identity.sqlite3")
        self.identity = IdentityService(self.db, Settings.from_config(config), config)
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
        """仅在昵称或绑定发生冲突时提醒模型。"""
        add_warning(req, await identify(self.identity, event, self.logger))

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
                    uid = Sender.parse(event.get_platform_id(), "", event.unified_msg_origin).private_umo_uid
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
