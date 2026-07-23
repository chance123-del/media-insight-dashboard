# Media Insight Dashboard Skill Contract

This directory packages media analysis as a Skill. The stable integration surface is the versioned contract in `schemas/`, not local file paths or CLI output text.

`request.schema.json` defines an authorized media request. `analysis.schema.json` defines evidence-linked findings. `result.schema.json` defines every terminal Skill result, including structured failures. All current schemas use contract version `1.0`.

A caller must provide a non-empty `request_id`, an authorized media reference, and a `source_type` of `local_path`, `platform_file`, or `authorized_url`. Cloud transcription or multimodal processing is opt-in through `processing_policy.allow_cloud_processing`; a platform adapter must enforce that policy before sending media to a model provider.

A successful result includes `analysis`, logical artifact references, warnings, metrics, and run metadata. A failed result has `analysis: null` and one or more errors using a documented error code. Consumers must branch on `status` and error `code`, never parse stderr text.

For local contract checks, install `requirements.txt` and run:

```bash
python -m pytest skill/media-insight-dashboard/tests
```

For platform integration, adapt platform file handles, short-lived credentials, artifact references, progress, cancellation, and audit IDs outside the core analysis logic. Do not add keys, long-lived signed URLs, or private media bytes to Skill logs or result metadata.
