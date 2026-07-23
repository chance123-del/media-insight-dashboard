#!/usr/bin/env python3
"""Process local media into transcript or fallback multimodal analysis, clips, report, and dashboard."""
import argparse
import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from build_dashboard import write_dashboard
from contracts import CONTRACT_VERSION, evidence, validate_analysis
from transcribe_media import get_setting, normalize as normalize_transcription


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def clean_text(value):
    if value is None:
        return ""
    return str(value).strip()


def slugify(value):
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "clip"


def parse_timestamp(value):
    text = clean_text(value)
    if not text:
        raise ValueError("missing timestamp")
    if "-" in text:
        text = text.split("-", 1)[0].strip()
    text = text.replace("：", ":")
    parts = [part for part in text.split(":") if part]
    if len(parts) == 2:
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds)
    if len(parts) == 3:
        hours, minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    raise ValueError(f"unsupported timestamp format: {value}")


def format_timestamp(seconds):
    total = max(0, int(round(float(seconds))))
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def resolve_binary(explicit_path, env_name, relative_candidates):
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


def ffmpeg_candidates():
    return [
        Path("node_modules/ffmpeg-static/ffmpeg.exe"),
        Path("node_modules/ffmpeg-static/ffmpeg"),
        Path("ffmpeg.exe"),
        Path("ffmpeg"),
    ]


def ffprobe_candidates():
    return [
        Path("node_modules/ffprobe-static/bin/win32/x64/ffprobe.exe"),
        Path("node_modules/ffprobe-static/bin/linux/x64/ffprobe"),
        Path("ffprobe.exe"),
        Path("ffprobe"),
    ]


