"""Exercise actual Git trees, including stale branches and unusual path names."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from scripts.check_authority_docs import POLICY, PRODUCT, ROOT, RULES, check, documents, git


def commit(repo: Path, changes: dict[str, str | None]) -> str:
    for name, text in changes.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            path.unlink()
        else:
            path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgSign=false", "commit", "-qm", "test")
    return git(repo, "rev-parse", "HEAD").decode().strip()


SERVICE = "asr_server/workbench/service.py"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    commit(tmp_path, {SERVICE: "old", PRODUCT: "原有约定\n", "frontend/design.md": "Design"})
    return tmp_path


def test_rules_cover_existing_sources_and_point_at_current_manuals() -> None:
    # Exported packages need no Git history for this inventory.
    for _, choices in RULES:
        for doc in choices:
            assert (ROOT / doc).is_file()
    if (ROOT / ".git").exists():
        for path in git(ROOT, "ls-files", "-z").split(b"\0"):
            if path:
                documents(path.decode())


@pytest.mark.parametrize("extra", [
    {}, {"README.md": "misc"}, {"docs/research/new.md": "notes"},
    {"docs/validation/old.md": "prior evidence"}, {"frontend/design.md": "another UI"},
    {PRODUCT: " 原有约定  \n<!-- comment -->\n"},
])
def test_missing_or_irrelevant_doc_fails(repo: Path, extra: dict[str, str]) -> None:
    tip = commit(repo, {SERVICE: "new", **extra})
    assert PRODUCT in check(repo, "HEAD^", tip)[0]


def test_all_areas_required_and_worktree_does_not_count(repo: Path) -> None:
    tip = commit(repo, {SERVICE: "new", "asr_mcp/server.py": "new", PRODUCT: "补充重试状态"})
    (repo / "docs/guides").mkdir()
    (repo / "docs/guides/mcp-bridge.md").write_text("client")
    missing = check(repo, "HEAD^", tip)
    assert len(missing) == 1 and "mcp-bridge.md" in missing[0]
    assert not check(repo, tip + "^", commit(repo, {"docs/guides/mcp-bridge.md": "client usage"}))


def test_renames_count_both_sides_and_deletions_count(repo: Path) -> None:
    target = "asr_mcp/a b.py" if os.name == "nt" else "asr_mcp/a b\n.py"
    tip = commit(repo, {SERVICE: None, target: "old"})
    assert len(check(repo, tip + "^", tip)) == 2
    assert check(repo, tip, commit(repo, {target: None}))


def test_new_base_edits_are_not_pr_evidence(repo: Path) -> None:
    base = commit(repo, {PRODUCT: "upstream"})
    git(repo, "checkout", "-q", "--detach", "HEAD^")
    tip = commit(repo, {SERVICE: "new"})
    assert check(repo, base, tip)


def test_docs_only_and_shared_authority(repo: Path) -> None:
    base = commit(repo, {"docs/README.md": "index"})
    assert not check(repo, base + "^", base)
    tip = commit(repo, {"frontend/src/new.ts": "ui", SERVICE: "new", PRODUCT: "新旧工作台协定"})
    assert not check(repo, base, tip)


def test_missing_docs_unknown_files_and_invalid_refs_fail_closed(repo: Path) -> None:
    with pytest.raises(ValueError):
        check(repo, "HEAD^", commit(repo, {SERVICE: "new", PRODUCT: None}))
    with pytest.raises(ValueError):
        documents("future/new.rs")
    with pytest.raises(subprocess.CalledProcessError):
        check(repo, "no-such-ref", "HEAD")
    assert documents(".github/workflows/ci.yml") == (POLICY,)
    assert documents("scripts/check_authority_docs.py") == (POLICY,)


def test_workbench_auth_cannot_be_covered_by_audio_changes(repo: Path) -> None:
    security = "asr_server/workbench/security.py"
    tip = commit(repo, {security: "login", "docs/development/audio-storage.md": "audio"})
    assert PRODUCT in check(repo, tip + "^", tip)[0]
    assert not check(repo, tip + "^", commit(repo, {PRODUCT: "登录限制"}))
