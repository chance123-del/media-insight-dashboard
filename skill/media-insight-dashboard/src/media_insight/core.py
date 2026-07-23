"""Platform-neutral orchestration for media analysis.

This module does not parse CLI flags, read environment variables, construct vendor SDKs,
or print. Adapters supply all runtime-specific behavior through explicit dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .providers import MediaProcessor, ModelProvider


@dataclass(frozen=True)
class AnalysisRequest:
    media_path: Path
    output_dir: Path
    language: str | None = None
    transcription_prompt: str | None = None
    transcribe_model: str = "whisper-1"
    summary_model: str = "qwen3-omni-flash"
    multimodal_model: str = "qwen3-omni-flash"
    chunk_seconds: int = 90
    create_clips: bool = True
    allow_multimodal_fallback: bool = True


@dataclass
class AnalysisResult:
    analysis: dict[str, Any]
    transcript: dict[str, Any] | None
    method: str
    warnings: list[str] = field(default_factory=list)
    clips_created: int = 0


def analyze_media(
    request: AnalysisRequest,
    *,
    model_provider: ModelProvider,
    media_processor: MediaProcessor,
    normalize_transcription: Any,
    normalize_analysis: Any,
    analyze_transcript: Any,
    analyze_chunk: Any,
    merge_chunks: Any,
) -> AnalysisResult:
    """Analyze a local media file using injected providers and pure transformation functions."""
    if not request.media_path.is_file():
        raise FileNotFoundError(request.media_path)

    request.output_dir.mkdir(parents=True, exist_ok=True)
    duration_seconds = media_processor.duration_seconds(request.media_path)
    duration_text = format_timestamp(duration_seconds or 0)
    transcript: dict[str, Any] | None = None
    warnings: list[str] = []

    try:
        raw_transcript = model_provider.transcribe(
            request.media_path,
            model=request.transcribe_model,
            language=request.language,
            prompt=request.transcription_prompt,
        )
        transcript = normalize_transcription(raw_transcript, request.media_path.name, request.transcribe_model, request.language)
        if transcript.get("duration_seconds"):
            duration_seconds = float(transcript["duration_seconds"])
            duration_text = format_timestamp(duration_seconds)
        analysis = analyze_transcript(
            model_provider,
            request.summary_model,
            transcript,
            request.media_path,
            duration_text,
            request.language,
        )
        method = "transcription"
    except TimeoutError:
        raise
    except Exception as transcription_error:
        if not request.allow_multimodal_fallback:
            raise RuntimeError(f"Transcription failed and multimodal fallback is disabled. Original error: {transcription_error}") from transcription_error
        if request.media_path.suffix.lower() not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
            raise RuntimeError(f"Audio transcription failed and video fallback does not support {request.media_path.suffix} sources. Original error: {transcription_error}") from transcription_error
        if not duration_seconds:
            raise RuntimeError(f"Audio transcription failed and fallback requires duration detection. Original error: {transcription_error}") from transcription_error

        chunks = media_processor.split(
            request.media_path,
            duration_seconds=duration_seconds,
            chunk_seconds=request.chunk_seconds,
            output_dir=request.output_dir / "chunks",
        )
        chunk_summaries = []
        for chunk in chunks:
            payload = analyze_chunk(model_provider, request.multimodal_model, chunk)
            payload = globalize_chunk_payload(payload, chunk["start"])
            chunk_summaries.append(payload)
        analysis = merge_chunks(
            model_provider,
            request.multimodal_model,
            chunk_summaries,
            request.media_path,
            duration_text,
            request.language,
        )
        warnings.append("Timestamp anchors were produced by chunked multimodal analysis, not a transcript.")
        method = "multimodal_fallback"

    clips_created = 0
    if request.create_clips:
        clips_created = media_processor.create_clips(request.media_path, analysis.get("highlights", []), request.output_dir / "clips")
        if not clips_created:
            warnings.append("No clip files were created because there were no usable highlight timestamps.")
    else:
        warnings.append("No clip files were requested.")

    analysis.setdefault("notes", []).extend(warnings)
    return AnalysisResult(analysis=analysis, transcript=transcript, method=method, warnings=warnings, clips_created=clips_created)


def format_timestamp(seconds: float) -> str:
    total = max(0, int(round(float(seconds))))
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def parse_timestamp(value: str) -> float:
    text = str(value).strip().replace("：", ":")
    if "-" in text:
        text = text.split("-", 1)[0].strip()
    parts = [part for part in text.split(":") if part]
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    raise ValueError(f"Unsupported timestamp format: {value}")


def globalize_chunk_payload(payload: dict[str, Any], offset_seconds: float) -> dict[str, Any]:
    for highlight in payload.get("highlights") or []:
        if isinstance(highlight, dict):
            try:
                highlight["start"] = format_timestamp(parse_timestamp(highlight.get("start")) + offset_seconds)
                highlight["end"] = format_timestamp(parse_timestamp(highlight.get("end")) + offset_seconds)
            except Exception:
                pass
            highlight["clip"] = ""
    for event in payload.get("timeline") or []:
        if isinstance(event, dict):
            try:
                event["time"] = format_timestamp(parse_timestamp(event.get("time")) + offset_seconds)
            except Exception:
                pass
    return payload
