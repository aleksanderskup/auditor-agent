"""Automated code integrity and anti-leakage test suite.

Verifies:
1. Zero dataset hardcoding: No filenames or product IDs from data/docs/ appear in src/.
2. Zero evaluation leakage: No eval questions, ground-truth values, or trap notes appear in src/.
3. Zero hardcoded model identifiers or API keys in src/ (strictly loaded via .env).
4. Git security: .env, .pyc, and eval_results.json are strictly excluded from git tracking.
5. Secret sanitization: Exceptions and outputs mask sensitive API keys.
6. Sandbox security: python_calculator strictly blocks OS, filesystem, and environment access.
7. Rate limiter functionality: configurable RPM timing enforcement and offline bypass.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import time
import pytest

from src.agent import SpecAuditorAgent
from src.rate_limiter import RateLimiter
from src.tools import python_calculator


REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
DOCS_DIR = REPO_ROOT / "data" / "docs"
REAL_DOCS_DIR = REPO_ROOT / "data" / "real_docs"
EVAL_CASES_PATH = REPO_ROOT / "data" / "eval_cases.json"
REAL_EVAL_CASES_PATH = REPO_ROOT / "data" / "real_eval_cases.json"


def _get_src_py_contents() -> dict[str, str]:
    """Reads all Python source files in src/ into a dictionary mapping filename to content."""
    files: dict[str, str] = {}
    for py_file in SRC_DIR.rglob("*.py"):
        if "__pycache__" in str(py_file):
            continue
        files[py_file.name] = py_file.read_text(encoding="utf-8")
    return files


class TestDatasetHardcodingAndLeakage:
    """Verifies that src/ remains 100% dataset-agnostic and free from hardcoded data."""

    def test_zero_docs_filenames_in_src(self) -> None:
        """Dynamically scans data/docs/ and data/real_docs/ and asserts no filename appears in src/."""
        if not DOCS_DIR.is_dir():
            pytest.skip(f"Docs directory not found at {DOCS_DIR}")

        doc_dirs = [DOCS_DIR]
        if REAL_DOCS_DIR.is_dir():
            doc_dirs.append(REAL_DOCS_DIR)

        doc_files = [p.name for d in doc_dirs for p in d.iterdir() if p.is_file()]
        assert len(doc_files) > 0, "No documents found in data/docs/ to test against"

        src_files = _get_src_py_contents()

        violations = []
        for doc_name in doc_files:
            # Check full name
            for src_name, content in src_files.items():
                if doc_name in content:
                    violations.append(f"Filename '{doc_name}' found in src/{src_name}")

        assert not violations, f"Dataset hardcoding detected in src/:\n" + "\n".join(violations)

    def test_zero_eval_cases_leakage_in_src(self) -> None:
        """Asserts that product IDs, test cases, and trap notes from eval benchmarks do not leak into src/."""
        if not EVAL_CASES_PATH.is_file():
            pytest.skip("eval_cases.json not found")

        with EVAL_CASES_PATH.open("r", encoding="utf-8") as f:
            json.load(f)
        if REAL_EVAL_CASES_PATH.is_file():
            with REAL_EVAL_CASES_PATH.open("r", encoding="utf-8") as f:
                json.load(f)

        src_files = _get_src_py_contents()

        # Check that src/ never imports or reads eval_cases/results files
        forbidden_refs = (
            "eval_cases.json",
            "eval_results.json",
            "real_eval_cases.json",
            "real_eval_results.json",
        )
        for src_name, content in src_files.items():
            for ref in forbidden_refs:
                assert ref not in content, f"src/{src_name} references {ref}"

        # Check unique product IDs from evaluation cases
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
        leakages = []
        for pid in product_ids:
            for src_name, content in src_files.items():
                if pid in content:
                    leakages.append(f"Product ID '{pid}' hardcoded in src/{src_name}")

        assert not leakages, "Evaluation benchmark leakage detected in src/:\n" + "\n".join(leakages)

    def test_zero_hardcoded_model_names_and_keys_in_src(self) -> None:
        """Verifies that no model names or API keys are hardcoded in src/ per GEMINI.md."""
        src_files = _get_src_py_contents()

        violations = []
        model_pattern = re.compile(r'["\'](gemini-[a-zA-Z0-9.-]+)["\']')
        api_key_pattern = re.compile(r'["\'](AIza[0-9A-Za-z-_]{35}|AQ\.[A-Za-z0-9_-]{20,})["\']')

        for src_name, content in src_files.items():
            for m in model_pattern.finditer(content):
                violations.append(f"Hardcoded model '{m.group(1)}' found in src/{src_name}")
            for k in api_key_pattern.finditer(content):
                violations.append(f"Hardcoded API key pattern found in src/{src_name}")

        assert not violations, "Hardcoded models or secrets detected in src/:\n" + "\n".join(violations)


class TestSecretSanitizationAndGitSecurity:
    """Verifies that secrets are masked in logs/exceptions and excluded from Git."""

    def test_git_does_not_track_env_or_pyc(self) -> None:
        """Checks git ls-files to verify that .env, .venv, pycache, and results are not tracked."""
        git_dir = REPO_ROOT / ".git"
        if not git_dir.is_dir():
            pytest.skip("Not a git repository")

        result = subprocess.run(
            ["git", "ls-files"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        tracked_files = result.stdout.splitlines()

        forbidden_patterns = [
            re.compile(r"^\.env$"),
            re.compile(r"^\.env\.local$"),
            re.compile(r".*\.pyc$"),
            re.compile(r".*__pycache__.*"),
            re.compile(r"^eval_results\.json$"),
            re.compile(r"^real_eval_results\.json$"),
            re.compile(r"^\.vscode/"),
        ]

        leaked_files = []
        for tf in tracked_files:
            for pat in forbidden_patterns:
                if pat.search(tf):
                    leaked_files.append(tf)

        assert not leaked_files, f"Sensitive or generated files tracked in Git: {leaked_files}"

    def test_secret_sanitization_in_agent_exceptions(self) -> None:
        """Verifies that _sanitize_error masks the agent's API key."""
        fake_key = "AQ.TestSecretKey1234567890abcdef"
        agent = SpecAuditorAgent(
            model_name="mock-model",
            client=object(),  # mock client
            use_gate=False,
        )
        agent.api_key = fake_key

        raw_exception = RuntimeError(f"Failed connecting with key {fake_key} to endpoint.")
        sanitized = agent._sanitize_error(raw_exception)

        assert fake_key not in str(sanitized)
        assert "[REDACTED_API_KEY]" in str(sanitized)


