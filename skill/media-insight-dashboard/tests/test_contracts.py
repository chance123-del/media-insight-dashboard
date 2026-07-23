import json
import sys
from copy import deepcopy
from pathlib import Path

import unittest

try:
    import pytest
except ImportError:
    pytest = None

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "skill" / "media-insight-dashboard" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from contracts import (  # noqa: E402
    CONTRACT_VERSION,
    ContractValidationError,
    error,
    failed_result,
    validate_analysis,
    validate_request,
    validate_result,
)


def sample_analysis():
    return {
        "contract_version": CONTRACT_VERSION,
        "title": "Sample recording",
        "source": {
            "name": "sample.mp4",
            "duration": "00:00:10",
            "language": "zh-CN",
            "method": "基于音频转写与文本总结生成",
            "evidence": {"level": "transcript_verified", "method": "audio transcription"},
        },
        "summary": {
            "headline": "A verified headline",
            "overview": "A verified overview.",
            "decisions": ["Decision"],
            "actions": ["Action"],
            "evidence": {"level": "transcript_verified", "method": "audio transcription"},
        },
        "speakers": [{"name": "Speaker 1", "role": "Unknown", "focus": "Context", "evidence": {"level": "transcript_verified", "method": "audio transcription"}}],
        "highlights": [{"title": "Highlight", "speaker": "Speaker 1", "start": "00:00:01", "end": "00:00:03", "clip": "clips/one.mp4", "quote": "Quote", "why": "Reason", "evidence": {"level": "transcript_verified", "method": "audio transcription"}}],
        "timeline": [{"time": "00:00:01", "speaker": "Speaker 1", "title": "Event", "detail": "Detail", "evidence": {"level": "transcript_verified", "method": "audio transcription"}}],
        "mindmap": [{"topic": "Topic", "items": ["Item"]}],
        "notes": [],
    }


def test_request_contract_accepts_authorized_media():
    payload = {
        "contract_version": CONTRACT_VERSION,
        "request_id": "req-123",
        "media": {"source_type": "platform_file", "reference": "file-123", "name": "meeting.mp4"},
        "processing_policy": {"allow_cloud_processing": False, "max_media_bytes": 1024},
    }
    validate_request(payload)


def test_request_contract_rejects_unknown_source_type():
    payload = {"contract_version": CONTRACT_VERSION, "request_id": "req-123", "media": {"source_type": "public_url", "reference": "https://example.com/video"}}
    with unittest.TestCase().assertRaises(ContractValidationError):
        validate_request(payload)


def test_analysis_contract_accepts_evidence_linked_payload():
    validate_analysis(sample_analysis())


def test_analysis_contract_rejects_missing_evidence():
    payload = sample_analysis()
    del payload["highlights"][0]["evidence"]
    with unittest.TestCase().assertRaises(ContractValidationError):
        validate_analysis(payload)


def test_success_result_contract():
    payload = {
        "contract_version": CONTRACT_VERSION,
        "status": "success",
        "request_id": "req-123",
        "run": {"run_id": "run-123", "skill_version": "0.1.0", "method": "transcription"},
        "analysis": sample_analysis(),
        "artifacts": [{"kind": "analysis", "reference": "artifact://analysis-123", "content_type": "application/json"}],
        "warnings": [],
        "errors": [],
        "metrics": {"duration_seconds": 1.2},
    }
    validate_result(payload)


def test_failed_result_contract():
    payload = failed_result("req-123", "run-123", "validation", error("INVALID_MEDIA", "The file is unreadable."))
    validate_result(payload)


def test_failed_result_requires_an_error():
    payload = failed_result("req-123", "run-123", "validation", error("INVALID_MEDIA", "The file is unreadable."))
    payload["errors"] = []
    with unittest.TestCase().assertRaises(ContractValidationError):
        validate_result(payload)
