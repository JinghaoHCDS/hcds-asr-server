# 测试与验证

## PR 文档门禁回归

修改[合入规则](contributing.md)时运行 `uv run --frozen pytest -q tests/test_authority_docs.py tests/test_repository_policy.py tests/test_workbench_release.py`。覆盖正文净变化、跨域改名、入口预算、目标分支先行更新和临时 Git 仓库。创建或写入临时仓库的测试须在第一次 Git 操作前使用 `isolated_git` 夹具，验证上层仓库的索引及提交保持原样。补业务回归时在对应契约维护不变量，只有验证方法、覆盖边界变化或独立测试 PR 才需修订本页。

## 当前检查入口

本地使用 CPU／mock 和独立开发数据目录；不设置真实 HTTP smoke 的 `ASR_BASE_URL`。先冻结依赖，再选择与改动相称的检查；共享行为变更和发布执行完整测试、类型检查与构建，纯文档变更检查引用及资源闭包。源码支持、mock、真实 GPU 与生产实际操作分别报告。

```bash
uv sync --frozen
uv run --frozen python -m scripts.check_release_dependencies
uv run --frozen pytest -q
uv run --frozen mypy asr_server asr_mcp tests scripts
npm --prefix frontend ci
npm --prefix frontend run build
```

`build` 已包含 TypeScript 检查，无需再重复 typecheck。当前树／PR diff、Git 与忽略冲突、Markdown 与图片、发行包和官方 Skill 的检查属于交付验证。运行时 Markdown 有缺文件降级，因此 HTTP 200 之外还要核对内容与包成员。原始验收附件已从当前树删除；包内仅收录维护的摘要、许可明确的合成样例与正式资源，仍须检查引用闭包。

## 检查范围

从 Git 源码树的仓库根目录使用 Node.js 22.12 或更新版本运行 `node --experimental-strip-types --test frontend/tests/jobState.test.mjs`。前端任务状态单测覆盖进度、缺口、重试及列表和详情的刷新判断，无需安装 npm 依赖。

`integration`、`gpu`、`performance`、`release` 是已登记的 pytest markers；默认套件包含全部本地行为测试，真实 HTTP smoke 另需显式设置 `ASR_BASE_URL`。标签用于选择场景，未通过 `addopts` 排除测试。

独立 GPU 验收入口为 `scripts.platform_gpu_validation`（API／工作台／生命周期／安全恢复）、`scripts.platform_gpu_compare`（同源工作负载对照）和 `scripts.platform_prefetch_probe`（同序列预取开关）。在合格环境的独立目录执行，命令与历史证据见 [WSL 验收](../validation/2026-10-25-wsl-platform.md)。`test_forced_alignment_smoke.py` 的 `zh`／`auto` prefill 回归使用 mock，不要求 GPU 依赖。

2026-10-25 的用例合并／替代、媒体边界测量及 CI 固定版本核对归入[当日平台验收](../validation/2026-10-25-platform.md#原用例到替代证据)。当前 CI 配置见[工作流](../../.github/workflows/ci.yml)。

## 工具输出和真实验证

`scripts/` 保持相互导入和仓库根推导位置。`platform_resource_probe`、`platform_gateway_memory_probe` 等原始测量默认进入忽略的 `artifacts/platform/`，正文与请求快照按私有数据处理，不直接提交测量目录。

模型／工作台 smoke 默认 stdout 为状态、字符数、SHA-256 和数值指标；需要正文时显式 `--include-content --output`，仅写新建私有文件，stdout 不变。既有内部运行函数仍可供私有比较工具取得完整结果，不能把其返回值直接当公开报告。

## 仓库与发行资源检查

```bash
uv run --frozen python -m scripts.check_repository
uv run --frozen python -m scripts.check_secrets --gitleaks /path/to/gitleaks
uv run --frozen python -m scripts.check_secrets --gitleaks /path/to/gitleaks --ref HEAD
```

凭据扫描固定 Gitleaks 8.30.1，下载版本与校验摘要见 [CI](../../.github/workflows/ci.yml)。此命令要求目标是自身带 `.git` 的 checkout；无 Git 发行目录不能继承祖先仓库并把空扫描当通过。默认只读取 Git 跟踪内容、可见新文件及工作区增删 diff，不读取忽略的运行数据；`--ref` 可重复指定需要检查的本地引用，只检查这些提交可达的历史。CI 获取完整提交历史并检查 HEAD；发布前还需显式检查拟发布的其他分支与标签，不扫描 Agent 私有辅助引用。

扫描输出仅含规则和位置，临时报告使用同样的字段投影并在退出时删除，不保存原始命中、作者或消息。历史源码 manifest 曾包含 `asr_server/auth.py` 的 SHA-256 行；相关扫描例外只用于该摘要格式，不豁免实际凭据字段。模式未命中不等于隐私或素材公开授权。

准入检查覆盖生成目录、跟踪／忽略冲突、超过 1 MiB 的新增或改动文件、5 MiB 上限及本地 Markdown／图片／锚点。音频样例的来源、生成方法、规格和摘要以[样例说明](../../test-fixtures/audio/README.md)为准；更新时同时复核资源准入与 smoke 身份，不自动沿用旧样例的真实 GPU 验收。检查器不是完整 CommonMark 渲染器，不验证外链或全部动态 JavaScript 资源。

`workbench_release bundle` 会在生成归档前检查所收文档的资源闭包；原始验收材料不收进新包，历史记录只保留有版本和限制的精选摘要；其附件已按维护决定移除，不能把摘要改写成本轮复测。解包后可用 `check_repository --package-root /path/to/extracted-release` 复核 manifest、关键资源、前端引用及本地文档；目录内只放待检查发行内容。

恢复工具 `scripts/transcription_resilience_smoke.py` 覆盖部分结果、Range、排空、恢复和清理，使用隔离数据目录。`scripts/workbench_audio_smoke.py` 区分 mock 工程行为与真实 MP3／模型路径；GPU 工具只在当前任务授权后连接 WSL，不能在 Mac 安装模型来补验收。

[验收模板](validation-template.md)规定证据粒度；未关闭项见 [roadmap](roadmap.md)。
