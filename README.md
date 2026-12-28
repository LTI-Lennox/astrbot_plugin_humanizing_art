# 活人术 · AstrBot 身份识别

`astrbot_plugin_humanizing_art` · v0.1.2 · 第一阶段

将同一人的多个平台账号、私聊或指定群内的发言关联到同一个 `person_id`。身份只在活人术内生效。这个版本提供身份识别和昵称提醒，长期记忆、魂、外貌、日程与创作留待后续阶段。

## 安装

1. 使用 AstrBot 4.30.4 或更新的 4.x 版本，在插件管理中通过仓库地址 `https://github.com/LTI-Lennox/astrbot_plugin_humanizing_art` 安装，或[下载 ZIP](https://github.com/LTI-Lennox/astrbot_plugin_humanizing_art/archive/refs/heads/main.zip) 后上传。手动安装时，将插件目录放入 `data/plugins/`，确保 `data/plugins/astrbot_plugin_humanizing_art/main.py` 存在。
2. 在目标会话的配置里启用插件。第一阶段无需额外的 Python 包、模型或外部服务。
3. 在 AstrBot 的扩展功能或插件视图中打开 **活人术**。管理页面已随包构建，需要从宿主打开。
4. 在「活人术 → 识别设置」中直接切换自动建档、昵称检测和包含匹配。更改会自动保存，对后续消息生效，无需重载。手机上请向下滚动到识别测试下方。

本插件独立运行，未读取「天使之名」的设置或数据。如果另一个插件代理了消息发送者 ID，活人术只能识别宿主传入的值。建议核对下文命令的返回结果。

![活人术身份档案与识别测试](docs/screenshots/desktop.png)

[手机布局](docs/screenshots/mobile.png) · [深色模式](docs/screenshots/dark.png)

## 第一次关联两个账号

假定 QQ 和 WebChat 是同一个人的两个入口。

1. 在两个入口分别私聊发送 `/活人识别`，记录各自的平台实例、发送者 UID、UMO 和身份 ID。使用自定义命令前缀时，替换斜杠。
2. 默认自动建档。搜索 QQ 的身份 ID，点击「编辑」，填写姓名和别名，保存为手动档案。
3. 找到 WebChat 的自动档案，点击「合并」，选刚才的手动档案作为目标。核对账号归属后确认。旧身份 ID 将永久指向目标 ID。
4. 用页面右侧的「识别测试」分别输入两个来源，检查身份 ID 是否一致。也可以再次私聊发送查询命令。

如需提前配置未出现过的账号，点击「新建档案」并「添加绑定」。一个档案可关联多个来源。身份 ID 留空会自动生成，首次保存后固定。已归属其他档案的账号应先核对，再合并或解绑。

## 如何选绑定方式

| 适用范围 | 表单类型 | 示例 |
| --- | --- | --- |
| 同一平台实例内，账号的私聊和群聊 | 平台 + UID | 实例 `qqA`，UID `123` |
| 确定只属于一个人的私聊会话 | 私聊 UMO | `web:FriendMessage:abc` |
| 仅指定群或指定会话内的某位发言者 | UMO + UID | `qqA:GroupMessage:88` 和 `123` |

- 使用平台**实例 ID**。不同平台的相同 UID 默认相互独立。UMO 按完整字符串匹配，保留大小写，避免根据群号推算。管理员在群内调用查询命令会向群内显示当前会话 UMO，开启隔离会话时其中可能包含发送者 ID。普通群成员仅收到私聊查询提示。
- 单独填写 UMO 只允许私聊。仅在确认该私聊入口专属于一人时使用。新档案按私聊 UMO 或群聊 UMO 与发送者 UID 自动绑定。私聊识别测试可仅填 UMO，简单会话格式会显示解析出的 UID。群聊测试请填写 UID。旧版账号绑定继续有效。
- 手动规则优先于自动档案。多条手动规则同时命中同一人时，按组合、私聊 UMO、账号的顺序显示匹配原因。不同手动档案冲突时停止本次归类。请核对会话和平台账号的绑定。
- 编辑时移除绑定并确认即可解绑。移除某条规则后其他匹配规则仍然有效。若全部匹配均已移除，开启自动建档时该账号下次发言可能产生新的独立档案。
- 每份档案支持确认删除。删除同时清理绑定、昵称保护和合并记录。开启自动建档时，该来源再次发言可能生成新档案。
- 合并保留目标姓名和 ID，来源手动档案的姓名与别名会转入目标别名。多次合并时旧 ID 直接指向最终目标。合并无法直接撤销，建议操作前备份。

## 配置与隐私

| 设置 | 默认 | 用途 |
| --- | --- | --- |
| `auto_register` | 开 | 为尚未识别的私聊 UMO 或群聊 UMO 与 UID 建立档案。关闭后保留已有档案。 |
| `nickname_check` | 开 | 对手动确认的姓名和别名检测重名，匹配时在当轮模型请求中追加通用提醒。 |
| `nickname_contains` | 关 | 额外检测至少两个字符的受保护名称是否出现在昵称里。 |

昵称不作为归类依据。系统会对被比较的名称做 Unicode 规范化、大小写折叠和空白处理。昵称提醒不能证明冒充，插件不会据此拦截消息。通用提醒不包含任何档案的 ID、姓名、别名或原始昵称。

管理页使用 AstrBot 鉴权的插件扩展接口。具有相应管理访问权的用户可查看和修改全部身份绑定。请限制管理入口和备份文件的访问权限。

身份数据库在 `data/plugin_data/astrbot_plugin_humanizing_art/identity.sqlite3`。仅保存身份、手动姓名和别名、绑定、修订号、时间及合并指向。不保存聊天正文、平台昵称历史、图片或模型请求。活人术不会改写管理员判定、原始发送者、UMO、平台发送目标或其他插件的数据库。

**备份与恢复**　先停用插件，完整复制上述数据目录。恢复时停用插件并备份当前目录，再放回同版本的数据目录并重新启用。不要在数据库工作时覆盖文件。

详见 [架构与验证说明](docs/architecture.md) 和 [第三方声明](THIRD_PARTY_NOTICES.md)。

## 参考项目与致谢

感谢以下项目的作者和贡献者分享设计与实现。活人术 v0.1.0 可独立运行，无需安装这些插件。

### 第一阶段

| 参考项目 | 仓库维护者 | 活人术中的应用 |
| --- | --- | --- |
| [Angel Heart · 天使之心](https://github.com/kawayiYokami/astrbot_plugin_angel_heart) | kawayiYokami | 参考项目分层方式，将消息处理、身份逻辑、管理接口和前端页面分开维护。 |
| [Maskoff · 识人术](https://github.com/Yue-bin/astrbot_plugin_maskoff) | Yue-bin | 参考昵称与账号的核对机制。昵称与其他档案重名时提醒模型，避免仅凭昵称认人。 |

### 后续模块的设计参考

以下功能仍在规划中。群聊回复决策也将参考天使之心的前台、秘书和助理分工。

| 参考项目 | 仓库维护者 | 计划参考的功能 |
| --- | --- | --- |
| [LivingMemory](https://github.com/lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory) | lxfight-s-Astrbot-Plugins | 统一长期记忆引擎、关键词与向量混合检索、知识图谱和记忆整理。 |
| [Angel Memory · 天使之魂](https://github.com/kawayiYokami/astrbot_plugin_angel_memory) | kawayiYokami | 用户画像、知识库检索、认知整理和情绪变化。 |
| [Angel Eye · 天使之眼](https://github.com/kawayiYokami/astrbot_plugin_angel_eye) | kawayiYokami | 让模型按时间、发言人和关键词查询群聊记录。 |
| [Gitee AI Image](https://github.com/muyouzhi6/astrbot_plugin_gitee_aiimg) | muyouzhi6 | 按人格设置参考形象，结合当日穿搭生成自拍，并在后台生成图片和视频。 |
| [Life Scheduler](https://github.com/muyouzhi6/astrbot_plugin_life_scheduler) | muyouzhi6 | 根据节日、历史日程和近期对话安排每日活动与穿搭，将当前状态注入系统提示词。 |
