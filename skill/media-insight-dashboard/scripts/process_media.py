#!/usr/bin/env python3
"""Local CLI adapter for the contract-driven Media Insight Dashboard Skill."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(CORE))

from media_insight.contracts import CONTRACT_VERSION
from media_insight.service import AnalysisDependencies, handle_request
from build_dashboard import write_dashboard
from cli_adapters import (
    FfmpegMediaProcessor,
    OpenAICompatibleProvider,
    build_multimodal_message,
    ffmpeg_candidates,
    ffprobe_candidates,
    resolve_binary,
)
from contracts import evidence
from transcribe_media import normalize as normalize_transcription


def as_list(value):
    return value if isinstance(value, list) else ([] if value is None else [value])


def clean_text(value):
    return "" if value is None else str(value).strip()


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "clip"


def normalize_analysis(data, media_name, duration_text, language, method):
    source = data.get("source") if isinstance(data.get("source"), dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    evidence_level = "transcript_verified" if "转写" in method else "model_derived"
    shared_evidence = evidence(evidence_level, method)
    speakers = [{"name": clean_text(item.get("name") or item.get("speaker") or "Speaker 1"), "role": clean_text(item.get("role") or "Unknown"), "focus": clean_text(item.get("focus") or item.get("description") or item.get("speech") or item.get("content")), "evidence": shared_evidence} for item in as_list(data.get("speakers")) if isinstance(item, dict)]
    highlights = []
    for item in as_list(data.get("highlights")):
        if isinstance(item, dict):
            highlights.append({"title": clean_text(item.get("title") or item.get("event") or "Highlight"), "speaker": clean_text(item.get("speaker") or "Speaker 1"), "start": clean_text(item.get("start") or item.get("time") or "00:00:00"), "end": clean_text(item.get("end") or item.get("time") or "00:00:10"), "clip": clean_text(item.get("clip")), "quote": clean_text(item.get("quote") or item.get("content")), "why": clean_text(item.get("why") or item.get("detail") or item.get("event")), "evidence": shared_evidence})
        elif isinstance(item, str):
            highlights.append({"title": clean_text(item), "speaker": "Speaker 1", "start": "00:00:00", "end": "00:00:10", "clip": "", "quote": "", "why": clean_text(item), "evidence": shared_evidence})
    timeline = [{"time": clean_text(item.get("time") or "00:00:00"), "speaker": clean_text(item.get("speaker") or "Speaker 1"), "title": clean_text(item.get("title") or item.get("event") or "Timeline item"), "detail": clean_text(item.get("detail") or item.get("event") or item.get("content")), "evidence": shared_evidence} for item in as_list(data.get("timeline")) if isinstance(item, dict)]
    raw_mindmap = data.get("mindmap")
    mindmap = []
    if isinstance(raw_mindmap, list):
        mindmap = [{"topic": clean_text(item.get("topic") or item.get("branch") or item.get("central_topic") or "Topic"), "items": [clean_text(value) for value in as_list(item.get("items") or item.get("details") or item.get("subtopics")) if clean_text(value)]} for item in raw_mindmap if isinstance(item, dict)]
    elif isinstance(raw_mindmap, dict):
        for topic, items in raw_mindmap.items():
            mindmap.append({"topic": clean_text(topic), "items": [clean_text(value) for value in as_list(items) if clean_text(value)]})
    return {
        "contract_version": CONTRACT_VERSION,
        "title": clean_text(data.get("title") or media_name),
        "source": {"name": clean_text(source.get("name") or media_name), "duration": clean_text(source.get("duration") or duration_text), "language": clean_text(source.get("language") or language or "unknown"), "method": clean_text(source.get("method") or method), "evidence": shared_evidence},
        "summary": {"headline": clean_text(summary.get("headline") or data.get("headline") or "Media summary"), "overview": clean_text(summary.get("overview") or data.get("overview")), "decisions": [clean_text(value) for value in as_list(summary.get("decisions") or data.get("decisions")) if clean_text(value)], "actions": [clean_text(value) for value in as_list(summary.get("actions") or data.get("actions")) if clean_text(value)], "evidence": shared_evidence},
        "speakers": speakers, "highlights": highlights, "timeline": timeline, "mindmap": mindmap,
        "notes": [clean_text(value) for value in as_list(data.get("notes") or data.get("confidence_notes")) if clean_text(value)],
    }


def request_json(provider, model, messages):
    return provider.complete_json(model=model, messages=messages)


def analyze_transcript(provider, model, transcript, media_path, duration_text, language):
    lines = [f"[{int(segment['start']) // 3600:02d}:{(int(segment['start']) % 3600) // 60:02d}:{int(segment['start']) % 60:02d}-{int(segment['end']) // 3600:02d}:{(int(segment['end']) % 3600) // 60:02d}:{int(segment['end']) % 60:02d}] {clean_text(segment['text'])}" for segment in transcript.get("segments", [])]
    prompt = f"""你是一名内容分析助手。请只基于以下带时间戳转写输出合法 JSON，不要 markdown 或虚构事实。顶层字段：title, source, summary, speakers, highlights, timeline, mindmap, notes。时间统一用 HH:MM:SS；无法确认身份用 Speaker 1；重点片段 4 到 8 条；clip 留空。method 写“基于音频转写与文本总结生成”。媒体名称：{media_path.name}。媒体时长：{duration_text}。语言：{language or transcript.get('language') or 'unknown'}。\n\n转写内容：\n{os.linesep.join(lines)}"""
    return normalize_analysis(request_json(provider, model, [{"role": "user", "content": prompt}]), media_path.name, duration_text, language or transcript.get("language"), "基于音频转写与文本总结生成")


def analyze_chunk(provider, model, chunk):
    prompt = """请只返回合法 JSON：overview、speakers、highlights、timeline、mindmap、decisions、actions、confidence_notes。时间使用当前片段内 HH:MM:SS；身份无法确认使用 Speaker 1；只基于视频中看见或听到的内容，不要虚构。"""
    return request_json(provider, model, build_multimodal_message(chunk["path"], prompt))


def merge_chunks(provider, model, chunks, media_path, duration_text, language):
    prompt = f"""请将下列视频片段分析合并为一个合法 JSON，不要 markdown。顶层字段：title, source, summary, speakers, highlights, timeline, mindmap, notes。只能使用片段中已有信息；时间统一 HH:MM:SS；clip 留空；method 写“基于视频切片与多模态分析生成”。媒体：{media_path.name}；时长：{duration_text}；语言：{language or 'unknown'}。\n\n片段分析：\n{json.dumps(chunks, ensure_ascii=False)}"""
    analysis = normalize_analysis(request_json(provider, model, [{"role": "user", "content": prompt}]), media_path.name, duration_text, language, "基于视频切片与多模态分析生成")
    analysis["notes"].append("音频转写接口不可用，已自动切换到视频切片 + 多模态分析 fallback。")
    return analysis


def build_report(analysis):
    summary = analysis["summary"]
    lines = ["# 视频/音频内容提取报告", "", "## 结论", summary["headline"] or "暂无结论。", "", "## 概述", summary["overview"] or "暂无概述。", "", "## 关键决策/判断"]
    lines.extend(f"- {item}" for item in summary["decisions"] or ["暂无明确决策。"])
    lines.extend(["", "## 关键动作"])
    lines.extend(f"- {item}" for item in summary["actions"] or ["暂无明确动作。"])
    if analysis.get("notes"):
        lines.extend(["", "## 备注", *[f"- {item}" for item in analysis["notes"]]])
    return "\n".join(lines) + "\n"


def build_local_request(args):
    return {
        "contract_version": CONTRACT_VERSION,
        "request_id": args.request_id or f"local-{args.media.stem}",
        "media": {"source_type": "local_path", "reference": str(args.media), "name": args.media.name},
        "language": args.language,
        "transcription_prompt": args.prompt,
        "outputs": ["analysis", "report", "dashboard", "transcript"] + ([] if args.skip_clips else ["clips"]),
        "processing_policy": {"allow_cloud_processing": args.allow_cloud_processing},
    }


def load_request(args):
    if args.request:
        return json.loads(args.request.read_text(encoding="utf-8"))
    return build_local_request(args)


def dependencies(args):
    processor = FfmpegMediaProcessor(
        resolve_binary(args.ffmpeg, "MEDIA_FFMPEG_PATH", ffmpeg_candidates()),
        resolve_binary(args.ffprobe, "MEDIA_FFPROBE_PATH", ffprobe_candidates()),
    )
    return AnalysisDependencies(
        model_provider=None,
        model_provider_factory=OpenAICompatibleProvider.from_environment,
        media_processor=processor,
        normalize_transcription=normalize_transcription,
        normalize_analysis=normalize_analysis,
        analyze_transcript=analyze_transcript,
        analyze_chunk=analyze_chunk,
        merge_chunks=merge_chunks,
        build_report=build_report,
        write_dashboard=write_dashboard,
        transcribe_model=args.transcribe_model,
        summary_model=args.summary_model,
        multimodal_model=args.multimodal_model,
        chunk_seconds=args.chunk_seconds,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", nargs="?", type=Path)
    parser.add_argument("--request", type=Path, help="Path to a request-contract JSON document.")
    parser.add_argument("--result", type=Path, help="Path for the result-contract JSON document.")
    parser.add_argument("--request-id")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--language")
    parser.add_argument("--prompt")
    parser.add_argument("--transcribe-model", default=os.getenv("MEDIA_TRANSCRIBE_MODEL", "whisper-1"))
    parser.add_argument("--summary-model", default=os.getenv("MEDIA_SUMMARY_MODEL") or os.getenv("MEDIA_MULTIMODAL_MODEL") or "qwen3-omni-flash")
    parser.add_argument("--multimodal-model", default=os.getenv("MEDIA_MULTIMODAL_MODEL", "qwen3-omni-flash"))
    parser.add_argument("--chunk-seconds", type=int, default=90)
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    parser.add_argument("--skip-clips", action="store_true")
    parser.add_argument("--allow-cloud-processing", action="store_true", help="Explicitly authorize configured model-provider processing.")
    args = parser.parse_args()
    if not args.request and not args.media:
        parser.error("media is required unless --request is provided")

    output_dir = args.output_dir
    result = handle_request(
        load_request(args),
        output_dir=output_dir,
        dependencies=dependencies(args),
        allow_cloud_processing=args.allow_cloud_processing,
    )
    result_path = args.result or output_dir / "result.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] in {"success", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
