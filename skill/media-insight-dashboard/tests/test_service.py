import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "skill" / "media-insight-dashboard" / "src"))

from media_insight.contracts import CONTRACT_VERSION, validate_result  # noqa: E402
from media_insight.service import AnalysisDependencies, handle_request  # noqa: E402


class FakeProvider:
    def transcribe(self, media_path, *, model, language, prompt):
        return {"duration": 12, "language": language or "zh", "segments": [{"start": 0, "end": 2, "text": "hello"}]}

    def complete_json(self, *, model, messages):
        return {"title": "Mock recording"}


class TimeoutProvider(FakeProvider):
    def transcribe(self, media_path, *, model, language, prompt):
        raise TimeoutError("provider timed out")


class FakeMediaProcessor:
    def duration_seconds(self, media_path):
        return 12

    def split(self, media_path, *, duration_seconds, chunk_seconds, output_dir):
        raise AssertionError("Fallback must not run in this test")

    def create_clips(self, media_path, highlights, output_dir):
        return 0


def normalizer(raw, media_name, model, language):
    return {"duration_seconds": raw["duration"], "language": raw["language"], "segments": raw["segments"]}


def transcript_analysis(provider, model, transcript, media_path, duration, language):
    evidence = {"level": "transcript_verified", "method": "test transcription"}
    return {
        "contract_version": CONTRACT_VERSION,
        "title": "Mock recording",
        "source": {"name": media_path.name, "duration": duration, "language": language or "zh", "method": "test", "evidence": evidence},
        "summary": {"headline": "Mock headline", "overview": "Mock overview", "decisions": [], "actions": [], "evidence": evidence},
        "speakers": [],
        "highlights": [],
        "timeline": [],
        "mindmap": [],
        "notes": [],
    }


def unexpected(*args, **kwargs):
    raise AssertionError("Unexpected fallback call")


def report(analysis):
    return "# Report\n"


def dashboard(analysis, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "index.html"
    target.write_text("<html></html>", encoding="utf-8")
    return target


def failing_dashboard(analysis, output_dir):
    raise OSError("disk unavailable")


def dependencies(provider=None, dashboard_writer=dashboard):
    return AnalysisDependencies(
        model_provider=provider or FakeProvider(),
        media_processor=FakeMediaProcessor(),
        normalize_transcription=normalizer,
        normalize_analysis=unexpected,
        analyze_transcript=transcript_analysis,
        analyze_chunk=unexpected,
        merge_chunks=unexpected,
        build_report=report,
        write_dashboard=dashboard_writer,
    )


def request(media, **policy):
    return {
        "contract_version": CONTRACT_VERSION,
        "request_id": "req-service",
        "media": {"source_type": "local_path", "reference": str(media), "name": media.name},
        "outputs": ["analysis", "report", "dashboard", "transcript"],
        "processing_policy": {"allow_cloud_processing": True, **policy},
        "trace": {"audit_id": "audit-123"},
    }


def test_service_returns_success_result_and_artifacts():
    with tempfile.TemporaryDirectory() as temp:
        media = Path(temp) / "sample.mp4"
        media.write_bytes(b"media")
        output = Path(temp) / "output"
        result = handle_request(request(media), output_dir=output, dependencies=dependencies(), allow_cloud_processing=True, run_id="run-service")
    validate_result(result)
    assert result["status"] == "success"
    assert result["run"]["audit_id"] == "audit-123"
    assert {artifact["kind"] for artifact in result["artifacts"]} == {"analysis", "report", "dashboard", "transcript"}
    assert result["metrics"]["media_duration_seconds"] == 12


def test_service_denies_cloud_processing_before_model_calls():
    with tempfile.TemporaryDirectory() as temp:
        media = Path(temp) / "sample.mp4"
        media.write_bytes(b"media")
        result = handle_request(request(media), output_dir=Path(temp) / "output", dependencies=dependencies(), allow_cloud_processing=False, run_id="run-policy")
    validate_result(result)
    assert result["status"] == "failed"
    assert result["errors"][0]["code"] == "PERMISSION_DENIED"


def test_service_rejects_media_over_byte_limit():
    with tempfile.TemporaryDirectory() as temp:
        media = Path(temp) / "sample.mp4"
        media.write_bytes(b"media")
        result = handle_request(request(media, max_media_bytes=1), output_dir=Path(temp) / "output", dependencies=dependencies(), allow_cloud_processing=True, run_id="run-size")
    validate_result(result)
    assert result["errors"][0]["code"] == "MEDIA_TOO_LARGE"


def test_service_rejects_unsupported_source_type():
    with tempfile.TemporaryDirectory() as temp:
        payload = request(Path(temp) / "unused.mp4")
        payload["media"] = {"source_type": "platform_file", "reference": "file-123"}
        result = handle_request(payload, output_dir=Path(temp) / "output", dependencies=dependencies(), allow_cloud_processing=True, run_id="run-source")
    validate_result(result)
    assert result["errors"][0]["code"] == "UNSUPPORTED_MEDIA"


def test_service_maps_provider_timeout_to_retryable_error():
    with tempfile.TemporaryDirectory() as temp:
        media = Path(temp) / "sample.mp4"
        media.write_bytes(b"media")
        result = handle_request(request(media), output_dir=Path(temp) / "output", dependencies=dependencies(TimeoutProvider()), allow_cloud_processing=True, run_id="run-timeout")
    validate_result(result)
    assert result["errors"][0] == {"code": "MODEL_TIMEOUT", "message": "The model provider did not complete before the timeout.", "retryable": True}


def test_service_returns_partial_when_optional_artifact_write_fails():
    with tempfile.TemporaryDirectory() as temp:
        media = Path(temp) / "sample.mp4"
        media.write_bytes(b"media")
        result = handle_request(request(media), output_dir=Path(temp) / "output", dependencies=dependencies(dashboard_writer=failing_dashboard), allow_cloud_processing=True, run_id="run-partial")
    validate_result(result)
    assert result["status"] == "partial"
    assert result["analysis"] is not None
    assert result["errors"][0]["code"] == "PROCESSING_FAILED"
