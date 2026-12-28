"""Keep identity local to this event. Never rewrite platform IDs or permissions."""

import sqlite3

from ..models.identity import Identity, Invalid, Sender

IDENTITY_KEY = "astrbot_plugin_humanizing_art.identity"
WARNINGS = {
    "exact": "当前发言者的昵称与其他身份档案重名。请勿仅凭昵称认人或透露他人资料。",
    "contains": "当前昵称包含其他身份的名称。仅凭昵称无法确认本人，请谨慎区分。",
    "conflict": "当前发言者的身份绑定存在冲突。请勿套用任何个人档案。",
}


async def identify(service, event, logger):
    cached = event.get_extra(IDENTITY_KEY)
    if isinstance(cached, Identity):
        return cached
    try:
        if getattr(event, "event_kind", "message") != "message":
            return Identity(None, "ignored")
        uid = event.get_sender_id()
        group_id = event.get_group_id()
        if not uid and group_id:
            separator = {"aiocqhttp": "_", "lark": "%"}.get(event.get_platform_name())
            if separator:
                session = event.unified_msg_origin.split(":", 2)[-1]
                suffix = separator + group_id
                if session.endswith(suffix):
                    uid = session.removesuffix(suffix)
        if uid and uid == event.get_self_id():
            return Identity(None, "ignored")
        sender = Sender.parse(
            event.get_platform_id(),
            uid,
            event.unified_msg_origin,
            event.get_sender_name(),
            event.is_private_chat() and not group_id,
        )
        result = await service.resolve(sender)
        event.set_extra(IDENTITY_KEY + ".sender", sender)
    except Invalid:
        result = Identity(None, "invalid")
    except (sqlite3.Error, RuntimeError):
        logger.exception("活人术身份识别暂不可用，本条消息跳过归类")
        result = Identity(None, "unavailable")
    event.set_extra(IDENTITY_KEY, result)
    return result


def add_warning(req, identity):
    warning = WARNINGS.get(identity.warning)
    if warning:
        block = "[活人术·身份提醒] " + warning
        prompt = req.system_prompt or ""
        if block not in prompt:
            req.system_prompt = (prompt + "\n" + block).lstrip("\n")
