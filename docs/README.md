# 文档索引

使用者从 [README](../README.md)开始；开发者与 Agent 先读 [AGENTS](../AGENTS.md)。运行时模型和能力以 `GET /v1/models` 为准，精确接口 schema 读取 `/openapi.json`；文档不能替代真实环境验收。

## 使用指南

- [WSL 部署](guides/wsl-deployment.md)：支持边界、CUDA 门槛、启动与排障。
- [升级与回滚](guides/upgrading.md)：checkout／发行目录更新，当前 schema 4/5→6 保留数据及更早版本边界。
- [MCP bridge](guides/mcp-bridge.md)：客户端 stdio、允许目录与工具。
- [口播、播客与批量交接](guides/batch-workflow.md)：逐素材 Context、恢复和正式结果目录。
- [日志与离线诊断](guides/asr-diagnostics.md)：默认不含正文的关联事件和诊断包。
- [官方 hcds-lan-asr Skill](../skills/hcds-lan-asr/SKILL.md)：部署后先读 `/skill`，ZIP 下载同源客户端并动态带入服务地址。

## 当前参考

- [API／产品契约](reference/asr-server-prd.md)：模型能力、生命周期、参数、错误和内存 job。
- [工作台契约](reference/product-workbench.md)：账户隔离、schema 6、视频／音频／容量、恢复、人物校对与导出。
- [平台运行契约](reference/asr-platform-runtime.md)：资源准入、FIFO、资产、持久化和就绪。
- [OpenAPI 说明资源](reference/docs-endpoint-capabilities.md)：服务实际读取的 `/docs` 描述；[MCP 指南](guides/mcp-bridge.md)由 `/docs/mcp` 读取。

## 开发与维护

- [开发与合入约定](development/contributing.md)说明 OIL 流程和 PR 权威文档检查。
- [架构演进与重构设计](development/refactoring.md)提供接手路线、兼容依据和可独立验收的拆分顺序。

- [测试指南](development/testing.md)：CPU／mock、GPU 与发布检查入口。
- [平台设计](development/platform-design.md)：资源、调度、I/O、注册与诊断的理由。
- [音频与容量设计](development/audio-storage.md)：持久 MP3、操作 PCM、互斥账本和历史迁移背景。
- [转录恢复设计](development/transcription-recovery.md)：有界策略、稀疏结果、fence 与自愈。
- [模型实践](development/asr-model-practices.md)：固定上游实现与选用依据。
- [新增引擎](development/adding-asr-engine.md)：stub、注册和真实启用门槛。
- [质量评测](../evaluation/README.md)：独立开发／验收集、CER、术语和字幕。
- [验收模板](development/validation-template.md)：版本、方法、指标、限制及脱敏证据要求。
- [未完成事项](development/roadmap.md)：质量、持续运行、平台及历史隐私整改的具体关闭条件。

## 历史验收

仅在追查版本、复现故障或核实证据时查[历史验收索引](validation/README.md)。旧记录不证明当前状态。保留原始失败和限制，公开摘要只使用已获准且脱敏的材料。

## 维护约定

每条规则归一处维护，其余入口只链接。分工、文档预算及合入条件见[开发与合入约定](development/contributing.md)。
