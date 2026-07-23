# Media Insight Dashboard Skill Contract

This directory packages media analysis as a Skill. The stable integration surface is the versioned contract in `schemas/`, not local file paths or CLI output text.

`request.schema.json` defines an authorized media request. `analysis.schema.json` defines evidence-linked findings. `result.schema.json` defines every terminal Skill result, including structured failures. All current schemas use contract version `1.0`.

A caller must provide a non-empty `request_id`, an authorized media reference, and a `source_type` of `local_path`, `platform_file`, or `authorized_url`. Cloud transcription or multimodal processing is opt-in through `processing_policy.allow_cloud_processing`; a platform adapter must enforce that policy before sending media to a model provider.

A successful result includes `analysis`, logical artifact references, warnings, metrics, and run metadata. A failed result has `analysis: null` and one or more errors using a documented error code. Consumers must branch on `status` and error `code`, never parse stderr text.

For local contract checks, install `requirements.txt` and run:

```bash
python -m pytest skill/media-insight-dashboard/tests
```

## Core / adapter boundary

`src/media_insight/core.py` exposes `analyze_media(AnalysisRequest, ...)`. It receives a media path plus injected `ModelProvider` and `MediaProcessor` implementations; the core does not import `argparse`, read environment variables, construct an OpenAI client, or print. The injectable transformation callbacks keep the current prompt/normalization behavior reusable while provider and platform adapters evolve.

`scripts/process_media.py` is the local CLI adapter. `scripts/cli_adapters.py` is the only current location for environment lookup, OpenAI-compatible SDK construction, ffmpeg/ffprobe discovery, and subprocess media operations. A future Agent-platform adapter must implement the two protocols in `src/media_insight/providers.py`, then pass platform file handles and artifact storage through its own boundary.

For platform integration, adapt platform file handles, short-lived credentials, artifact references, progress, cancellation, and audit IDs outside the core analysis logic. Do not add keys, long-lived signed URLs, or private media bytes to Skill logs or result metadata.
