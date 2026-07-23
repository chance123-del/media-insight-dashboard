#!/usr/bin/env python3
"""Dependency-light contract test runner for local and CI smoke checks."""
import importlib.util
from pathlib import Path

path = Path(__file__).with_name("test_contracts.py")
spec = importlib.util.spec_from_file_location("contract_tests", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

tests = sorted(name for name in dir(module) if name.startswith("test_"))
for name in tests:
    getattr(module, name)()
    print(f"PASS {name}")
print(f"{len(tests)} contract tests passed.")
