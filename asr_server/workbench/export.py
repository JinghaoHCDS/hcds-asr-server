from __future__ import annotations

import json
import math
from typing import Any

from asr_server.errors import AsrError


def timestamp(seconds: float, *, vtt: bool = False) -> str:
    total_ms = max(0, round(seconds * 1000))
    hour, rest = divmod(total_ms, 3600000)
    minute, rest = divmod(rest, 60000)
    second, ms = divmod(rest, 1000)
    return f"{hour:02d}:{minute:02d}:{second:02d}{'.' if vtt else ','}{ms:03d}"


def valid_segment_timing(result: dict[str, Any]) -> bool:
    segments = [s for s in result.get("segments", []) if s.get("text", "").strip()]
    if not segments:
        return False
    try:
        duration = float(result["duration"])
        if not math.isfinite(duration) or duration <= 0:
            return False
        previous_start = -1.0
        for segment in segments:
            if segment.get("timestamp_source") not in {None, "model_segments"}:
                return False  # historical fallback chunks carry vad_chunk_window
            start, end = float(segment["start"]), float(segment["end"])
            if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration and start >= previous_start):
                return False
            previous_start = start
        # A parser dropping some text must not silently produce partial subtitles.
        return "".join("".join(s["text"].split()) for s in segments) == "".join(result["text"].split())
    except (KeyError, TypeError, ValueError):
        return False


def export_result(result: dict[str, Any], format_: str, *, segment_timestamps: bool = False) -> tuple[str, str]:
    if format_ == "txt":
        gaps = result.get("gaps") or []
        incomplete = result.get("completeness", {}).get("complete") is False
        marker = "【不完整转录】\n" if incomplete else ""
        if incomplete:
            marker += "".join(f"缺口 {timestamp(float(gap['start']), vtt=True)}–{timestamp(float(gap['end']), vtt=True)}：{gap.get('reason', 'unresolved')}\n" for gap in gaps)
            marker += "\n"
        return marker + result["text"] + "\n", "text/plain"
    if format_ == "json":
        return json.dumps(result, ensure_ascii=False, indent=2) + "\n", "application/json"
    if format_ not in {"srt", "vtt"}:
        raise AsrError(400, "bad_request", "unsupported export format")
    if result.get("completeness", {}).get("complete") is False or result.get("gaps"):
        raise AsrError(409, "transcript_incomplete", "subtitles are unavailable while transcript intervals remain unresolved")
    model_timing = (segment_timestamps and result.get("alignment_status") in {"unavailable", "segment_timed"}
                    and valid_segment_timing(result))
    if result.get("alignment_status") != "aligned" and not model_timing:
        raise AsrError(409, "alignment_pending", "subtitles are unavailable until this transcript version is aligned")
    cues: list[str] = []
    for segment in result["segments"]:
        if not segment["text"].strip():
            continue
        items = segment.get("timestamps", [])
        if model_timing:
            start, end = segment["start"], segment["end"]
        elif not items:
            raise AsrError(409, "alignment_incomplete", "a transcript segment has no real alignment")
        else:
            start, end = items[0]["start"], items[-1]["end"]
        cues.append(f"{len(cues) + 1}\n{timestamp(start, vtt=format_ == 'vtt')} --> {timestamp(end, vtt=format_ == 'vtt')}\n{segment['text']}")
    text = ("WEBVTT\n\n" if format_ == "vtt" else "") + "\n\n".join(cues) + "\n"
    return text, "text/vtt" if format_ == "vtt" else "application/x-subrip"
