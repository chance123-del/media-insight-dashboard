# Media Insight Dashboard Skill

A versioned, evidence-linked media analysis Skill for Agent workflows. It analyzes authorized audio or video through timestamped transcription when available, with a cloud multimodal fallback only when explicitly allowed.

## Integration contract

The stable machine interface is in [`skill/media-insight-dashboard/schemas/`](skill/media-insight-dashboard/schemas/): `request.schema.json`, `analysis.schema.json`, and `result.schema.json`. See the Skill contract documentation for input authorization, evidence levels, artifacts, and structured errors.

## Local development

Install Python dependencies with `python -m pip install -r requirements.txt`. Validate the contract implementation with `python skill/media-insight-dashboard/tests/run_contract_tests.py`. Build the bundled example Dashboard with `python skill/media-insight-dashboard/scripts/build_dashboard.py project/video-analysis/analysis.json --output /tmp/dashboard`.

The end-to-end processor requires an OpenAI-compatible model gateway configured through environment variables. It will not upload media unless `--allow-cloud-processing` is supplied after authorization.
