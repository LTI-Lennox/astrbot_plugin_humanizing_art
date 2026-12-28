# 活人术 v0.3.0 开发说明

## 消息路径

`main.py` 注册普通消息观察器、模型请求钩子、查询命令和身份管理接口。普通消息不主动回复。插件按消息缓存解析结果，避免一次处理内观察器、命令和模型钩子重复写入。

- `core/event_handler.py` 从 AstrBot 的事件读取真实来源，将结果保存在该事件的 `astrbot_plugin_humanizing_art.identity` 附加字段中。只有提醒文本进入系统提示词。
- `models/identity.py` 定义 Sender、Binding、Identity 和输入校验。身份匹配使用原始字符串。昵称规范化单独处理。
- `modules/identity/service.py` 统一处理运行时识别、只读预览和管理操作。后续模块可调用 `resolve(sender)` 或读取该事件的身份结果。合并前的历史 ID 通过 `canonical(person_id)` 解析。
- `modules/identity/registry.py` 管理档案、别名、旧 ID 和分页。自动档案不保护收到的昵称。编辑保存后才成为已确认的手动档案。
- `storage/database.py` 在线程中串行处理单连接 SQLite 事务。首次建档使用写事务复查归属，跨连接也能防止重复创建。编辑和合并校验修订号，失败整笔回滚。数据库版本高于当前实现时拒绝打开。
- `web_api/identity.py` 使用宿主扩展 API。页面以 `bridge.apiPost("identity", payload)` 调用 list、preview、save、merge、delete、setting、memory_scopes、memory_list、memory_graph、memory_search、memory_delete。设置通过宿主配置异步保存。列表每页 20 份，每份最多 100 条来源、50 个别名。
- `webui/` 维护 Vue 前端源码。`pages/dashboard/` 提供预构建页面和前端依赖声明。无需单独的 Web 服务。

只有 person_id 明确有效时才能作为后续的个人记忆索引。群聊、人格和可见范围仍需独立检查。不得使用此 ID 做平台路由、权限判断或直接跨会话共享私聊内容。

## 记忆路径

- `modules/memory/service.py` 在模型请求时读取当前人格和已识别的事件来源。调用嵌入服务后，在事务内重新确认账号归属。先检索再写入，事件标记避免重复记录。召回通过临时 TextPart 进入当轮请求，保留系统提示词的原有权限边界。
- `modules/memory/store.py` 定义统一文档表 documents 和索引。用 person_id、persona、room 三列限制可见范围，私聊的 room 为空，群聊取完整 UMO。按时间筛选后进行 FTS5 BM25 和可选的归一化向量余弦检索（阈值 0.45），使用 LivingMemory RRF 融合。向量在范围内逐条比较，适合中小规模记录。
- 图谱以来源文档关联「本人 → 关系 → 对象」。按当前范围最近 256 条关系提取最多 12 项画像，称呼、住址、心情取最近值，同一偏好以较新证据为准。被更新的旧证据保留在时间列表中。删除文档会清理全文索引、关联边和孤立节点。
- `webui/src/MemoryPanel.vue` 通过管理接口读取档案下的可用人格和会话，分页查看和删除记忆、查看图谱关系及证据、测试召回并显示各路线得分。管理员可访问全部档案，请限制管理权限。
- 当前嵌入的是 LivingMemory 的部分组件，不连接另一个插件数据库。没有自动导入、后台 LLM 反思或全量群聊采集。

## 魂模块

`modules/soul/service.py` 在请求钩子内分三步处理。前台读取群聊策略和宿主唤醒标记。秘书结合最近状态、当前消息与召回资料判断意图和情绪，可选 LLM 输出限定为布尔值与枚举。助理将枚举映射为固定语气提示，或调用 `stop_event()` 停止当前请求。最终回复仍由 AstrBot 当前人格生成。

`modules/memory/soul_state.py` 在身份数据库中维护最新状态。按身份、人格与完整 UMO 隔离，异步判断前后核对身份绑定和配置。状态最多保留每个组合一行，切换人格后可恢复。WebUI 通过 `soul_states` 分页查看。

## 日程模块

`modules/schedule/service.py` 解析当前人格，以配置的时区判断日期和当前活动。第一次请求缺少当天计划时，使用模型或本地规则生成并写入。历史按对应范围读取，计划保存为整日 JSON，验证时段从 00:00 开始并顺序递增。`current_slot` 返回当前活动及穿搭，可供外貌模块接入。

`modules/schedule/store.py` 按身份、人格、UMO、时区和当地日期建立唯一键。插件内并发请求共享生成结果。模型调用结束后重查身份和设置，避免数据库写入时使用已失效的归属。

## 外貌模块

参考图按人格保存，空人格键表示 Bot 默认。保存时验证图片并重新编码为 JPEG，去除原文件元数据。应用 API Key 通过独立的写入操作保存，读取接口只提供配置状态。

自拍命令和 LLM 工具走同一服务。服务选择当前 persona 的参考图，读取该会话的当前日程，以 multipart 请求发送至管理员配置的图片编辑接口。响应校验后通过当前 AstrBot 事件发送图片。命令和工具共用并发控制。

## 创作模块

创作服务使用有界队列，按原始 UMO、Bot ID 与发送者验证状态查询和重试。媒体调用在后台任务中完成，只有经过校验的文件通过原事件发送。插件停止时取消在途任务，视频临时文件会清理。API Key 通过写入接口保存，前端只读取配置状态。

图片采用 OpenAI Images Generate 请求。Agnes 视频使用任务 ID 轮询，仅从已知 HTTPS 媒体域下载完成结果，使用 FFmpeg 保留视频轨并发送无声 MP4。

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
python tests/astrbot_smoke.py ../astrbot_plugin_humanizing_art-0.3.0.zip
python tests/astrbot_smoke.py ../astrbot_plugin_humanizing_art-0.3.0.zip --browser
```

集成测试需要 `astrbot==4.30.4`。浏览器测试另需 Playwright 和 Chromium，可通过 `HA_BROWSER` 指定已安装的 Edge 或 Chromium 可执行文件。设置 `HA_SHOTS` 可将浏览器截图保存到指定的现有文件夹。

集成测试在临时 AstrBot 根目录中运行，使用真实插件管理器、扩展路由、数据库、事件和页面桥接脚本。测试父页面模拟 Dashboard 的消息转发，模拟用户和平台消息。不会连接实际聊天平台、外部模型或现有机器人。
