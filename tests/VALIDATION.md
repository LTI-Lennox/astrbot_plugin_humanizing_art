# 活人术 v0.1.0 · 第一阶段验证记录

测试环境为 Windows、Python 3.12、AstrBot 4.30.4、Node.js 24、pnpm 11 和无界面 Microsoft Edge。最终安装包共 52 个文件，213,518 字节。

SHA-256 为 `FDD13DD2F4420F0AD40FA07E6DC15BB2555DD25CB362B5F0864A0C63B7810872`。

| 检查 | 结果 |
| --- | --- |
| 单元测试 | 18 项全部通过。覆盖跨平台合并、私聊 UMO、群聊 UID 约束、自动建档、昵称提醒、冲突回滚、分页和数据库版本保护等。 |
| 并发建档 | 两个 SQLite 连接并发处理同一账号的 50 次识别，仅产生一份档案。 |
| 静态检查 | Ruff 检查及格式验证、Vue TypeScript 类型检查、Vite 生产构建通过。 |
| ZIP | 条目无重复，CRC 正常，所有打包文件内容与工作区一致，未包含数据库、依赖目录或字节码。 |
| AstrBot 安装 | 在全新临时根目录调用 PluginManager.install_plugin_from_file 安装 ZIP 的副本。视图发现、扩展接口、消息查询、模型提示、热重载及卸载通过。 |
| 浏览器 | 使用 AstrBot 桥接脚本和真实插件后端，验证建档、修改、组合绑定、合并、解绑、筛选、无 UID 私聊预览及拒绝群聊单独绑定。 |
| 页面宽度 | 1230、834、390、320 像素下测试。可切换深色模式。 |

测试父页面模拟宿主管理面板转发，测试使用构造的消息事件和虚拟账号。未在实际生产机器人上安装，未向 QQ、WebChat 或模型服务发送消息。

[桌面页面](../docs/screenshots/desktop.png) · [手机页面](../docs/screenshots/mobile.png) · [深色页面](../docs/screenshots/dark.png)

复测方式见 [架构与验证说明](../docs/architecture.md)。
