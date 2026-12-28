# 第三方声明

活人术 v0.2.0 使用 [GNU AGPL v3](LICENSE)。身份识别及管理页面独立实现。第一阶段参考 [Angel Heart](https://github.com/kawayiYokami/astrbot_plugin_angel_heart) 的分层方式和 [Maskoff](https://github.com/Yue-bin/astrbot_plugin_maskoff) 的昵称检测思路。

## LivingMemory

[LivingMemory 2.18.1](https://github.com/lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory/tree/bc3d7f07a6f836cf48d1d5e5b793b1a39dd145a8) 由 lxfight 及其贡献者开发，按 [AGPL v3](LICENSE) 分发。2026-12-28，活人术 v0.2.0 将上游以下代码改编至 `modules/memory/livingmemory.py`。

- `core/retrieval/bm25_retriever.py` 的中文二元组与单字检测。
- `core/retrieval/rrf_fusion.py` 的 RRF 排名融合。统一输入类型，移除未使用的分数融合与依赖。
- `storage/schema.py` 的 graph_nodes 和 graph_edges 表。增加源文档级联删除。

活人术的存储与宿主适配见同目录下的 store.py 和 service.py。完整对应源码随插件分发，也可从[项目仓库](https://github.com/LTI-Lennox/astrbot_plugin_humanizing_art)获取。

## 宿主与页面

AstrBot 主程序由用户环境提供。页面依赖 Vue、Naive UI、Lucide 等前端组件。构建时生成的 [第三方许可证清单](pages/dashboard/THIRD_PARTY_LICENSES.md) 随页面分发。对应的页面源码与锁文件位于 webui 目录。
