# ASR 网关空闲内存调研与开发计划

2026-12-27 · OIL 技术选型与开发计划 · 基线 `1dbfa4e` · 目标环境为 WSL2、Python 3.12 和 PyTorch 2.11.0 + cu128。

## 目标与证据

空闲网关只需要回答最近一次检测的显卡状态、名称和总显存。加载模型和运算由独立 worker 负责。把探测放到线程可以让事件循环继续处理请求，线程仍共享进程的模块和内存。应让重依赖的存活时间跟随实际使用时间。

- 2026-12-27 11:23 UTC+8，原服务只有 Uvicorn 主进程。cgroup 约 571 MiB，进程 RSS 约 567 MiB，PSS 约 563 MiB。Torch 和 NVIDIA 动态库映射 RSS 合计约 247 MiB，其中约 228 MiB 为私有干净页。匿名内存约 312 MiB，部分来自相同的库，不能直接相加。单次快照无法证明泄漏或给出可节省量。
- 基线 `asr_server/main.py:84–96,142–151,226–234` 在非 mock 模式每轮从后台线程加载 torch，HTTP 仅读取缓存。原异常分支可能把旧成功结果标为新采样。只跑 `scripts/platform_gateway_memory_probe.py` 会跳过整条路径。
- `asr_server/workers/transport.py:108` 以 spawn 启动模型进程。Qwen、MOSS 适配器各自校验实际 CUDA 环境。Silero 的语音检测可能在处理任务后引入 torch，见 `audio/splitter.py` 和 `quality/speech_evidence.py`。本次针对无任务启动与周期采样，不承诺处理完任意任务后恢复相同占用。

## 方案取舍

| 方案 | 收益 | 代价或风险 |
| --- | --- | --- |
| 保留线程，拉长间隔 | 修改少 | 首次导入后依赖仍常驻 |
| 每轮执行独立 torch 查询 | 接近原探测语义 | 每 30 秒重复冷加载，峰值、CPU 与显存抖动 |
| 只运行 nvidia-smi | 无 Python 重依赖 | WSL 路径和功能有限，物理卡序号可能不同，无法判定当前 torch 是否支持 CUDA |
| 短命子进程查询驱动，首次及恢复时校验 torch | 按 CUDA 的逻辑设备顺序查询，常态免导入 torch，保留实际环境校验 | 首次仍有瞬时开销。驱动查询需要正确声明 C 接口，子进程须超时回收 |

选择最后一种。复用已有 NVIDIA 驱动和 Python 标准库，无新增包或常驻服务。每轮只读逻辑设备 0 的名称和总显存。上一次成功且设备摘要相同则复用首次校验，驱动失效时清空，恢复或摘要变化后重新验证。GPU 可见性不保证模型推理可用。相同型号和容量无法区分物理实例，在线更换 Python 包应重启服务。无 GPU、配置错误或探测失败不得把旧成功结果标成新结果。

## 一手依据

以下资料均于 2026-12-27 核对，版本以项目锁定依赖及对应 API 为准。

