from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    auto_register: bool = True
    nickname_check: bool = True
    nickname_contains: bool = False

    memory_enabled: bool = False
    memory_group: bool = False
    memory_limit: int = 5
    memory_provider: str = ""

    def __post_init__(self):
        for key, field in self.__dataclass_fields__.items():
            if type(getattr(self, key)) is not type(field.default):
                raise ValueError(f"{key} 类型无效")
        if not 1 <= self.memory_limit <= 20:
            raise ValueError("召回条数应为 1 到 20")
        if (
            len(self.memory_provider) > 128
            or self.memory_provider.strip() != self.memory_provider
        ):
            raise ValueError("请检查嵌入提供商 ID")

    @classmethod
    def from_config(cls, config):
        config = config or {}
        return cls(
            **{k: config.get(k, f.default) for k, f in cls.__dataclass_fields__.items()}
        )
