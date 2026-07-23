"""Contract-driven application service for the Media Insight Skill."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .contracts import (
    CONTRACT_VERSION,
    SKILL_VERSION,
    ContractValidationError,
    error,
    failed_result,
    validate_request,
    validate_result,
)
from .core import AnalysisRequest, analyze_media
from .providers import MediaProcessor, ModelProvider


@dataclass(frozen=True)
class AnalysisDependencies:
    """Runtime capabilities and transformations injected by an adapter."""

    model_provider: ModelProvider
    media_processor: MediaProcessor
    normalize_transcription: Callable[..., dict[str, Any]]
    normalize_analysis: Callable[..., dict[str, Any]]
    analyze_transcript: Callable[..., dict[str, Any]]
    analyze_chunk: Callable[..., dict[str, Any]]
    merge_chunks: Callable[..., dict[str, Any]]
    build_report: Callable[[dict[str, Any]], str]
    write_dashboard: Callable[[dict[str, Any], Path], Path]
    model_provider_factory: Callable[[], ModelProvider] | None = None
    transcribe_model: str = "whisper-1"
    summary_model: str = "qwen3-omni-flash"
    multimodal_model: str = "qwen3-omni-flash"
    chunk_seconds: int = 90


def handle_request(
    request_payload: Any,
    *,
    output_dir: Path,
    dependencies: AnalysisDependencies,
    allow_cloud_processing: bool,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Handle one request contract and return a validated terminal result contract."""
    run_id = run_id or uuid.uuid4().hex
    request_id = _request_id(request_payload)
    audit_id = _audit_id(request_payload)

    try:
        validate_request(request_payload)
        request = request_payload
        _enforce_policy(request, allow_cloud_processing, dependencies.media_processor)
        model_provider = dependencies.model_provider_factory() if dependencies.model_provider_factory else dependencies.model_provider
        media_path = _local_media_path(request)
        requested_outputs = set(request.get("outputs") or ["analysis", "report", "dashboard", "transcript", "clips"])
        analysis_request = AnalysisRequest(
            media_path=media_path,
            output_dir=output_dir,
            language=request.get("language"),
            transcription_prompt=request.get("transcription_prompt"),
            transcribe_model=dependencies.transcribe_model,
            summary_model=dependencies.summary_model,
            multimodal_model=dependencies.multimodal_model,
            chunk_seconds=dependencies.chunk_seconds,
            create_clips="clips" in requested_outputs,
        )
        analysis_result = analyze_media(
            analysis_request,
            model_provider=model_provider,
            media_processor=dependencies.media_processor,
            normalize_transcription=dependencies.normalize_transcription,
            normalize_analysis=dependencies.normalize_analysis,
            analyze_transcript=dependencies.analyze_transcript,
            analyze_chunk=dependencies.analyze_chunk,
            merge_chunks=dependencies.merge_chunks,
        )
    except Exception as failure:
        return _validated_failure(request_id, run_id, audit_id, failure)

    result = _success_result(request_id, run_id, audit_id, analysis_result, media_path, output_dir)
    try:
        _write_requested_artifacts(result, analysis_result, output_dir, requested_outputs, dependencies)
    except Exception as failure:
        result["status"] = "partial"
        result["errors"].append(_public_error(failure))
    validate_result(result)
    return result


def _enforce_policy(request: dict[str, Any], allow_cloud_processing: bool, media_processor: MediaProcessor) -> None:
    policy = request.get("processing_policy") or {}
    if not allow_cloud_processing or policy.get("allow_cloud_processing") is not True:
        raise PolicyDeniedError("Cloud processing requires explicit authorization from both the caller and adapter.")
    if "max_cost" in policy:
        raise BudgetExceededError("The local adapter cannot enforce max_cost because no cost estimator is configured.")

    media_path = _local_media_path(request)
    if not media_path.is_file():
        raise InvalidMediaError("The local media reference does not identify a readable file.")
    if "max_media_bytes" in policy and media_path.stat().st_size > policy["max_media_bytes"]:
        raise MediaTooLargeError("The media file exceeds processing_policy.max_media_bytes.")
    if "max_duration_seconds" in policy:
        duration_seconds = media_processor.duration_seconds(media_path)
        if duration_seconds is not None and duration_seconds > policy["max_duration_seconds"]:
            raise InvalidMediaError("The media duration exceeds processing_policy.max_duration_seconds.")


def _local_media_path(request: dict[str, Any]) -> Path:
    media = request["media"]
    if media["source_type"] != "local_path":
        raise UnsupportedMediaError(f"The local adapter does not support media.source_type={media['source_type']!r}.")
    return Path(media["reference"])


