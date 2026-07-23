import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "skill" / "media-insight-dashboard" / "scripts"
sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location("process_media", SCRIPTS / "process_media.py")
process_media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(process_media)


class Args:
    media = Path("recording.mp4")
    request_id = "req-cli"
    language = "zh"
    prompt = "Names: Ada"
    skip_clips = False
    allow_cloud_processing = True


def test_cli_builds_schema_compliant_local_request():
    payload = process_media.build_local_request(Args())
    assert payload == {
        "contract_version": "1.0",
        "request_id": "req-cli",
        "media": {"source_type": "local_path", "reference": "recording.mp4", "name": "recording.mp4"},
        "language": "zh",
        "transcription_prompt": "Names: Ada",
        "outputs": ["analysis", "report", "dashboard", "transcript", "clips"],
        "processing_policy": {"allow_cloud_processing": True},
    }


def test_cli_omits_clips_when_requested():
    Args.skip_clips = True
    try:
        assert "clips" not in process_media.build_local_request(Args())["outputs"]
    finally:
        Args.skip_clips = False
