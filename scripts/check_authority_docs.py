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
# Only the always-read entry points have a hard budget. Topic guides are on demand.
ENTRY_LIMIT = 8 * 1024
ENTRIES = {"AGENTS.md", "docs/README.md", POLICY}
TEST_PATHS = ("tests/", "test-fixtures/")
# First matching path per file. A PR must cover every distinct requirement.
RULES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    ((".github/", ".gitleaks.toml", ".gitignore", "scripts/check_authority_docs.py",
      "scripts/check_repository.py", "scripts/check_secrets.py"), (POLICY,)),
    (TEST_PATHS, (TESTS,)),
    (("frontend/",), ("frontend/design.md", PRODUCT)),
    (("asr_server/workbench/",), (PRODUCT,)),
    (("asr_server/auth.py",), (API,)),
    (("asr_server/quality/", "asr_server/diarization/"), (PRODUCT, DEV + "transcription-recovery.md", API)),
    (("asr_server/audio/",), (DEV + "audio-storage.md", PLATFORM, API)),
    (("asr_server/adapters/", "asr_server/engines.py", "asr_server/registry.py"),
     (DEV + "adding-asr-engine.md", DEV + "asr-model-practices.md", API)),
    (("asr_server/skill.py", "skills/"), ("skills/hcds-lan-asr/SKILL.md", BATCH, REF + "docs-endpoint-capabilities.md")),
    (("asr_server/api/",), (API,)),
    (("asr_server/main.py",), (API, PLATFORM, REF + "docs-endpoint-capabilities.md")),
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


def body(root: Path, rev: str, doc: str, *, enforce_limit: bool = False) -> str | None:
    # Literal paths also work for names containing Git pathspec metacharacters.
    entry = git(root, "--literal-pathspecs", "ls-tree", "-z", rev, "--", doc)
    if not entry.startswith((b"100644 blob ", b"100755 blob ")):
        return None
    raw = git(root, "cat-file", "blob", f"{rev}:{doc}")
    if enforce_limit and doc in ENTRIES and len(raw) > ENTRY_LIMIT:
        raise ValueError(f"{doc} 超过 {ENTRY_LIMIT} 字节。请精简入口，细节移入已有专题并链接。")
    text = re.sub(r"<!--.*?-->", "", raw.decode("utf-8"), flags=re.DOTALL)
    return "".join(char for char in text if char.isalnum())


def edited_docs(root: Path, start: str, tip: str, paths: set[str]) -> set[str]:
    protected = ENTRIES | {doc for _, choices in RULES for doc in choices}
    updated = set()
    for doc in sorted(path for path in paths if path.endswith(".md")):
        content = body(root, tip, doc, enforce_limit=True)
        if not content:
            if doc in protected:
                raise ValueError(f"{doc} 必须保留非空的普通文档正文")
            continue
        if content != body(root, start, doc):
            updated.add(doc)
    return updated


def check(root: Path, base: str, head: str) -> list[str]:
    # Pin both trees before reading paths. Ignore the checkout and unrelated base advances.
    tip = git(root, "rev-parse", "--verify", "--end-of-options", head + "^{commit}").decode().strip()
    target = git(root, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    start = git(root, "merge-base", target, tip).decode().strip()
    raw = git(root, "diff", "--no-renames", "--name-only", "-z", start, tip, "--")
    paths = {p.decode() for p in raw.split(b"\0") if p}
    required: dict[tuple[str, ...], list[str]] = {}
    for path in sorted(paths):
        if not path.startswith(TEST_PATHS) and (choices := documents(path)):
            required.setdefault(choices, []).append(path)
    # Regression coverage travels with the feature contract. Standalone test
    # changes still need a maintained description of the verification boundary.
    if not required and (tests := sorted(p for p in paths if p.startswith(TEST_PATHS) and documents(p))):
        required[(TESTS,)] = tests
    updated = edited_docs(root, start, tip, paths)
    missing = []
    for choices, changed in required.items():
        matches = sorted(set(choices) & updated)
        summary = f"{changed[0]!r} 等 {len(changed)} 个文件"
        if matches:
            print(f"已覆盖 {summary} → {', '.join(matches)}")
        else:
            missing.append(f"{summary} → 请同步更新以下至少一份文档 {' 或 '.join(choices)}")
    if not required:
        if not updated:
            missing.append("每个 PR 至少更新一份 Markdown 正文。空白、注释或仅标点不计。")
        else:
            print(f"已更新 {len(updated)} 份文档。")
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="目标分支或提交")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--list", action="store_true", help="列出按顺序匹配的权威文档")
    args = parser.parse_args()
    if args.list:
        for patterns, docs in RULES:
            note = "（仅测试或夹具单独变更时）" if patterns == TEST_PATHS else ""
            print(", ".join(patterns), "→", " 或 ".join(docs), note)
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
