"""Boundary types shared by message handlers, storage and the dashboard."""

import re
import unicodedata
from dataclasses import dataclass


class Invalid(ValueError):
    """A user-facing validation error. Do not embed raw message content."""


class Conflict(Invalid):
    """An owner or profile revision changed."""


def clean(value, label: str, limit: int, *, optional: bool = False) -> str:
    if not isinstance(value, str) or any(
        unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in value
    ):
        raise Invalid(f"{label}必须是普通文本")
    value = value.strip()
    if not value and not optional:
        raise Invalid(f"请填写{label}")
    if len(value) > limit:
        raise Invalid(f"{label}最多 {limit} 个字符")
    return value


def normalized(name: str) -> str:
    folded = unicodedata.normalize("NFKC", name).casefold()
    return "".join(
        c
        for c in folded
        if not c.isspace() and unicodedata.category(c) not in ("Cf", "Cc", "Cs")
    )


def uid_value(value) -> str:
    uid = clean(value, "发送者 UID", 256)
    if uid.casefold() in {"0", "unknown", "none", "null", "undefined"}:
        raise Invalid("缺少有效的发送者 UID")
    return uid


def platform_value(value) -> str:
    platform = clean(value, "平台实例 ID", 128)
    if ":" in platform:
        raise Invalid("平台实例 ID 不能包含冒号")
    return platform


def origin_parts(value: str) -> tuple[str, str]:
    parts = value.split(":", 2)
    if (
        len(parts) != 3
        or not parts[2].strip()
        or parts[1] not in ("FriendMessage", "GroupMessage")
    ):
        raise Invalid(
            "UMO 格式应为 平台实例:FriendMessage:会话 或 平台实例:GroupMessage:会话"
        )
    if platform_value(parts[0]) != parts[0]:
        raise Invalid("UMO 中的平台实例不能带首尾空格")
    return parts[0], parts[1]


@dataclass(frozen=True, slots=True)
class Binding:
    platform: str
    uid: str
    umo: str

    @classmethod
    def parse(cls, obj):
        if not isinstance(obj, dict) or obj.keys() - {"platform", "uid", "umo"}:
            raise Invalid("请检查绑定字段")
        uid = clean(obj.get("uid", ""), "发送者 UID", 256, optional=True)
        umo = clean(obj.get("umo", ""), "UMO", 1024, optional=True)
        platform = clean(obj.get("platform", ""), "平台实例 ID", 128, optional=True)
        if umo:
            source, scope = origin_parts(umo)
            if platform and source != platform:
                raise Invalid("UMO 与平台实例不匹配")
            if scope == "GroupMessage" and not uid:
                raise Invalid("群聊 UMO 必须同时填写发送者 UID")
            return cls(source, uid_value(uid) if uid else "", umo)
        return cls(platform_value(platform), uid_value(uid), "")


@dataclass(frozen=True, slots=True)
class Sender:
    platform: str
    uid: str
    umo: str
    nickname: str
    private: bool

    @classmethod
    def parse(cls, platform, uid, umo, nickname="", private=None):
        platform = platform_value(platform)
        umo = clean(umo, "UMO", 1024)
        instance, scope = origin_parts(umo)
        is_private = scope == "FriendMessage"
        if is_private and uid in (None, ""):
            uid = ""
        else:
            uid = uid_value(uid)
        if platform != instance or (private is not None and private != is_private):
            raise Invalid("平台、会话类型或 UMO 不一致")
        return cls(platform, uid, umo, str(nickname or "")[:256], is_private)

    @property
    def private_umo_uid(self) -> str:
        if not self.private:
            return ""
        session = self.umo.split(":", 2)[2]
        # Composite session IDs do not reliably identify an account.
        if not re.fullmatch(r"[\w.@+-]{1,256}", session):
            return ""
        try:
            return uid_value(session)
        except Invalid:
            return ""


@dataclass(frozen=True, slots=True)
class Identity:
    person_id: str | None
    match: str
    warning: str = ""


def validate_id(value) -> str:
    key = clean(value, "身份 ID", 64)
    if not re.fullmatch(r"[\w.-]+", key) or key in {".", ".."}:
        raise Invalid("身份 ID 仅支持文字、数字、下划线、点和短横线")
    return key


def validate_aliases(values, name: str) -> list[str]:
    if not isinstance(values, list) or len(values) > 50:
        raise Invalid("最多填写 50 个别名")
    aliases = []
    seen = {normalized(name)}
    for value in values:
        alias = clean(value, "别名", 64)
        if normalized(alias) not in seen:
            aliases.append(alias)
            seen.add(normalized(alias))
    return aliases
