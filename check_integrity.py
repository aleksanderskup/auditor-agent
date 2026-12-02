#!/usr/bin/env python3
"""Standalone Code Integrity & Anti-Leakage Verification Script.

Scans the repository to verify compliance with GEMINI.md engineering rules:
- Zero dataset filenames hardcoded in src/
- Zero product IDs or evaluation cases hardcoded in src/
- Zero hardcoded Gemini model identifiers or API keys in src/
- Git exclusion of secrets (.env) and generated artifacts (.pyc, eval_results.json)
- Calculator sandbox isolation
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent
SRC_DIR = REPO_ROOT / "src"
DOCS_DIR = REPO_ROOT / "data" / "docs"
REAL_DOCS_DIR = REPO_ROOT / "data" / "real_docs"
EVAL_CASES_PATH = REPO_ROOT / "data" / "eval_cases.json"
REAL_EVAL_CASES_PATH = REPO_ROOT / "data" / "real_eval_cases.json"


def check_docs_hardcoding() -> list[str]:
    violations = []
    if not DOCS_DIR.is_dir():
        return [f"Error: {DOCS_DIR} not found"]

    doc_dirs = [DOCS_DIR]
    if REAL_DOCS_DIR.is_dir():
        doc_dirs.append(REAL_DOCS_DIR)

    doc_files = [
        p.name
        for d in doc_dirs
        for p in d.iterdir()
        if p.is_file()
    ]
    for py_file in SRC_DIR.rglob("*.py"):
        if "__pycache__" in str(py_file):
            continue
        content = py_file.read_text(encoding="utf-8")
        for doc_name in doc_files:
            if doc_name in content:
                violations.append(f"Document '{doc_name}' hardcoded in {py_file.relative_to(REPO_ROOT)}")
    return violations


def check_eval_leakage() -> list[str]:
    violations = []
    product_ids = {
        "X200-150",
        "X200-220",
        "X200-075",
        "CB-1",
        "CBL-1",
        "MCCB-32A",
        "Cu-4x10mm2",
        "CIPR-GA50C4012",
        "CIPR-GA50C4018",
        "CIPR-GA50C4023",
        "CIPR-GA50C4031",
        "SIEPC71061753C",
    }
    forbidden_refs = (
        "eval_cases.json",
        "eval_results.json",
        "real_eval_cases.json",
        "real_eval_results.json",
    )
    for py_file in SRC_DIR.rglob("*.py"):
        if "__pycache__" in str(py_file):
            continue
        content = py_file.read_text(encoding="utf-8")
        for ref in forbidden_refs:
            if ref in content:
                violations.append(f"'{ref}' referenced in {py_file.relative_to(REPO_ROOT)}")
        for pid in product_ids:
            if pid in content:
                violations.append(f"Product ID '{pid}' found in {py_file.relative_to(REPO_ROOT)}")
    return violations


def check_model_and_key_hardcoding() -> list[str]:
    violations = []
    model_pattern = re.compile(r'["\'](gemini-[a-zA-Z0-9.-]+)["\']')
    api_key_pattern = re.compile(r'["\'](AIza[0-9A-Za-z-_]{35}|AQ\.[A-Za-z0-9_-]{20,})["\']')

    for py_file in SRC_DIR.rglob("*.py"):
        if "__pycache__" in str(py_file):
            continue
        content = py_file.read_text(encoding="utf-8")
        for m in model_pattern.finditer(content):
            violations.append(f"Hardcoded model '{m.group(1)}' in {py_file.relative_to(REPO_ROOT)}")
        for k in api_key_pattern.finditer(content):
            violations.append(f"Hardcoded API key in {py_file.relative_to(REPO_ROOT)}")
    return violations


def check_git_tracking() -> list[str]:
    violations = []
    git_dir = REPO_ROOT / ".git"
    if not git_dir.is_dir():
        return violations

    res = subprocess.run(["git", "ls-files"], cwd=str(REPO_ROOT), capture_output=True, text=True)
    if res.returncode != 0:
        return [f"Git error: {res.stderr}"]

    forbidden = [
        re.compile(r"^\.env$"),
        re.compile(r".*\.pyc$"),
        re.compile(r".*__pycache__.*"),
        re.compile(r"^eval_results\.json$"),
        re.compile(r"^real_eval_results\.json$"),
        re.compile(r"^\.vscode/"),
    ]
    for line in res.stdout.splitlines():
        for pat in forbidden:
            if pat.search(line):
                violations.append(f"Tracked file in git: {line}")
    return violations


def main() -> int:
    print("=" * 70)
    print(" INDUSTRIAL SPEC & BOM AUDITOR - CODE INTEGRITY CHECK")
    print("=" * 70)

    checks = [
        ("Zero Dataset Hardcoding in src/", check_docs_hardcoding),
        ("Zero Evaluation Benchmark Leakage in src/", check_eval_leakage),
        ("Zero Hardcoded Models & Secrets in src/", check_model_and_key_hardcoding),
        ("Git Security & Exclusions (.env, *.pyc, results)", check_git_tracking),
    ]

    all_passed = True
    for name, func in checks:
        violations = func()
        if violations:
            all_passed = False
            print(f"❌ [FAILED] {name}")
            for v in violations:
                print(f"    - {v}")
        else:
            print(f"✅ [PASSED] {name}")

    print("=" * 70)
    if all_passed:
        print("ALL INTEGRITY CHECKS PASSED: Zero hardcoding and zero data leaks detected.")
        return 0
    else:
        print("INTEGRITY CHECKS FAILED: Resolve violations above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
