"""Require real edits to the corresponding current manuals in the same Git diff."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV = "docs/development/"
REF = "docs/reference/"
GUIDE = "docs/guides/"
PLATFORM = REF + "asr-platform-runtime.md"
PRODUCT = REF + "product-workbench.md"
API = REF + "asr-server-prd.md"
TESTS = DEV + "testing.md"
DEPLOY = GUIDE + "wsl-deployment.md"
POLICY = DEV + "contributing.md"
BATCH = GUIDE + "batch-workflow.md"
# First matching path per file. A PR must cover every distinct requirement.
RULES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    ((".github/", ".gitleaks.toml", ".gitignore", "scripts/check_authority_docs.py",
      "scripts/check_repository.py", "scripts/check_secrets.py"), (POLICY,)),
    (("tests/", "test-fixtures/"), (TESTS,)),
    (("frontend/",), ("frontend/design.md", PRODUCT)),
    (("asr_server/workbench/",), (PRODUCT,)),
    (("asr_server/auth.py",), (API,)),
    (("asr_server/quality/", "asr_server/diarization/"), (PRODUCT, DEV + "transcription-recovery.md", API)),
    (("asr_server/audio/",), (DEV + "audio-storage.md", PLATFORM, API)),
    (("asr_server/adapters/", "asr_server/engines.py", "asr_server/registry.py"),
     (DEV + "adding-asr-engine.md", DEV + "asr-model-practices.md", API)),
    (("asr_server/skill.py", "skills/"), ("skills/hcds-lan-asr/SKILL.md", BATCH, REF + "docs-endpoint-capabilities.md")),
    (("asr_server/api/", "asr_server/main.py"), (API, PLATFORM, REF + "docs-endpoint-capabilities.md")),
    (("asr_server/",), (PLATFORM, API, DEV + "platform-design.md")),
    (("asr_mcp/",), (GUIDE + "mcp-bridge.md",)),
    (("scripts/asr_diagnostics.py",), (GUIDE + "asr-diagnostics.md",)),
    (("scripts/asr_client.py", "scripts/batch_transcribe.py", "scripts/export_transcript_artifacts.py", "examples/"),
     (BATCH, API)),
    (("scripts/check_release_dependencies.py", "scripts/workbench_release.py", "scripts/workbench_reset_tasks.py",
      "scripts/workbench_admin.py", "scripts/start_asr_server.sh", "scripts/shutdown_asr_server.sh",
      "deploy/", "requirements/", "uv.lock", "pyproject.toml", ".python-version", ".env.example"),
     (DEPLOY, GUIDE + "upgrading.md")),
    (("evaluation/", "scripts/evaluate_quality.py", "scripts/import_aishell.py"), ("evaluation/README.md",)),
    (("scripts/",), (TESTS,)),
)


def documents(path: str) -> tuple[str, ...]:
    if path.endswith(".md") or path == "LICENSE" or path.startswith("assets/readme/") and path.endswith((".svg", ".png", ".webp")):
        return ()
    for patterns, choices in RULES:
        if any(path.startswith(p) if p.endswith("/") else path == p for p in patterns):
            return choices
    raise ValueError(f"未映射路径 {path!r}，请先在 RULES 指定权威文档并更新维护指南。")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=root, timeout=30)


def body(root: Path, rev: str, doc: str) -> str:
    entry = git(root, "ls-tree", "-z", rev, "--", doc)
    if not entry.startswith((b"100644 blob ", b"100755 blob ")):
        raise ValueError(f"{doc} 必须是存在的普通文件")
    text = git(root, "show", f"{rev}:{doc}").decode("utf-8")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    return "".join(text.split())


def check(root: Path, base: str, head: str) -> list[str]:
    # Pin both trees before reading paths. Ignore the checkout and unrelated base advances.
    tip = git(root, "rev-parse", "--verify", "--end-of-options", head + "^{commit}").decode().strip()
    target = git(root, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    start = git(root, "merge-base", target, tip).decode().strip()
    raw = git(root, "diff", "--no-renames", "--name-only", "-z", start, tip, "--")
    paths = {p.decode() for p in raw.split(b"\0") if p}
    required: dict[tuple[str, ...], list[str]] = {}
    for path in sorted(paths):
        choices = documents(path)
        if choices:
            required.setdefault(choices, []).append(path)
    updated = set()
    for doc in sorted({doc for _, choices in RULES for doc in choices} & paths):
        content = body(root, tip, doc)
        if not content:
            raise ValueError(f"{doc} 的正文为空")
        if not git(root, "ls-tree", "-z", start, "--", doc) or content != body(root, start, doc):
            updated.add(doc)
    missing = []
    for choices, changed in required.items():
        matches = sorted(set(choices) & updated)
        summary = f"{changed[0]!r} 等 {len(changed)} 个文件"
        if matches:
            print(f"已覆盖 {summary} → {', '.join(matches)}")
        else:
            missing.append(f"{summary} → 请同步更新以下至少一份文档 {' 或 '.join(choices)}")
    if not required:
        print("本次没有需要同步说明的代码或配置变更。")
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="目标分支或提交")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--list", action="store_true", help="列出按顺序匹配的权威文档")
    args = parser.parse_args()
    if args.list:
        for patterns, docs in RULES:
            print(", ".join(patterns), "→", " 或 ".join(docs))
        return 0
    if not args.base:
        parser.error("需要 --base 或 --list")
    try:
        missing = check(ROOT, args.base, args.head)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"文档检查无法完成，拒绝放行。{exc}", file=sys.stderr)
        return 2
    for error in missing:
        print(error, file=sys.stderr)
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
