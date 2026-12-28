"""Build a reproducible AstrBot archive without copying local state or dependencies."""

import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "astrbot_plugin_humanizing_art"


def inputs():
    for name in (
        "metadata.yaml",
        "_conf_schema.json",
        "README.md",
        "LICENSE",
        "CHANGELOG.md",
        "THIRD_PARTY_NOTICES.md",
        "requirements.txt",
        "main.py",
        "__init__.py",
        "pages/dashboard/index.html",
        "pages/dashboard/THIRD_PARTY_LICENSES.md",
        "webui/index.html",
        "webui/package.json",
        "webui/vite.config.ts",
        "webui/tsconfig.json",
        "webui/pnpm-lock.yaml",
        "webui/pnpm-workspace.yaml",
    ):
        yield ROOT / name
    for directory in (
        "core",
        "models",
        "modules",
        "storage",
        "web_api",
        "tests",
        "roles",
        "providers",
        "tools",
        "scripts",
    ):
        yield from (ROOT / directory).rglob("*.py")
    for extension in ("*.vue", "*.css", "*.ts"):
        yield from (ROOT / "webui/src").rglob(extension)
    for directory in ("docs", "resources", "prompts"):
        yield from (ROOT / directory).rglob("*.md")
    for name in ("desktop.png", "mobile.png", "dark.png"):
        yield ROOT / "docs" / "screenshots" / name


def build():
    metadata = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
    version = re.search(r"^version: (\d+\.\d+\.\d+)$", metadata, re.MULTILINE)
    if not version or not re.search(r"^name: " + NAME + "$", metadata, re.MULTILINE):
        raise ValueError("Invalid package metadata")
    json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    target = ROOT.parent / f"{NAME}-{version[1]}.zip"
    entries = sorted(inputs())
    if any(
        p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(ROOT)
        for p in entries
    ):
        raise ValueError("Missing file or unsafe input")
    with zipfile.ZipFile(target, "w") as z:
        for path in entries:
            info = zipfile.ZipInfo(NAME + "/" + path.relative_to(ROOT).as_posix())
            info.external_attr = 0o100644 << 16
            z.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED)
    print(target)


if __name__ == "__main__":
    build()
