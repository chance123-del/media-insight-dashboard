"""Compatibility exports for the Media Insight contract helpers.

Runtime code imports these helpers from :mod:`media_insight.contracts`; this module keeps
existing script and test imports stable during the CLI adapter transition.
"""
from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from media_insight.contracts import (  # noqa: E402,F401
    CONTRACT_VERSION,
    ERROR_CODES,
    SKILL_VERSION,
    ContractValidationError,
    error,
    evidence,
    failed_result,
    load_schema,
    schema_dir,
    validate,
    validate_analysis,
    validate_request,
    validate_result,
)

__all__ = [
    "CONTRACT_VERSION",
    "ERROR_CODES",
    "SKILL_VERSION",
    "ContractValidationError",
    "error",
    "evidence",
    "failed_result",
    "load_schema",
    "schema_dir",
    "validate",
    "validate_analysis",
    "validate_request",
    "validate_result",
]