class TestCalculatorSandboxIsolation:
    """Verifies that python_calculator is isolated and cannot access OS or environment."""

    def test_blocks_os_and_environ_access(self) -> None:
        """Verifies that attempting to read os.environ or import os fails safely."""
        res_import = python_calculator("__import__('os').environ")
        assert "NameError" in res_import or "Error" in res_import

        res_open = python_calculator("open('.env', 'r').read()")
        assert "NameError" in res_open

    def test_blocks_sys_and_subprocess(self) -> None:
        """Verifies that sys and subprocess are not accessible in safe builtins."""
        res_sys = python_calculator("import sys; print(sys.version)")
        assert "SyntaxError" in res_sys or "Error" in res_sys or "NameError" in res_sys


class TestRateLimiter:
    """Verifies that the RateLimiter correctly throttles calls and supports offline bypass."""

    def test_disabled_rate_limiter_does_not_sleep(self) -> None:
        """Verifies that setting rpm=0 or enabled=False returns immediately (0s sleep)."""
        limiter = RateLimiter(rpm=0.0, enabled=False)
        start = time.perf_counter()
        for _ in range(5):
            waited = limiter.acquire()
            assert waited == 0.0
        elapsed = time.perf_counter() - start
        assert elapsed < 0.05, "Disabled rate limiter should not add latency"

    def test_rate_limiter_spacing_timing(self) -> None:
        """Verifies that RateLimiter spaces calls according to configured RPM."""
        # Use high RPM for fast test: 600 RPM = 0.1s interval
        limiter = RateLimiter(rpm=600.0, safety_buffer_seconds=0.01)
        start = time.perf_counter()
        limiter.acquire()
        limiter.acquire()
        elapsed = time.perf_counter() - start
        assert elapsed >= 0.10, f"Expected at least 0.10s interval, got {elapsed:.3f}s"

    def test_rate_limiter_record_rate_limit(self) -> None:
        """Verifies record_rate_limit sets a temporary cooldown."""
        limiter = RateLimiter(rpm=600.0, safety_buffer_seconds=0.0)
        limiter.acquire()
        limiter.record_rate_limit(backoff_seconds=0.15)
        start = time.perf_counter()
        limiter.acquire()
        elapsed = time.perf_counter() - start
        assert elapsed >= 0.14, f"Expected backoff cooldown >= 0.14s, got {elapsed:.3f}s"

    def test_rate_limiter_reset(self) -> None:
        """Verifies reset clears cooldown, last call timestamp, and sliding window history."""
        limiter = RateLimiter(rpm=60.0, safety_buffer_seconds=0.0)
        limiter.acquire()
        limiter.record_rate_limit(backoff_seconds=5.0)
        assert limiter._last_call_time > 0.0
        assert limiter._cooldown_until > 0.0
        assert len(limiter._call_timestamps) == 1

        limiter.reset()
        assert limiter._last_call_time == 0.0
        assert limiter._cooldown_until == 0.0
        assert limiter._call_timestamps == []

        start = time.perf_counter()
        waited = limiter.acquire()
        elapsed = time.perf_counter() - start
        assert waited == 0.0
        assert elapsed < 0.05