- [PyTorch 2.11.0 CUDA 实现](https://github.com/pytorch/pytorch/blob/v2.11.0/torch/cuda/__init__.py) 的 is_available 会先检查构建能力。只看到显卡不足以判定此 Python 环境支持 CUDA。
- [NVIDIA CUDA 设备管理](https://docs.nvidia.com/cuda/cuda-driver-api/cuda_driver_api/group__CUDA__DEVICE.html) 与 [CUDA 环境变量](https://docs.nvidia.com/cuda/cuda-programming-guide/05-appendices/environment-variables.html) 说明名称、总显存和设备重排序。交给驱动解析可见性，避免手写 UUID、MIG 和掩码规则。
- [NVIDIA 的 WSL 限制](https://docs.nvidia.com/cuda/wsl-user-guide/index.html) 说明 NVML 查询存在限制，不能凭进程表空白判定没有使用 GPU。
- [Python 3.12 异步子进程](https://docs.python.org/3.12/library/asyncio-subprocess.html) 要求调用方管理超时和进程清理。单次串行采样，取消时终止并等待退出。

## 开发顺序和验收

1. 先写非 mock 生命周期回归，用导入监视器确认原实现确实从网关导入 torch。测试使用独立目录，不启动端口、不读生产数据。
2. 将采样实现放入 `asr_server/gpu_health.py`，从 `main.py` 调用。沿用 30 秒后台节奏、日志脱敏、初始不可用对象、快照时间和原始响应字段。mock 不探测。异常或超时返回不可用，下轮重试。关闭时等待子进程回收。保留 /readyz、推理门禁、用户数据、模型与前端行为。
3. 在 `tests/test_gpu_health.py` 覆盖冷启动、稳定轮询、缺少驱动、CPU 版 torch、设备变化、缓存、错误恢复、超时和取消。更新 `docs/reference/asr-platform-runtime.md`。新增模块按现有发布规则纳入版本管理。
4. 快测覆盖 GPU、API、鉴权和就绪。独立审查后跑仓库检查、依赖检查、完整 pytest、严格 mypy 和前端构建，核对打包文件集合。遇到与平台相关的错误先对照原版。
5. 获准时在 WSL 用同一 Python 环境、相同配置、独立临时目录、无端口验证旧版与新版。记录首次和稳定期快照、进程 RSS/PSS、子进程峰值或采样上界、导入情况和设备掩码结果。验收要求稳定期主进程未导入 torch、采样结果一致、内存下降、探测进程退出。模拟结果不能代替硬件证据。

不修改在线目录、不自动部署。回退时恢复旧采样代码即可，无数据迁移。真实转录质量与长音频运行后内存不在本次测试范围。

## 隔离实测与解读

2026-12-27 11:31–11:33 UTC+8，在同一 WSL2 和同一套 Python/CUDA 依赖上，顺序启动原版和候选版的 FastAPI 生命周期。每次使用独立的工作台、临时目录和 HOME，开启真实 Qwen 适配器、MOSS 及对齐能力，使用进程内 HTTP 客户端，不监听端口、不请求转录。原在线服务同时运行，库页存在共享。每版等待两轮采样，每轮读取健康缓存 11 次并验证就绪，采样结束、子进程退出后取主进程的 /proc/self/smaps_rollup。

| 指标 | 原版 | 候选版 |
| --- | ---: | ---: |
| 首轮结束主进程 RSS | 571.89 MiB | 62.67 MiB |
| 第二轮结束主进程 RSS | 572.24 MiB | 62.67 MiB |
| 第二轮结束主进程 PSS | 444.44 MiB | 53.44 MiB |
| 第二轮匿名内存 PSS | 319.99 MiB | 46.32 MiB |
| 主进程载入 torch | 是 | 否 |
| 首轮快照等待 | 0.798 秒 | 0.836 秒 |
| 设备和显存 | RTX 5070 Ti，16,275 MiB | 相同 |

稳定采样后主进程 RSS 降低 509.57 MiB（89.0%），按共享页分摊的 PSS 降低 391 MiB。两者都不能直接等同宿主机可用内存增量。临时子进程也占内存，首轮记录的子进程峰值为 672.8 MiB，启动总峰值可能比旧版更高。不要按 63 MiB 设置服务内存上限。

另用 Linux wait4 分别测量独立采样子进程。两次稳定采样峰值 32.62 和 32.50 MiB，耗时 76 和 74 毫秒。将 CUDA_VISIBLE_DEVICES 置空时清空设备状态，恢复可见性后重新加载 PyTorch，正确报告同一设备，恢复子进程峰值 672.32 MiB。临时目录均已清理。

本次只验证了冷空闲和一次周期更新。每隔 30 秒会短暂增加约 33 MiB 的采样进程。首次启动、设备恢复、反复校验失败等情形仍可能触发高峰。没有跑带模型的实际转录、长时间压测或替换正式服务。建议发布前用独立音频样例验证推理和使用 VAD 后的空闲内存。

## 代码验收与交付范围

- 本地分支 `perf/idle-gpu-health` 基于 `1dbfa4e`。先用原实现复现无任务时导入 torch，再用同一测试确认修复。独立审查发现临时目录隔离和异常退出清理问题，修正并补上故障测试后复审通过。
- MBA，Python 3.12.16。GPU 快照、API、权限和服务生命周期局部测试 72 个通过。原先的 FFmpeg/ffprobe 4.4 不支持项目所需参数，原分支抽查的 4 个代表用例同样失败。测试工具切换到 FFmpeg 9.0 和 ffprobe 9.0.2 后，16 个失败用例全部通过。工具装在任务临时环境，项目依赖未改变。
- `uv run --frozen pytest -q -rs` 退出码 0，578 通过、6 跳过，40.97 秒。单独用 `uv run --frozen --with jinja2 pytest -q tests/test_qwen_adapter.py -k template` 补测 2 个模板用例通过。剩余 2 个在线 HTTP 用例、2 个 NVIDIA 视频用例不在这次隔离测试范围内。
- `uv run --frozen mypy asr_server asr_mcp tests scripts` 退出码 0，覆盖 149 个源文件。仓库准入、发布依赖、Gitleaks 8.30.1 当前改动与 HEAD、前端构建、发布文件集合与 Markdown 引用检查通过。
- 以上结果来自合并前的隔离验收，不代表正式实例的在线状态。
