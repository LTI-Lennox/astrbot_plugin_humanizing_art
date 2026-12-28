# 活人术 v0.1.1 开发说明

## 消息路径

`main.py` 注册普通消息观察器、模型请求钩子、查询命令和身份管理接口。普通消息不主动回复。插件按消息缓存解析结果，避免一次处理内观察器、命令和模型钩子重复写入。

- `core/event_handler.py` 从 AstrBot 的事件读取真实来源，将结果保存在该事件的 `astrbot_plugin_humanizing_art.identity` 附加字段中。只有提醒文本进入系统提示词。
- `models/identity.py` 定义 Sender、Binding、Identity 和输入校验。身份匹配使用原始字符串。昵称规范化单独处理。
- `modules/identity/service.py` 统一处理运行时识别、只读预览和管理操作。后续模块可调用 `resolve(sender)` 或读取该事件的身份结果。合并前的历史 ID 通过 `canonical(person_id)` 解析。
- `modules/identity/registry.py` 管理档案、别名、旧 ID 和分页。自动档案不保护收到的昵称。编辑保存后才成为已确认的手动档案。
- `storage/database.py` 在线程中串行处理单连接 SQLite 事务。首次建档使用写事务复查归属，跨连接也能防止重复创建。编辑和合并校验修订号，失败整笔回滚。数据库版本高于当前实现时拒绝打开。
- `web_api/identity.py` 使用宿主扩展 API。页面以 `bridge.apiPost("identity", payload)` 调用 list、preview、save、merge、setting。设置通过宿主配置异步保存。列表每页 20 份，每份最多 100 条来源、50 个别名。
- `webui/` 维护 Vue 前端源码。`pages/dashboard/` 提供预构建页面和前端依赖声明。无需单独的 Web 服务。

只有 person_id 明确有效时才能作为后续的个人记忆索引。群聊、人格和可见范围仍需独立检查。不得使用此 ID 做平台路由、权限判断或直接跨会话共享私聊内容。

## 构建与测试

在项目目录里执行。运行时使用 AstrBot 宿主提供的 Python 环境。测试参考 Python 3.12 和 AstrBot 4.30.4。

```sh
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
```

在 webui 目录使用 Node.js 24 与 pnpm 11 构建。

```sh
pnpm install --frozen-lockfile
pnpm run build
```

回到项目目录，构建可直接上传的 ZIP。脚本只收集约定的源码与静态资源，输出到项目的父目录。

```sh
python scripts/package_plugin.py
python tests/astrbot_smoke.py ../astrbot_plugin_humanizing_art-0.1.1.zip
python tests/astrbot_smoke.py ../astrbot_plugin_humanizing_art-0.1.1.zip --browser
```

集成测试需要 `astrbot==4.30.4`。浏览器测试另需 Playwright 和 Chromium，可通过 `HA_BROWSER` 指定已安装的 Edge 或 Chromium 可执行文件。设置 `HA_SHOTS` 可将浏览器截图保存到指定的现有文件夹。

集成测试在临时 AstrBot 根目录中运行，使用真实插件管理器、扩展路由、数据库、事件和页面桥接脚本。测试父页面模拟 Dashboard 的消息转发，模拟用户和平台消息。不会连接实际聊天平台、外部模型或现有机器人。
