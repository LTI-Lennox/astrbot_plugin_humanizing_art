from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    auto_register: bool = True
    nickname_check: bool = True
    nickname_contains: bool = False

    @classmethod
    def from_config(cls, config):
        config = config or {}
        values = {}
        for key, field in cls.__dataclass_fields__.items():
            value = config.get(key, field.default)
            if value is not True and value is not False:
                raise ValueError(f"{key} 必须为布尔值")
            values[key] = value
        return cls(**values)
