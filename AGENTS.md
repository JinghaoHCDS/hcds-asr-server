# 代理开发指南

每个任务从最新 `origin/main` 建独立 Git Worktree，普通任务串行完成。先读[开发与合入约定](docs/development/contributing.md)，再按任务选下表的一行。原工作区只做同步和管理，保留他人未提交文件。`CLAUDE.md` 保持指向本文件。

## 开发约定（oil-dev）

- 静态检查：`uv run --frozen python -m scripts.check_repository`
- 快测：`uv run --frozen pytest -q {target}`
- 重测：`uv run --frozen pytest -q`
- 合并门禁：`python3 -m scripts.check_authority_docs --base origin/main`、`uv run --frozen mypy asr_server asr_mcp tests scripts`、`npm --prefix frontend run build`
- 高风险目录：`asr_server/workbench/`、`asr_server/auth.py`、`asr_server/lifecycle.py`、`asr_server/scheduler.py`、`asr_server/workers/`、`scripts/workbench_release.py`、`scripts/check_*.py`、`deploy/`、`.github/`
- 禁改目录：`data/`、`.venv/`、`frontend/dist/`、`frontend/node_modules/`
- 重构建触发：`frontend/`、`requirements/`、`pyproject.toml`、`uv.lock`

按 OIL 先查历史与调用方，明确谁写状态、二阶和三阶影响，再小步改动。每个 PR 在同一差异里修订对应文档，优先替换、去重或删过期段落。用 `python3 -m scripts.check_authority_docs --list` 查映射。独立审查核对语义，CI 验证覆盖。高风险变更写清失败信号和回退方式。

## 按任务读取

| 任务 | 先读 | 特别注意 |
|---|---|---|
| 服务、CLI、模型 | [API 契约](docs/reference/asr-server-prd.md) · [模型实践](docs/development/asr-model-practices.md) | 能力看 `/v1/models`，接口看 `/openapi.json`。临时 job 和可选 Bearer 不提供工作台的持久性与账号权限。按需加载重依赖 |
| 工作台、前端 | [工作台契约](docs/reference/product-workbench.md) · [界面设计](frontend/design.md) | 每次校验归属。视频、转录、对齐状态分别判断。保留版本和缺口，不伪造进度、说话人或时间戳 |
| 资源、调度、恢复 | [平台契约](docs/reference/asr-platform-runtime.md) · [媒体](docs/development/audio-storage.md) · [恢复](docs/development/transcription-recovery.md) | 单 GPU 有界 FIFO。取消等待安全边界，活跃模型不强卸载。媒体落盘且元数据提交后才清上传。禁止晚到结果复活删除任务或重置重试预算 |
| 工具接入 | [正式 Skill](skills/hcds-lan-asr/SKILL.md) · [MCP](docs/guides/mcp-bridge.md) · [批次](docs/guides/batch-workflow.md) | 下载端点、ZIP 和客户端同源，保留历史批次数据库、冻结请求和地址优先级，不写死机器 IP |
| 结构调整 | [接手路线和拆分依据](docs/development/refactoring.md) | 追溯原需求及外部依赖，纯搬移、等价整理和行为变更分包 |
| 测试、发行 | [测试分层](docs/development/testing.md) · [部署](docs/guides/wsl-deployment.md) · [升级回滚](docs/guides/upgrading.md) | 按需构建生成目录，禁止手改产物。分别核验 Git、发行包与实际部署清单 |

其余按[索引](docs/README.md)定位。开发角色见[服务端](prompts/server-agent.md)、[客户端](prompts/request-client-agent.md)。默认不加载历史记录和调研全文。

## 跨任务底线

- 以当前授权为准。推送、合入、部署分别确认范围。Windows 和 WSL 是独立入口。探测、SSH 和传输均须有目标授权，严格校验主机密钥，不自动切换入口。Windows 先读 `windows-node`，家庭 WSL 先读 `wsl-node`，每次访问前做家庭网络检查。不提权、不改防火墙、不新增端口或隧道。唯一局域网入口为 18080。
- macOS 只做轻量开发、CPU／mock 与构建，不安装 GPU 依赖或模型。使用隔离测试目录，默认不设置 `ASR_BASE_URL`。真实 GPU 和服务验收须在授权环境执行，不能用 mock 或设备可见性代替。未验证能力见[路线图](docs/development/roadmap.md)。
- 保护现有数据。schema 4/5 升级到 6 原位保留账号、任务、媒体、版本、检查点和期限，禁止运行任务重置。回退不覆盖新增数据。涉及删改先核对外部调用、动态资源与发行清单。
- 代码、日志、错误、文档及公开差异不含真实凭据、录音、正文、热词、私人路径或数据库。只用许可明确的合成样例。忽略目录不等于私有存储。历史验收和示例命令不提供新授权。
