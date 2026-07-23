#!/usr/bin/env python3
"""Transcribe media through an OpenAI-compatible gateway into normalized JSON."""
import argparse
import json
import os
import sys
from pathlib import Path


def get_setting(name, fallback=None, required=False):
    value = os.getenv(name) or (os.getenv(fallback) if fallback else None)
    if required and not value:
        alternatives = f" or {fallback}" if fallback else ""
        raise RuntimeError(f"Set {name}{alternatives} in the environment.")
    return value


def normalize(response, media_name, model, language):
    if hasattr(response, "model_dump"):
        raw = response.model_dump()
    elif isinstance(response, dict):
        raw = response
    else:
        raw = vars(response)
    segments = raw.get("segments") or []
    if not segments:
        raise RuntimeError(
            "The gateway returned no segments. It must support verbose_json with segment timestamps."
        )
    normalized = []
    for index, segment in enumerate(segments, 1):
        start, end = segment.get("start"), segment.get("end")
        if start is None or end is None:
            raise RuntimeError(f"Segment {index} is missing start/end timestamps.")
        normalized.append({
            "id": index,
            "start": float(start),
            "end": float(end),
            "text": str(segment.get("text", "")).strip(),
        })
    return {
        "source": media_name,
        "engine": model,
        "language": raw.get("language") or language or "unknown",
        "duration_seconds": raw.get("duration"),
        "text": str(raw.get("text", "")).strip(),
        "segments": normalized,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--language", help="ISO-639-1 language code, for example zh")
    parser.add_argument("--prompt", help="Optional transcription vocabulary prompt")
    parser.add_argument("--model", default=os.getenv("MEDIA_TRANSCRIBE_MODEL", "whisper-1"))
    args = parser.parse_args()

    if not args.media.is_file():
        raise FileNotFoundError(args.media)
    base_url = get_setting("MEDIA_GATEWAY_BASE_URL", "OPENAI_BASE_URL", required=True)
    api_key = get_setting("MEDIA_GATEWAY_API_KEY", "OPENAI_API_KEY", required=True)
    try:
        from openai import OpenAI
    except ImportError as error:
        raise RuntimeError("Install the Python openai package before running this script.") from error

    client = OpenAI(base_url=base_url.rstrip("/") + "/", api_key=api_key)
    request = {"model": args.model, "response_format": "verbose_json", "timestamp_granularities": ["segment"]}
    if args.language:
        request["language"] = args.language
    if args.prompt:
        request["prompt"] = args.prompt
    with args.media.open("rb") as media_file:
        response = client.audio.transcriptions.create(file=media_file, **request)
    output = normalize(response, args.media.name, args.model, args.language)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Created {args.output} with {len(output['segments'])} timestamped segments.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1)
