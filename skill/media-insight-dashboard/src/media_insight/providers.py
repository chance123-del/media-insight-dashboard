"""Dependency protocols injected by CLI or Agent-platform adapters."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class ModelProvider(Protocol):
    """A model gateway capable of transcription and JSON chat analysis."""

    def transcribe(self, media_path: Path, *, model: str, language: str | None, prompt: str | None) -> Any:
        """Return a normalized verbose transcription response."""

    def complete_json(self, *, model: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """Return a JSON object from a chat or multimodal completion."""


class MediaProcessor(Protocol):
    """Media I/O required by the platform-neutral analysis pipeline."""

    def duration_seconds(self, media_path: Path) -> float | None:
        """Return duration in seconds when it can be determined."""

    def split(self, media_path: Path, *, duration_seconds: float, chunk_seconds: int, output_dir: Path) -> list[dict[str, Any]]:
        """Create chunk descriptors containing index, start, end, and path."""

    def create_clips(self, media_path: Path, highlights: list[dict[str, Any]], output_dir: Path) -> int:
        """Create clips and update each highlight's clip reference in place."""