def _success_result(request_id: str, run_id: str, audit_id: str | None, analysis_result: Any, media_path: Path, output_dir: Path) -> dict[str, Any]:
    run: dict[str, Any] = {"run_id": run_id, "skill_version": SKILL_VERSION, "method": analysis_result.method}
    if audit_id:
        run["audit_id"] = audit_id
    return {
        "contract_version": CONTRACT_VERSION,
        "status": "success",
        "request_id": request_id,
        "run": run,
        "analysis": analysis_result.analysis,
        "artifacts": [],
        "warnings": list(analysis_result.warnings),
        "errors": [],
        "metrics": {
            "media_duration_seconds": _media_duration_seconds(analysis_result.analysis),
            "chunks_processed": _chunks_processed(output_dir),
        },
    }


def _write_requested_artifacts(
    result: dict[str, Any],
    analysis_result: Any,
    output_dir: Path,
    requested_outputs: set[str],
    dependencies: AnalysisDependencies,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    if "analysis" in requested_outputs:
        _write_json(output_dir / "analysis.json", analysis_result.analysis)
        _artifact(result, "analysis", "analysis.json", "application/json")
    if "transcript" in requested_outputs and analysis_result.transcript:
        _write_json(output_dir / "transcript.json", analysis_result.transcript)
        _artifact(result, "transcript", "transcript.json", "application/json")
    if "report" in requested_outputs:
        (output_dir / "report.md").write_text(dependencies.build_report(analysis_result.analysis), encoding="utf-8")
        _artifact(result, "report", "report.md", "text/markdown")
    if "dashboard" in requested_outputs:
        dashboard_path = dependencies.write_dashboard(analysis_result.analysis, output_dir / "dashboard")
        _artifact(result, "dashboard", str(dashboard_path.relative_to(output_dir)), "text/html")
    if "clips" in requested_outputs:
        for highlight in analysis_result.analysis.get("highlights", []):
            reference = highlight.get("clip") if isinstance(highlight, dict) else None
            if reference:
                _artifact(result, "clip", reference, _clip_content_type(reference), highlight.get("title"))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _artifact(result: dict[str, Any], kind: str, reference: str, content_type: str, label: str | None = None) -> None:
    artifact: dict[str, Any] = {"kind": kind, "reference": reference, "content_type": content_type}
    if label:
        artifact["label"] = str(label)
    result["artifacts"].append(artifact)


def _clip_content_type(reference: str) -> str:
    extension = Path(reference).suffix.lower()
    return {
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".webm": "video/webm",
        ".mkv": "video/x-matroska",
        ".mp3": "audio/mpeg",
        ".m4a": "audio/mp4",
        ".wav": "audio/wav",
    }.get(extension, "application/octet-stream")


def _media_duration_seconds(analysis: dict[str, Any]) -> float:
    value = analysis.get("source", {}).get("duration", "00:00:00")
    try:
        hours, minutes, seconds = (int(part) for part in value.split(":"))
        return float(hours * 3600 + minutes * 60 + seconds)
    except (AttributeError, TypeError, ValueError):
        return 0.0


def _chunks_processed(output_dir: Path) -> int:
    chunks_dir = output_dir / "chunks"
    return len(list(chunks_dir.iterdir())) if chunks_dir.is_dir() else 0


def _request_id(payload: Any) -> str:
    if isinstance(payload, dict) and isinstance(payload.get("request_id"), str) and payload["request_id"]:
        return payload["request_id"]
    return "invalid-request"


def _audit_id(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    trace = payload.get("trace")
    return trace.get("audit_id") if isinstance(trace, dict) and isinstance(trace.get("audit_id"), str) else None


def _validated_failure(request_id: str, run_id: str, audit_id: str | None, failure: Exception) -> dict[str, Any]:
    result = failed_result(request_id, run_id, "request_handling", _public_error(failure), audit_id)
    validate_result(result)
    return result


def _public_error(failure: Exception) -> dict[str, Any]:
    if isinstance(failure, ContractValidationError):
        return error("INVALID_REQUEST", "The request does not match the published request contract.")
    if isinstance(failure, PolicyDeniedError):
        return error("PERMISSION_DENIED", str(failure))
    if isinstance(failure, MediaTooLargeError):
        return error("MEDIA_TOO_LARGE", str(failure))
    if isinstance(failure, BudgetExceededError):
        return error("BUDGET_EXCEEDED", str(failure))
    if isinstance(failure, UnsupportedMediaError):
        return error("UNSUPPORTED_MEDIA", str(failure))
    if isinstance(failure, InvalidMediaError) or isinstance(failure, FileNotFoundError):
        return error("INVALID_MEDIA", "The media cannot be read or does not meet local adapter requirements.")
    if isinstance(failure, TimeoutError):
        return error("MODEL_TIMEOUT", "The model provider did not complete before the timeout.", retryable=True)
    return error("PROCESSING_FAILED", "Media processing did not complete.")


class PolicyDeniedError(RuntimeError):
    pass


class MediaTooLargeError(RuntimeError):
    pass


class BudgetExceededError(RuntimeError):
    pass


class UnsupportedMediaError(RuntimeError):
    pass


class InvalidMediaError(RuntimeError):
    pass
