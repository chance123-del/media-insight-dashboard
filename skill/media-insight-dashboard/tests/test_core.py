import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "skill" / "media-insight-dashboard" / "src"))

from media_insight.core import AnalysisRequest, analyze_media  # noqa: E402


class FakeProvider:
    def transcribe(self, media_path, *, model, language, prompt):
        return {"duration": 12, "language": language or "zh", "text": "hello", "segments": [{"start": 0, "end": 2, "text": "hello"}]}

    def complete_json(self, *, model, messages):
        return {"title": "Mock recording", "summary": {"headline": "Mock headline", "overview": "Mock overview", "decisions": [], "actions": []}, "speakers": [], "highlights": [], "timeline": [], "mindmap": [], "notes": []}


class FakeMediaProcessor:
    def duration_seconds(self, media_path):
        return 12

    def split(self, media_path, *, duration_seconds, chunk_seconds, output_dir):
        raise AssertionError("Fallback must not run when transcription succeeds")

    def create_clips(self, media_path, highlights, output_dir):
        return 0


def normalizer(raw, media_name, model, language):
    return {"duration_seconds": raw["duration"], "language": raw["language"], "segments": raw["segments"]}


def transcript_analysis(provider, model, transcript, media_path, duration, language):
    return {"title": "Mock recording", "source": {"duration": duration}}


def unused(*args, **kwargs):
    raise AssertionError("Unexpected fallback call")


def test_core_runs_without_environment_or_cli_dependencies():
    with tempfile.TemporaryDirectory() as temp:
        media = Path(temp) / "sample.mp4"
        media.write_bytes(b"fake media")
        old = dict(os.environ)
        for key in list(os.environ):
            if key.startswith("MEDIA_") or key.startswith("OPENAI_"):
                del os.environ[key]
        try:
            result = analyze_media(
                AnalysisRequest(media_path=media, output_dir=Path(temp) / "output", create_clips=False),
                model_provider=FakeProvider(),
                media_processor=FakeMediaProcessor(),
                normalize_transcription=normalizer,
                normalize_analysis=unused,
                analyze_transcript=transcript_analysis,
                analyze_chunk=unused,
                merge_chunks=unused,
            )
        finally:
            os.environ.clear()
            os.environ.update(old)
    assert result.method == "transcription"
    assert result.analysis["source"]["duration"] == "00:00:12"
    assert result.transcript["segments"][0]["text"] == "hello"
