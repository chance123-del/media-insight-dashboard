---
name: media-insight-dashboard
description: Extract, transcribe, and analyze audio or video into speaker-specific highlights, timestamped source clips, an executive report, timeline minutes, and a switchable four-page dashboard. Use when asked to extract or summarize a local audio/video file or an accessible media URL, identify key speakers, create important video/audio excerpts, generate meeting notes, or present media analysis interactively. Prefer this skill when company gateways may expose only general LLM routes, because it can fall back from transcription to video chunking plus multimodal analysis.
---

# Media Insight Dashboard

Turn a source recording into evidence-linked deliverables. Preserve timestamps and clearly distinguish verified transcript content from interpretation. Prefer one command that attempts timestamped transcription first, then automatically falls back to video chunking plus multimodal analysis when the gateway does not expose `/audio/transcriptions` or rejects long video input.

## Workflow

1. Inspect the source. The current local adapter accepts an authorized local audio/video file. `platform_file` and `authorized_url` are reserved in the request contract for a future platform adapter; do not bypass access controls.
2. Set `MEDIA_GATEWAY_BASE_URL`, `MEDIA_GATEWAY_API_KEY`, `MEDIA_TRANSCRIBE_MODEL`, and optionally `MEDIA_MULTIMODAL_MODEL` / `MEDIA_SUMMARY_MODEL`. Keep credentials in environment variables only.
3. For local processing, use `scripts/process_media.py <media> --output-dir <folder> --allow-cloud-processing`. The CLI converts flags into a versioned request contract, writes a machine-readable `result.json`, and prints that result JSON to stdout. Alternatively pass a prepared request through `--request request.json`; the request policy and CLI flag must both explicitly authorize cloud processing.
4. The script first attempts `POST /audio/transcriptions` for segment timestamps. If that works, it generates transcript, analysis, report, clips, and dashboard from the verified transcript.
5. Label unverified identities as `Speaker 1`, `Speaker 2`, etc.; never infer a person's name solely from voice. Preserve exact timestamps when transcript segments are available. In fallback mode, treat timestamps as model-derived anchors and say so in the report when certainty is limited.
6. Identify 4-12 high-value moments. Prefer decisions, commitments, risks, disagreements, metrics, deadlines, questions, and conclusions. Record a concise rationale and exact `start`/`end` timestamps for each.
7. Cut each requested or selected clip from the original media without re-encoding where feasible. Use `ffmpeg -ss <start> -to <end> -i <input> -c copy <output>`; if a cut starts inaccurately at a keyframe, re-encode that clip and note it.
8. Write `analysis.json` using the schema below. Keep quoted excerpts short and timestamped. Pass it to `scripts/build_dashboard.py` or let `scripts/process_media.py` generate the dashboard directly.
9. Deliver: transcript when available, `analysis.json`, clip files, a concise report, and `dashboard/index.html`. Check every clip and every dashboard timestamp against the source before presenting it.

## Analysis Schema

Use JSON with these top-level fields:

```json
{
  "title": "Recording title",
  "source": {"name": "recording.mp4", "duration": "00:42:18", "language": "zh-CN", "method": "How the analysis was produced"},
  "summary": {"headline": "One-sentence conclusion", "overview": "Brief report", "decisions": [], "actions": []},
  "speakers": [{"name": "Speaker 1", "role": "Unknown", "focus": "Primary contribution"}],
  "highlights": [{"title": "Decision confirmed", "speaker": "Speaker 1", "start": "00:12:05", "end": "00:13:10", "clip": "clips/decision-confirmed.mp4", "quote": "Short supporting excerpt", "why": "Why this matters"}],
  "timeline": [{"time": "00:12:05", "speaker": "Speaker 1", "title": "Decision confirmed", "detail": "Factual minute"}],
  "mindmap": [{"topic": "Main theme", "items": ["Decision", "Risk", "Action"]}],
  "notes": ["Method notes, fallback caveats, or missing-dependency explanations"]
}
```

Use empty arrays when a category has no evidence. Do not fabricate a source URL, media file, quote, identity, time, or clip.

## Dashboard

Run:

```powershell
python scripts/build_dashboard.py analysis.json --output dashboard --media-relative ../recording.mp4
```

The dashboard has four switchable views: **重点发言人片段**, **总结**, **时间线纪要**, and **思维导图**. It runs as static HTML and needs no server. Serve its parent directory when browser media policies prevent local media playback.

## Company Gateway

Use this environment configuration for an OpenAI-compatible gateway:

```powershell
$env:MEDIA_GATEWAY_BASE_URL = "https://gateway.example.com/v1"
$env:MEDIA_GATEWAY_API_KEY = "..."
$env:MEDIA_TRANSCRIBE_MODEL = "whisper-1"
$env:MEDIA_MULTIMODAL_MODEL = "qwen3-omni-flash"
python scripts/process_media.py recording.mp4 --output-dir outputs\recording --language zh --allow-cloud-processing
```

`OPENAI_BASE_URL` and `OPENAI_API_KEY` are accepted as fallbacks. If the gateway confirms support for `POST /audio/transcriptions`, `scripts/process_media.py` will use it. If the gateway only allows general LLM routes, or rejects long video uploads on the transcription endpoint, the script will try the multimodal fallback for supported video files. For fallback mode, make `ffmpeg` and `ffprobe` available through the system `PATH`, `MEDIA_FFMPEG_PATH` / `MEDIA_FFPROBE_PATH`, or workspace `node_modules` such as `ffmpeg-static` and `ffprobe-static`.

## Quality Gate

- Verify transcript language, speaker labels, and timestamps against the recording.
- Keep all claims traceable to a timeline item or transcript excerpt.
- Use a 10-60 second default clip length unless context requires a longer passage.
- When fallback mode was used, explicitly say that transcript-grade certainty was unavailable and the output comes from chunked multimodal analysis.
- Redact or omit sensitive personal data, credentials, and private content unless the user explicitly requests and is authorized to receive it.
- Make unsupported media or missing transcription/diarization dependencies explicit; do not pretend the extraction ran.

## Resource

Use `scripts/process_media.py` as the default entrypoint for end-to-end extraction, fallback analysis, clip generation, report writing, and dashboard output. Use `scripts/transcribe_media.py` only when you explicitly need raw timestamped transcript JSON without the rest of the pipeline. Use `scripts/build_dashboard.py` to regenerate the dashboard from an edited `analysis.json`.
