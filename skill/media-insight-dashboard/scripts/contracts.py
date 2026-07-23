#!/usr/bin/env python3
"""Versioned request, analysis, result, and error contracts for the Media Insight Skill."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CONTRACT_VERSION = "1.0"
SKILL_VERSION = "0.1.0"
ERROR_CODES = {
    "INVALID_REQUEST",
    "INVALID_MEDIA",
    "MEDIA_TOO_LARGE",
    "PERMISSION_DENIED",
    "UNSUPPORTED_MEDIA",
    "TRANSCRIPTION_UNAVAILABLE",
    "MODEL_TIMEOUT",
    "BUDGET_EXCEEDED",
    "PROCESSING_FAILED",
    "OUTPUT_VALIDATION_FAILED",
}


class ContractValidationError(ValueError):
    """Raised when a payload does not meet a published Skill contract."""


def schema_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "schemas"


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((schema_dir() / name).read_text(encoding="utf-8"))


def validate(payload: Any, schema_name: str) -> None:
    """Validate a payload with the published schema, with a useful error message."""
    try:
        from jsonschema import Draft7Validator, RefResolver
    except ImportError as error:
        raise RuntimeError("Install dependencies from requirements.txt before validating contracts.") from error

    root = schema_dir().resolve().as_uri() + "/"
    schemas = {name: load_schema(name) for name in ("request.schema.json", "analysis.schema.json", "result.schema.json")}
    store = {root + name: schema for name, schema in schemas.items()}
    store.update({schema["$id"]: schema for schema in schemas.values() if "$id" in schema})
    resolver = RefResolver(base_uri=root, referrer=schemas[schema_name], store=store)
    errors = sorted(Draft7Validator(schemas[schema_name], resolver=resolver).iter_errors(payload), key=lambda item: list(item.path))
    if errors:
        first = errors[0]
        path = ".".join(str(item) for item in first.path) or "$"
        raise ContractValidationError(f"{schema_name} validation failed at {path}: {first.message}")


def validate_request(payload: Any) -> None:
    validate(payload, "request.schema.json")


def validate_analysis(payload: Any) -> None:
    validate(payload, "analysis.schema.json")


def validate_result(payload: Any) -> None:
    validate(payload, "result.schema.json")


def evidence(level: str, method: str, references: list[str] | None = None) -> dict[str, Any]:
    if level not in {"transcript_verified", "model_derived", "unknown"}:
        raise ValueError(f"Unsupported evidence level: {level}")
    output: dict[str, Any] = {"level": level, "method": method}
    if references:
        output["references"] = references
    return output


def error(code: str, message: str, retryable: bool = False, details: dict[str, Any] | None = None) -> dict[str, Any]:
    if code not in ERROR_CODES:
        raise ValueError(f"Unsupported error code: {code}")
    output: dict[str, Any] = {"code": code, "message": message, "retryable": retryable}
    if details:
        output["details"] = details
    return output


def failed_result(request_id: str, run_id: str, method: str, failure: dict[str, Any], audit_id: str | None = None) -> dict[str, Any]:
    run: dict[str, Any] = {"run_id": run_id, "skill_version": SKILL_VERSION, "method": method}
    if audit_id:
        run["audit_id"] = audit_id
    return {
        "contract_version": CONTRACT_VERSION,
        "status": "failed",
        "request_id": request_id,
        "run": run,
        "analysis": None,
        "artifacts": [],
        "warnings": [],
        "errors": [failure],
        "metrics": {},
    }
