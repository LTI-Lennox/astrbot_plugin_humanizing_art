from dataclasses import MISSING, dataclass, field
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SOUL_RANGES = {
    "soul_cooldown": (0, 3600),
    "soul_followup": (0, 86400),
    "soul_mood_ttl": (0, 86400),
    "soul_reply_chars": (0, 4000),
    "soul_detail_chars": (0, 8000),
    "soul_memory_chars": (0, 6000),
    "soul_timeout": (1, 60),
}
SOUL_TEXT_FIELDS = (
    "soul_wake_words",
    "soul_quiet_words",
    "soul_origins",
    "soul_ignore_senders",
    "soul_detail_words",
    "soul_guidance",
    "soul_style",
)


@dataclass(frozen=True, slots=True)
class Settings:
    auto_register: bool = True
    nickname_check: bool = True
    nickname_contains: bool = False

    creation_enabled: bool = False
    creation_group: bool = False
    creation_tools: bool = False
    creation_image_endpoint: str = ""
    creation_image_model: str = "gpt-image-1"
    creation_sticker_model: str = ""
    creation_image_size: str = "1024x1024"
    creation_image_quality: str = "auto"
    creation_video_model: str = "agnes-video-2.5"
    creation_video_size: str = "720P"
    creation_video_ratio: str = "16:9"
    creation_video_seconds: int = 5
    creation_timeout: int = 300

    appearance_enabled: bool = False
    appearance_group: bool = False
    appearance_tool: bool = False
    appearance_endpoint: str = ""
    appearance_model: str = "gpt-image-1"

    schedule_enabled: bool = False
    schedule_timezone: str = "Asia/Shanghai"
    schedule_region: str = "CN"
    schedule_provider: str = ""
    schedule_history: int = 3
    schedule_context: bool = True

    soul_enabled: bool = False
    soul_group_mode: str = "host"
    soul_provider: str = ""
    soul_private: bool = True
    soul_direct_reply: bool = True
    soul_allow_casual: bool = True
    soul_wake_words: str = ""
    soul_quiet_words: str = ""
    soul_origins: str = ""
    soul_ignore_senders: str = ""
    soul_cooldown: int = 0
    soul_followup: int = 120
    soul_mood_ttl: int = 1800
    soul_reply_chars: int = 0
    soul_detail_chars: int = 0
    soul_detail_words: str = ""
    soul_memory_chars: int = 3000
    soul_timeout: int = 5
    soul_fallbacks: list[str] = field(default_factory=list)
    soul_guidance: str = ""
    soul_style: str = ""
    memory_enabled: bool = False
    memory_group: bool = False
    memory_limit: int = 5
    memory_provider: str = ""
    memory_rerank_provider: str = ""
    memory_llm_provider: str = ""
    memory_llm_fallbacks: list[str] = field(default_factory=list)

    def __post_init__(self):
        for key, config_field in self.__dataclass_fields__.items():
            default = (
                config_field.default
                if config_field.default is not MISSING
                else config_field.default_factory()
            )
            if type(getattr(self, key)) is not type(default):
                raise ValueError(f"{key} 类型无效")
        for endpoint in (self.appearance_endpoint, self.creation_image_endpoint):
            self.validate_media_endpoint(endpoint)
        self.validate_creation()
        if not 1 <= len(self.appearance_model) <= 128 or any(
            c.isspace() or ord(c) < 32 for c in self.appearance_model
        ):
            raise ValueError("请检查图片模型 ID")
        if not 0 <= self.schedule_history <= 7:
            raise ValueError("日程参考天数应在 0 至 7 之间")
        if self.schedule_region not in ("", "CN", "HK", "TW", "JP", "SG", "US", "GB"):
            raise ValueError("请选择支持的节日地区")
        try:
            ZoneInfo(self.schedule_timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("请填写有效的 IANA 时区") from exc
        if self.soul_group_mode not in ("host", "smart", "direct", "silent"):
            raise ValueError("未知群聊策略")
        for key, (minimum, maximum) in SOUL_RANGES.items():
            if not minimum <= getattr(self, key) <= maximum:
                raise ValueError(f"{key} 应在 {minimum} 至 {maximum} 之间")
        for key in SOUL_TEXT_FIELDS:
            value = getattr(self, key)
            if len(value) > 2000 or any(
                ord(char) < 32 and char not in "\r\n\t" for char in value
            ):
                raise ValueError(f"{key} 最多 2000 个普通文本字符")
        if not 1 <= self.memory_limit <= 20:
            raise ValueError("召回条数应为 1 到 20")
        for value in (
            self.schedule_provider,
            self.soul_provider,
            *self.soul_fallbacks,
            self.memory_provider,
            self.memory_rerank_provider,
            self.memory_llm_provider,
            *self.memory_llm_fallbacks,
        ):
            if not isinstance(value, str) or len(value) > 128 or value.strip() != value:
                raise ValueError("请检查模型提供商 ID")
        self.validate_fallbacks(self.memory_llm_provider, self.memory_llm_fallbacks)
        self.validate_fallbacks(self.soul_provider, self.soul_fallbacks)

    @staticmethod
    def validate_fallbacks(primary, fallbacks):
        if (
            len(fallbacks) > 3
            or "" in fallbacks
            or len(set(fallbacks)) != len(fallbacks)
        ):
            raise ValueError("备用 LLM 最多三个，且不能重复或留空")
        if primary in fallbacks:
            raise ValueError("主 LLM 不能同时作为备用模型")

    @staticmethod
    def validate_media_endpoint(endpoint):
        if endpoint:
            url = urlsplit(endpoint)
            if (
                len(endpoint) > 512
                or any(c.isspace() for c in endpoint)
                or url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or url.password is not None
                or url.query
                or url.fragment
            ):
                raise ValueError(
                    "媒体接口须为 HTTPS 基础地址，且不能包含凭据或查询参数"
                )

    def validate_creation(self):
        options = (
            (self.creation_image_size, ("auto", "1024x1024", "1536x1024", "1024x1536")),
            (self.creation_image_quality, ("auto", "low", "medium", "high")),
            (self.creation_video_size, ("720P", "1080P", "2K")),
            (self.creation_video_ratio, ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9")),
        )
        if any(value not in choices for value, choices in options):
            raise ValueError("请选择支持的创作尺寸、质量或画幅")
        if (
            not 4 <= self.creation_video_seconds <= 12
            or not 30 <= self.creation_timeout <= 900
        ):
            raise ValueError("视频时长需为 4–12 秒，任务超时需为 30–900 秒")
        for model in (
            self.creation_image_model,
            self.creation_video_model,
            self.creation_sticker_model,
        ):
            if len(model) > 128 or any(c.isspace() or ord(c) < 32 for c in model):
                raise ValueError("请检查创作模型 ID")
        if not self.creation_image_model or not self.creation_video_model:
            raise ValueError("请输入图片和视频模型 ID")
        if self.creation_video_model not in (
            "agnes-video-2.5",
            "agnes-video-2.5-flash",
        ):
            raise ValueError("请选择 Agnes 2.5 或 Agnes 2.5 Flash")
        if (
            self.creation_video_model == "agnes-video-2.5-flash"
            and self.creation_video_size != "720P"
        ):
            raise ValueError("Agnes Video 2.5 Flash 仅支持 720P")

    @classmethod
    def from_config(cls, config):
        config = config or {}
        return cls(
            **{key: config[key] for key in cls.__dataclass_fields__ if key in config}
        )
