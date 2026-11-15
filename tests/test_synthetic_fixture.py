from __future__ import annotations

import hashlib
import json
import wave

from scripts.generate_test_audio import OUTPUT, REFERENCE


def test_published_fixture_matches_its_audio_and_reference_metadata() -> None:
    info = json.loads(OUTPUT.with_suffix(".source.json").read_text())
    assert info["kind"] == "synthetic_speech_fixture"
    assert info["sha256"] == hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    assert info["reference_sha256"] == hashlib.sha256(REFERENCE.read_bytes()).hexdigest()
    assert info["reference_file"] == REFERENCE.name
    with wave.open(str(OUTPUT), "rb") as audio:
        assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) == (1, 2, 16000)
        assert audio.getnframes() == info["frames"]
        assert audio.getnframes() / audio.getframerate() == info["duration_seconds"]
    assert 1 < info["duration_seconds"] <= 30
    assert OUTPUT.stat().st_size < 1024 * 1024
