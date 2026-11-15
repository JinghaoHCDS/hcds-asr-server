from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.evaluate_quality import error_counts, normalize, percentile, score_run, score_sample


def test_cer_counts_do_not_hide_deletions_and_insertions() -> None:
    missing = error_counts("你好世界", "你好")
    repeated = error_counts("你好", "你好你好")
    assert missing["deletions"] == 2
    assert missing["cer"] == .5
    assert repeated["insertions"] == 2
    assert repeated["cer"] == 1
    assert error_counts("", "编造")["cer"] is None
    assert normalize("ＡＳＲ， 你好。") == "asr你好"


def test_term_recall_is_not_a_hit_count_and_alignment_cannot_reuse_units() -> None:
    case: dict[str, Any] = {"id": "a", "duration_seconds": 10, "reference_text": "Qwen Qwen",
        "terms": ["Qwen"], "absent_terms": ["ABSENT"],
        "alignment_reference": [{"index": 1, "text": "你好", "start": 0, "end": 1}]}
    score = score_sample(case, {"text": "Qwen ABSENT", "timestamps": [{"text": "你好", "start": 0, "end": 1}]})
    assert score["expected_terms"] == 2
    assert score["recovered_terms"] == 1
    assert score["absent_term_insertions"] == 1
    assert score["alignment_matched_units"] == 0
    assert percentile([.1, .2, .7], .95) == .7


def test_mock_and_missing_duration_buckets_never_pass_release_gate(tmp_path: Path) -> None:
    (tmp_path / "run.json").write_text(json.dumps({"mock": True}))
    case: dict[str, Any] = {"id": "a", "duration_seconds": 13, "reference_text": "你好"}
    for profile in ["legacy", "quality_60_0"]:
        (tmp_path / profile).mkdir()
        (tmp_path / profile / "a.json").write_text(json.dumps({"text": "你好"}))
    report = score_run([case], tmp_path, ["legacy", "quality_60_0"], "acceptance")
    assert report["status"] == "not_accepted"
    assert report["selected_candidate"] is None
