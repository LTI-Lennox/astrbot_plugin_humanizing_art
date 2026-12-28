from dataclasses import MISSING, dataclass, field


@dataclass(frozen=True, slots=True)
class Settings:
    auto_register: bool = True
    nickname_check: bool = True
    nickname_contains: bool = False

    soul_enabled: bool = False
    soul_group_mode: str = "host"
    soul_provider: str = ""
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
        if self.soul_group_mode not in ("host", "smart", "direct", "silent"):
            raise ValueError("未知群聊策略")
        if not 1 <= self.memory_limit <= 20:
            raise ValueError("召回条数应为 1 到 20")
        for value in (
            self.soul_provider,
            self.memory_provider,
            self.memory_rerank_provider,
            self.memory_llm_provider,
            *self.memory_llm_fallbacks,
        ):
            if not isinstance(value, str) or len(value) > 128 or value.strip() != value:
                raise ValueError("请检查模型提供商 ID")
        fallbacks = self.memory_llm_fallbacks
        if (
            len(fallbacks) > 3
            or "" in fallbacks
            or len(set(fallbacks)) != len(fallbacks)
        ):
            raise ValueError("备用 LLM 最多三个，且不能重复或留空")
        if self.memory_llm_provider in fallbacks:
            raise ValueError("主 LLM 不能同时作为备用模型")

    @classmethod
    def from_config(cls, config):
        config = config or {}
        return cls(
            **{key: config[key] for key in cls.__dataclass_fields__ if key in config}
        )
