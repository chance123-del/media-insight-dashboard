"""CLI-only adapters for vendor SDK, environment configuration, and ffmpeg binaries."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from transcribe_media import get_setting


def resolve_binary(explicit_path: str | None, env_name: str, relative_candidates: list[Path]) -> Path | None:
    if explicit_path:
        path = Path(explicit_path)
        if path.is_file():
            return path
    env_path = os.getenv(env_name)
    if env_path:
        path = Path(env_path)
        if path.is_file():
            return path
    found = shutil.which(relative_candidates[0].name)
    if found:
        return Path(found)
    search_roots = [Path.cwd(), Path(__file__).resolve().parents[3]]
    for root in search_roots:
        for candidate in relative_candidates:
            path = root / candidate
            if path.is_file():
                return path
    return None


def ffmpeg_candidates() -> list[Path]:
    return [Path("node_modules/ffmpeg-static/ffmpeg.exe"), Path("node_modules/ffmpeg-static/ffmpeg"), Path("ffmpeg.exe"), Path("ffmpeg")]


def ffprobe_candidates() -> list[Path]:
    return [Path("node_modules/ffprobe-static/bin/win32/x64/ffprobe.exe"), Path("node_modules/ffprobe-static/bin/linux/x64/ffprobe"), Path("ffprobe.exe"), Path("ffprobe")]


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "clip"


class OpenAICompatibleProvider:
    """CLI adapter for a configured OpenAI-compatible gateway."""

    def __init__(self, base_url: str, api_key: str):
        try:
            from openai import OpenAI
        except ImportError as error:
            raise RuntimeError("Install dependencies from requirements.txt before running the CLI.") from error
        self.client = OpenAI(base_url=base_url.rstrip("/") + "/", api_key=api_key)

    @classmethod
    def from_environment(cls) -> "OpenAICompatibleProvider":
        base_url = get_setting("MEDIA_GATEWAY_BASE_URL", "OPENAI_BASE_URL", required=True)
        api_key = get_setting("MEDIA_GATEWAY_API_KEY", "OPENAI_API_KEY", required=True)
        return cls(base_url, api_key)

    def transcribe(self, media_path: Path, *, model: str, language: str | None, prompt: str | None) -> Any:
        request: dict[str, Any] = {"model": model, "response_format": "verbose_json", "timestamp_granularities": ["segment"]}
        if language:
            request["language"] = language
        if prompt:
            request["prompt"] = prompt
        with media_path.open("rb") as media_file:
            return self.client.audio.transcriptions.create(file=media_file, **request)

    def complete_json(self, *, model: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        response = self.client.chat.completions.create(model=model, messages=messages, response_format={"type": "json_object"}, temperature=0.2)
        return json.loads(response.choices[0].message.content)


class FfmpegMediaProcessor:
    """CLI adapter for locally installed ffmpeg and ffprobe binaries."""

    def __init__(self, ffmpeg_path: Path | None, ffprobe_path: Path | None):
        self.ffmpeg_path = ffmpeg_path
        self.ffprobe_path = ffprobe_path

    def duration_seconds(self, media_path: Path) -> float | None:
        if not self.ffprobe_path:
            return None
        result = subprocess.run([str(self.ffprobe_path), "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)], check=True, capture_output=True, text=True, encoding="utf-8")
        return float(result.stdout.strip())

    def split(self, media_path: Path, *, duration_seconds: float, chunk_seconds: int, output_dir: Path) -> list[dict[str, Any]]:
        if not self.ffmpeg_path:
            raise RuntimeError("Multimodal fallback requires ffmpeg.")
        import math
        output_dir.mkdir(parents=True, exist_ok=True)
        chunks = []
        for index in range(max(1, math.ceil(duration_seconds / chunk_seconds))):
            start = index * chunk_seconds
            end = min(duration_seconds, (index + 1) * chunk_seconds)
            path = output_dir / f"chunk-{index + 1:02d}{media_path.suffix.lower()}"
            subprocess.run([str(self.ffmpeg_path), "-y", "-ss", str(start), "-to", str(end), "-i", str(media_path), "-c", "copy", str(path)], check=True, capture_output=True)
            chunks.append({"index": index + 1, "start": start, "end": end, "path": path})
        return chunks

    def create_clips(self, media_path: Path, highlights: list[dict[str, Any]], output_dir: Path) -> int:
        if not self.ffmpeg_path:
            return 0
        output_dir.mkdir(parents=True, exist_ok=True)
        created = 0
        for index, highlight in enumerate(highlights, 1):
            start, end = highlight.get("start"), highlight.get("end")
            if not start or not end:
                continue
            target = output_dir / f"{index:02d}-{slugify(highlight.get('title') or f'clip-{index}')}{media_path.suffix.lower()}"
            subprocess.run([str(self.ffmpeg_path), "-y", "-ss", start, "-to", end, "-i", str(media_path), "-c", "copy", str(target)], check=True, capture_output=True)
            highlight["clip"] = f"clips/{target.name}"
            created += 1
        return created


def build_multimodal_message(chunk_path: Path, prompt: str) -> list[dict[str, Any]]:
    data_url = "data:;base64," + base64.b64encode(chunk_path.read_bytes()).decode("utf-8")
    return [{"role": "user", "content": [{"type": "video_url", "video_url": {"url": data_url}}, {"type": "text", "text": prompt}]}]