def detect_duration(ffprobe_path, media_path):
    if not ffprobe_path:
        return None
    result = subprocess.run(
        [
            str(ffprobe_path),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return float(result.stdout.strip())


def get_client():
    try:
        from openai import OpenAI
    except ImportError as error:
        raise RuntimeError("Install the Python openai package before running this script.") from error

    base_url = get_setting("MEDIA_GATEWAY_BASE_URL", "OPENAI_BASE_URL", required=True)
    api_key = get_setting("MEDIA_GATEWAY_API_KEY", "OPENAI_API_KEY", required=True)
    return OpenAI(base_url=base_url.rstrip("/") + "/", api_key=api_key)


def request_json(client, model, messages):
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    return json.loads(response.choices[0].message.content)


def normalize_analysis(data, media_name, duration_text, language, method):
    evidence_level = "transcript_verified" if "转写" in method else "model_derived"
    evidence_method = method
    source = data.get("source") if isinstance(data.get("source"), dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}

    speakers = []
    for raw in as_list(data.get("speakers")):
        if isinstance(raw, dict):
            speakers.append(
                {
                    "name": clean_text(raw.get("name") or raw.get("speaker") or "Speaker 1"),
                    "role": clean_text(raw.get("role") or "Unknown"),
                    "focus": clean_text(raw.get("focus") or raw.get("description") or raw.get("speech") or raw.get("content")),
                }
            )

    highlights = []
    for raw in as_list(data.get("highlights")):
        if isinstance(raw, dict):
            highlights.append(
                {
                    "title": clean_text(raw.get("title") or raw.get("event") or "Highlight"),
                    "speaker": clean_text(raw.get("speaker") or "Speaker 1"),
                    "start": clean_text(raw.get("start") or raw.get("time") or "00:00:00"),
                    "end": clean_text(raw.get("end") or raw.get("time") or "00:00:10"),
                    "clip": clean_text(raw.get("clip")),
                    "quote": clean_text(raw.get("quote") or raw.get("content")),
                    "why": clean_text(raw.get("why") or raw.get("detail") or raw.get("event")),
                }
            )
        elif isinstance(raw, str):
            highlights.append(
                {
                    "title": clean_text(raw),
                    "speaker": "Speaker 1",
                    "start": "00:00:00",
                    "end": "00:00:10",
                    "clip": "",
                    "quote": "",
                    "why": clean_text(raw),
                }
            )

    timeline = []
    for raw in as_list(data.get("timeline")):
        if isinstance(raw, dict):
            timeline.append(
                {
                    "time": clean_text(raw.get("time") or "00:00:00"),
                    "speaker": clean_text(raw.get("speaker") or "Speaker 1"),
                    "title": clean_text(raw.get("title") or raw.get("event") or "Timeline item"),
                    "detail": clean_text(raw.get("detail") or raw.get("event") or raw.get("content")),
                }
            )

    raw_mindmap = data.get("mindmap")
    mindmap = []
    if isinstance(raw_mindmap, list):
        for raw in raw_mindmap:
            if isinstance(raw, dict):
                mindmap.append(
                    {
                        "topic": clean_text(raw.get("topic") or raw.get("branch") or raw.get("central_topic") or "Topic"),
                        "items": [clean_text(item) for item in as_list(raw.get("items") or raw.get("details") or raw.get("subtopics")) if clean_text(item)],
                    }
                )
    elif isinstance(raw_mindmap, dict):
        if "branches" in raw_mindmap:
            for raw in as_list(raw_mindmap.get("branches")):
                if isinstance(raw, dict):
                    mindmap.append(
                        {
                            "topic": clean_text(raw.get("branch") or raw.get("topic") or "Topic"),
                            "items": [clean_text(item) for item in as_list(raw.get("details") or raw.get("items")) if clean_text(item)],
                        }
                    )
        else:
            for topic, items in raw_mindmap.items():
                if isinstance(items, list):
                    mindmap.append({"topic": clean_text(topic), "items": [clean_text(item) for item in items if clean_text(item)]})
                else:
                    mindmap.append({"topic": clean_text(topic), "items": [clean_text(items)]})

    notes = [clean_text(item) for item in as_list(data.get("notes") or data.get("confidence_notes")) if clean_text(item)]

    shared_evidence = evidence(evidence_level, evidence_method)
    return {
        "contract_version": CONTRACT_VERSION,
        "title": clean_text(data.get("title") or media_name),
        "source": {
            "name": clean_text(source.get("name") or media_name),
            "duration": clean_text(source.get("duration") or duration_text),
            "language": clean_text(source.get("language") or language or "unknown"),
            "method": clean_text(source.get("method") or method),
            "evidence": shared_evidence,
        },
        "summary": {
            "headline": clean_text(summary.get("headline") or data.get("headline") or "Media summary"),
            "overview": clean_text(summary.get("overview") or data.get("overview")),
            "decisions": [clean_text(item) for item in as_list(summary.get("decisions") or data.get("decisions")) if clean_text(item)],
            "actions": [clean_text(item) for item in as_list(summary.get("actions") or data.get("actions")) if clean_text(item)],
            "evidence": shared_evidence,
        },
        "speakers": [{**item, "evidence": shared_evidence} for item in speakers],
        "highlights": [{**item, "evidence": shared_evidence} for item in highlights],
        "timeline": [{**item, "evidence": shared_evidence} for item in timeline],
        "mindmap": mindmap,
        "notes": notes,
    }


def build_report(analysis):
    lines = [
        "# 视频/音频内容提取报告",
        "",
        "## 结论",
        analysis["summary"]["headline"] or "暂无结论。",
        "",
        "## 概述",
        analysis["summary"]["overview"] or "暂无概述。",
        "",
        "## 关键决策/判断",
    ]
    decisions = analysis["summary"]["decisions"] or ["暂无明确决策。"]
    lines.extend([f"- {item}" for item in decisions])
    lines.extend(["", "## 关键动作"])
    actions = analysis["summary"]["actions"] or ["暂无明确动作。"]
    lines.extend([f"- {item}" for item in actions])
    if analysis.get("notes"):
        lines.extend(["", "## 备注"])
        lines.extend([f"- {item}" for item in analysis["notes"]])
    return "\n".join(lines) + "\n"


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def try_transcription(client, media_path, output_path, language, prompt, model):
    request = {"model": model, "response_format": "verbose_json", "timestamp_granularities": ["segment"]}
    if language:
        request["language"] = language
    if prompt:
        request["prompt"] = prompt
    with media_path.open("rb") as media_file:
        response = client.audio.transcriptions.create(file=media_file, **request)
    transcript = normalize_transcription(response, media_path.name, model, language)
    write_json(output_path, transcript)
    return transcript


def analyze_transcript(client, model, transcript, media_path, duration_text, language):
    transcript_lines = []
    for segment in transcript.get("segments", []):
        transcript_lines.append(
            f"[{format_timestamp(segment['start'])}-{format_timestamp(segment['end'])}] {clean_text(segment['text'])}"
        )
    prompt = f"""
你是一名内容分析助手。请只基于下面的带时间戳转写内容输出一个合法 JSON 对象，不要输出 markdown，不要虚构人名、结论或时间。

JSON 顶层字段必须为：
title, source, summary, speakers, highlights, timeline, mindmap, notes

其中：
- source: name, duration, language, method
- summary: headline, overview, decisions, actions
- speakers: 数组，元素含 name, role, focus
- highlights: 数组，元素含 title, speaker, start, end, clip, quote, why
- timeline: 数组，元素含 time, speaker, title, detail
- mindmap: 数组，元素含 topic, items
- notes: 字符串数组

约束：
- 时间统一用 HH:MM:SS
- 不能确认身份时使用 Speaker 1、Speaker 2
- highlights 选 4 到 8 条高价值片段
- clip 字段先留空字符串
- method 写“基于音频转写与文本总结生成”

媒体名称：{media_path.name}
媒体时长：{duration_text}
语言：{language or transcript.get("language") or "unknown"}

转写内容：
{os.linesep.join(transcript_lines)}
""".strip()
    return normalize_analysis(
        request_json(client, model, [{"role": "user", "content": prompt}]),
        media_path.name,
        duration_text,
        language or transcript.get("language"),
        "基于音频转写与文本总结生成",
    )


def split_media(ffmpeg_path, media_path, duration_seconds, chunk_seconds, chunk_dir):
    chunk_dir.mkdir(parents=True, exist_ok=True)
    chunks = []
    chunk_count = max(1, math.ceil(duration_seconds / chunk_seconds))
    for index in range(chunk_count):
        start = index * chunk_seconds
        end = min(duration_seconds, (index + 1) * chunk_seconds)
        chunk_path = chunk_dir / f"chunk-{index + 1:02d}{media_path.suffix.lower()}"
        subprocess.run(
            [
                str(ffmpeg_path),
                "-y",
                "-ss",
                str(start),
                "-to",
                str(end),
                "-i",
                str(media_path),
                "-c",
                "copy",
                str(chunk_path),
            ],
            check=True,
            capture_output=True,
        )
        chunks.append({"index": index + 1, "start": start, "end": end, "path": chunk_path})
    return chunks


def analyze_video_chunk(client, model, chunk):
    prompt = """
请只返回一个合法 JSON 对象，字段固定为：
overview（字符串）, speakers（数组，元素含 name role focus）, highlights（数组，元素含 title speaker start end quote why）, timeline（数组，元素含 time speaker title detail）, mindmap（数组，元素含 topic items）, decisions（字符串数组）, actions（字符串数组）, confidence_notes（字符串数组）。

要求：
1. 时间使用当前片段内 HH:MM:SS。
2. 不能确认身份就用 Speaker 1、Speaker 2。
3. highlights 最多 4 条，timeline 4 到 8 条。
4. 只基于视频里看得见、听得到的内容作答，不要虚构。
""".strip()
    data_url = "data:;base64," + base64.b64encode(chunk["path"].read_bytes()).decode("utf-8")
    return request_json(
        client,
        model,
        [
            {
                "role": "user",
                "content": [
                    {"type": "video_url", "video_url": {"url": data_url}},
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    )


def globalize_chunk_payload(payload, offset_seconds):
    for highlight in as_list(payload.get("highlights")):
        if isinstance(highlight, dict):
            try:
                highlight["start"] = format_timestamp(parse_timestamp(highlight.get("start")) + offset_seconds)
                highlight["end"] = format_timestamp(parse_timestamp(highlight.get("end")) + offset_seconds)
            except Exception:
                pass
            highlight["clip"] = ""
    for event in as_list(payload.get("timeline")):
        if isinstance(event, dict):
            try:
                event["time"] = format_timestamp(parse_timestamp(event.get("time")) + offset_seconds)
            except Exception:
                pass
    return payload


def analyze_via_multimodal(client, media_path, output_dir, duration_seconds, duration_text, language, model, ffmpeg_path, chunk_seconds):
    chunk_dir = output_dir / "chunks"
    chunks = split_media(ffmpeg_path, media_path, duration_seconds, chunk_seconds, chunk_dir)
    chunk_summaries = []
    for chunk in chunks:
        payload = analyze_video_chunk(client, model, chunk)
        payload = globalize_chunk_payload(payload, chunk["start"])
        write_json(output_dir / f"chunk-{chunk['index']:02d}.json", payload)
        chunk_summaries.append(payload)

    prompt = f"""
请把下面多个视频片段分析结果合并成一个最终 JSON 对象，只返回合法 JSON，不要 markdown。

顶层字段必须为：
title, source, summary, speakers, highlights, timeline, mindmap, notes

其中：
- source: name, duration, language, method
- summary: headline, overview, decisions, actions
- speakers: 数组，元素含 name, role, focus
- highlights: 数组，元素含 title, speaker, start, end, clip, quote, why
- timeline: 数组，元素含 time, speaker, title, detail
- mindmap: 数组，元素含 topic, items
- notes: 字符串数组

约束：
- 时间统一用 HH:MM:SS
- clip 字段先留空字符串
- 只能使用片段结果里已经出现的信息，不要补新事实
- 如果无法确认人物身份，用通用标签
- method 写“基于视频切片与多模态分析生成”

媒体名称：{media_path.name}
时长：{duration_text}
语言：{language or "unknown"}

片段分析：
{json.dumps(chunk_summaries, ensure_ascii=False)}
""".strip()
    merged = request_json(client, model, [{"role": "user", "content": prompt}])
    analysis = normalize_analysis(
        merged,
        media_path.name,
        duration_text,
        language,
        "基于视频切片与多模态分析生成",
    )
    analysis["notes"].append("音频转写接口不可用，已自动切换到视频切片 + 多模态分析 fallback。")
    return analysis


def create_clips(ffmpeg_path, media_path, analysis, clips_dir):
    clips_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    for index, highlight in enumerate(analysis.get("highlights", []), 1):
        start = highlight.get("start")
        end = highlight.get("end")
        if not start or not end:
            continue
        target = clips_dir / f"{index:02d}-{slugify(highlight.get('title') or f'clip-{index}')}{media_path.suffix.lower()}"
        subprocess.run(
            [str(ffmpeg_path), "-y", "-ss", start, "-to", end, "-i", str(media_path), "-c", "copy", str(target)],
            check=True,
            capture_output=True,
        )
        highlight["clip"] = f"clips/{target.name}"
        created += 1
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--language", help="ISO-639-1 language code such as zh")
    parser.add_argument("--prompt", help="Optional transcription vocabulary prompt")
    parser.add_argument("--transcribe-model", default=os.getenv("MEDIA_TRANSCRIBE_MODEL", "whisper-1"))
    parser.add_argument("--summary-model", default=os.getenv("MEDIA_SUMMARY_MODEL") or os.getenv("MEDIA_MULTIMODAL_MODEL") or "qwen3-omni-flash")
    parser.add_argument("--multimodal-model", default=os.getenv("MEDIA_MULTIMODAL_MODEL", "qwen3-omni-flash"))
    parser.add_argument("--chunk-seconds", type=int, default=90)
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    parser.add_argument("--skip-clips", action="store_true")
    parser.add_argument("--allow-cloud-processing", action="store_true", help="Explicitly allow media to be sent to a configured model provider.")
    args = parser.parse_args()

    if not args.media.is_file():
        raise FileNotFoundError(args.media)
    if not args.allow_cloud_processing:
        raise PermissionError("Cloud processing is disabled. Re-run with --allow-cloud-processing after confirming that this media may be sent to the configured model provider.")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    client = get_client()
    ffmpeg_path = resolve_binary(args.ffmpeg, "MEDIA_FFMPEG_PATH", ffmpeg_candidates())
    ffprobe_path = resolve_binary(args.ffprobe, "MEDIA_FFPROBE_PATH", ffprobe_candidates())
    duration_seconds = None
    if ffprobe_path:
        try:
            duration_seconds = detect_duration(ffprobe_path, args.media)
        except Exception:
            duration_seconds = None
    duration_text = format_timestamp(duration_seconds or 0)

    transcript_path = args.output_dir / "transcript.json"
    try:
        transcript = try_transcription(client, args.media, transcript_path, args.language, args.prompt, args.transcribe_model)
        if transcript.get("duration_seconds"):
            duration_seconds = float(transcript["duration_seconds"])
            duration_text = format_timestamp(duration_seconds)
        analysis = analyze_transcript(client, args.summary_model, transcript, args.media, duration_text, args.language)
    except Exception as error:
        if args.media.suffix.lower() not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
            raise RuntimeError(
                f"Audio transcription failed and video fallback does not support {args.media.suffix} sources. Original error: {error}"
            ) from error
        if not ffmpeg_path or not duration_seconds:
            raise RuntimeError(
                f"Audio transcription failed and fallback requires ffmpeg plus duration detection. Original error: {error}"
            ) from error
        analysis = analyze_via_multimodal(
            client,
            args.media,
            args.output_dir,
            duration_seconds,
            duration_text,
            args.language or "unknown",
            args.multimodal_model,
            ffmpeg_path,
            args.chunk_seconds,
        )

    if not args.skip_clips and ffmpeg_path:
        created = create_clips(ffmpeg_path, args.media, analysis, args.output_dir / "clips")
        if not created:
            analysis.setdefault("notes", []).append("未生成实体片段文件，因为没有找到可裁剪的重点时间段。")
    else:
        analysis.setdefault("notes", []).append("未生成实体片段文件。")

    analysis_path = args.output_dir / "analysis.json"
    report_path = args.output_dir / "report.md"
    validate_analysis(analysis)
    write_json(analysis_path, analysis)
    report_path.write_text(build_report(analysis), encoding="utf-8")
    dashboard_path = write_dashboard(analysis, args.output_dir / "dashboard")

    print(f"Created {analysis_path}")
    print(f"Created {report_path}")
    print(f"Created {dashboard_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1)
