"""Evaluation script for Industrial Spec & BOM Auditor.

Runs SpecAuditorAgent across all evaluation cases (default: 12 cases from data/eval_cases.json)
both with and without code-gated validation (use_gate=False vs use_gate=True).
Compares accuracy, self-correction impact, execution time, and token consumption.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent import SpecAuditorAgent


def _normalize_unit(unit_str: Optional[str]) -> str:
    """Normalizes units for consistent comparison (e.g. mm² -> mm2, °C -> C)."""
    if not unit_str:
        return ""
    norm = str(unit_str).strip().lower()
    norm = norm.replace("²", "2").replace("³", "3")
    norm = norm.replace("°c", "c").replace("deg c", "c").replace("celsius", "c")
    norm = norm.replace("amperes", "a").replace("ampere", "a").replace("amps", "a").replace("amp", "a")
    norm = norm.replace("watts", "w").replace("watt", "w")
    norm = norm.replace("percent", "%")
    norm = norm.replace("euros", "eur").replace("euro", "eur")
    return norm.strip()


def _parse_bool(val: Any) -> Optional[bool]:
    """Safely parses boolean values from bool, int, or string."""
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in ("true", "1", "yes", "compliant"):
        return True
    if s in ("false", "0", "no", "non-compliant"):
        return False
    return None


def check_case_correctness(case: Dict[str, Any], result: Optional[Dict[str, Any]]) -> Tuple[bool, str]:
    """Evaluates whether the agent result matches expected values, compliance, unit, and source doc."""
    if not result:
        return False, "No response or result returned by agent"

    # 1. Check numeric value if expected
    if "expected_value" in case and case["expected_value"] is not None:
        expected_val = float(case["expected_value"])
        tolerance = float(case.get("tolerance", 0.0))
        actual_val = result.get("value")

        if actual_val is None:
            return False, f"Missing value (expected {expected_val})"

        try:
            actual_float = float(actual_val)
            diff = abs(actual_float - expected_val)
            effective_tol = max(tolerance, 1e-4)
            if diff > effective_tol:
                return False, f"Value mismatch: got {actual_float}, expected {expected_val} (diff: {diff:.4f} > tol: {tolerance})"
        except (ValueError, TypeError):
            return False, f"Non-numeric value returned: {actual_val}"

    # 2. Check compliance status if expected (safely parse strings "true"/"false")
    if "expected_compliant" in case and case["expected_compliant"] is not None:
        expected_comp = _parse_bool(case["expected_compliant"])
        actual_comp = _parse_bool(result.get("compliant"))

        if actual_comp is None:
            return False, f"Missing compliance status (expected {expected_comp})"

        if actual_comp != expected_comp:
            return False, f"Compliance mismatch: got {actual_comp}, expected {expected_comp}"

    # 3. Check unit with normalization if expected
    if "unit" in case and case["unit"]:
        expected_unit = _normalize_unit(case["unit"])
        actual_unit = _normalize_unit(result.get("unit"))
        if expected_unit and actual_unit and expected_unit != actual_unit:
            return False, f"Unit mismatch: got '{result.get('unit')}', expected '{case['unit']}'"

    # 4. Check source_doc if expected_source_docs (list) or expected_source_doc (str) is specified
    if "expected_source_docs" in case and case["expected_source_docs"]:
        allowed = [Path(d).name.lower() for d in case["expected_source_docs"]]
        act_doc = Path(str(result.get("source_doc", ""))).name.lower()
        if not any(exp in act_doc for exp in allowed):
            return False, f"Source doc mismatch: got '{result.get('source_doc')}', expected one of {case['expected_source_docs']}"
    elif "expected_source_doc" in case and case["expected_source_doc"]:
        exp_doc = Path(case["expected_source_doc"]).name.lower()
        act_doc = Path(str(result.get("source_doc", ""))).name.lower()
        if exp_doc not in act_doc:
            return False, f"Source doc mismatch: got '{result.get('source_doc')}', expected '{case['expected_source_doc']}'"

    return True, "Correct"


def run_evaluation_suite(
    cases: List[Dict[str, Any]],
    use_gate: bool,
    agent: SpecAuditorAgent,
    delay_between_tasks: float = 1.0,
) -> List[Dict[str, Any]]:
    """Runs the agent across all test cases with or without the gate."""
    mode_label = "WITH CODE-GATE" if use_gate else "WITHOUT CODE-GATE"
    print(f"\n{'='*70}")
    print(f" STARTING RUN: {mode_label} (use_gate={use_gate})")
    print(f"{'='*70}")

    run_results: List[Dict[str, Any]] = []

    for idx, case in enumerate(cases, start=1):
        case_id = case.get("id", f"TASK-{idx:02d}")
        category = case.get("category", "")
        question = case.get("question", "")

        print(f"\n[{idx}/{len(cases)}] Executing {case_id} ({category})...")
        print(f"  Q: {question[:90]}...")

        start_time = time.perf_counter()
        try:
            audit_output = agent.audit(question)
            elapsed = audit_output.get("execution_time", round(time.perf_counter() - start_time, 3))
            result_dict = audit_output.get("result")
            called_tools = audit_output.get("called_tools", [])
            tokens = audit_output.get("tokens_used", 0)
            token_usage = audit_output.get("token_usage", {})
            gate_triggered = audit_output.get("gate_triggered", False)
            gate_status = audit_output.get("gate_status", {})
            model_used = audit_output.get("model_used", agent.model_name)

            is_correct, reason = check_case_correctness(case, result_dict)
            if use_gate:
                gate_passed = bool(audit_output.get("gate_passed", False))
                if not gate_passed:
                    if is_correct:
                        reason = "Rejected: Gate failed (gate_passed is False)"
                    is_correct = False

            status_str = "PASSED" if is_correct else "FAILED"
            print(f"  Status: [{status_str}] in {elapsed:.2f}s | Tokens: {tokens} | Model: {model_used}")
            if result_dict:
                print(f"  Result: value={result_dict.get('value')}, compliant={result_dict.get('compliant')}, doc={result_dict.get('source_doc')}:p{result_dict.get('page_number')}")
            print(f"  Evaluation: {reason}")
            if gate_triggered:
                print(f"  Gate: Triggered correction (attempts: {gate_status.get('correction_attempts')})")

            run_results.append({
                "case_id": case_id,
                "category": category,
                "question": question,
                "expected_value": case.get("expected_value"),
                "expected_compliant": case.get("expected_compliant"),
                "tolerance": case.get("tolerance", 0.0),
                "is_correct": is_correct,
                "reason": reason,
                "result": result_dict,
                "called_tools": called_tools,
                "gate_triggered": gate_triggered,
                "gate_status": gate_status,
                "execution_time": elapsed,
                "tokens_used": tokens,
                "token_usage": token_usage,
                "model_used": model_used,
            })

        except Exception as exc:
            elapsed = round(time.perf_counter() - start_time, 3)
            print(f"  Status: [ERROR] in {elapsed:.2f}s - {type(exc).__name__}: {exc}")
            run_results.append({
                "case_id": case_id,
                "category": category,
                "question": question,
                "expected_value": case.get("expected_value"),
                "expected_compliant": case.get("expected_compliant"),
                "tolerance": case.get("tolerance", 0.0),
                "is_correct": False,
                "reason": f"Execution error: {type(exc).__name__}: {exc}",
                "result": None,
                "called_tools": [],
                "gate_triggered": False,
                "gate_status": {},
                "execution_time": elapsed,
                "tokens_used": 0,
                "token_usage": {},
                "model_used": agent.model_name,
            })

        # Sleep between tasks to respect free tier RPM limits
        if idx < len(cases):
            print(f"  Sleeping {delay_between_tasks}s to respect API rate limits...")
            time.sleep(delay_between_tasks)

    return run_results


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate SpecAuditorAgent on industrial audit cases.")
    parser.add_argument(
        "--docs-dir",
        type=str,
        default=os.getenv("DOCS_DIR", "data/docs"),
        help="Directory containing documentation files (default: data/docs or DOCS_DIR env)",
    )
    parser.add_argument(
        "--cases",
        type=str,
        default=os.getenv("EVAL_CASES_PATH", "data/eval_cases.json"),
        help="Path to evaluation cases JSON file (default: data/eval_cases.json or EVAL_CASES_PATH env)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=float(os.getenv("EVAL_DELAY_SECONDS", "1.0")),
        help="Delay between tasks in seconds (default: 1.0 or EVAL_DELAY_SECONDS env)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=os.getenv("EVAL_RESULTS_PATH", "eval_results.json"),
        help="Path to save evaluation results JSON (default: eval_results.json or EVAL_RESULTS_PATH env)",
    )
    args = parser.parse_args()

    docs_dir = Path(args.docs_dir)
    if not docs_dir.is_dir():
        docs_dir = PROJECT_ROOT / args.docs_dir
    if not docs_dir.is_dir():
        print(f"Error: Documents directory not found at {docs_dir}")
        sys.exit(1)

    os.environ["DOCS_DIR"] = str(docs_dir.resolve())

    cases_file = Path(args.cases)
    if not cases_file.is_file():
        cases_file = PROJECT_ROOT / args.cases

    if not cases_file.is_file():
        print(f"Error: Cases file not found at {cases_file}")
        sys.exit(1)

    eval_delay = args.delay

    with cases_file.open("r", encoding="utf-8") as f:
        cases: List[Dict[str, Any]] = json.load(f)

    print(f"Loaded {len(cases)} audit cases from {cases_file.name} (docs_dir: {docs_dir.name}, delay: {eval_delay}s).")

    # Run 1: Without Code-Gate
    agent_no_gate = SpecAuditorAgent(use_gate=False, docs_dir=str(docs_dir.resolve()))
    print(f"Agent Model Config from .env: Primary='{agent_no_gate.model_name}', Fallbacks={agent_no_gate.fallback_models}, max_steps={agent_no_gate.max_steps}")
    results_no_gate = run_evaluation_suite(cases, use_gate=False, agent=agent_no_gate, delay_between_tasks=eval_delay)

    # Cooldown between suites
    print("\nWaiting 5 seconds before starting Code-Gated run...")
    time.sleep(5.0)

    # Run 2: With Code-Gate
    agent_with_gate = SpecAuditorAgent(use_gate=True, docs_dir=str(docs_dir.resolve()))
    results_with_gate = run_evaluation_suite(cases, use_gate=True, agent=agent_with_gate, delay_between_tasks=eval_delay)

    # Aggregate Statistics
    total_cases = len(cases)
    correct_no_gate = sum(1 for r in results_no_gate if r["is_correct"])
    correct_with_gate = sum(1 for r in results_with_gate if r["is_correct"])

    acc_no_gate = (correct_no_gate / total_cases) * 100.0 if total_cases else 0.0
    acc_with_gate = (correct_with_gate / total_cases) * 100.0 if total_cases else 0.0

    time_no_gate = [r["execution_time"] for r in results_no_gate]
    time_with_gate = [r["execution_time"] for r in results_with_gate]
    avg_time_no_gate = sum(time_no_gate) / len(time_no_gate) if time_no_gate else 0.0
    avg_time_with_gate = sum(time_with_gate) / len(time_with_gate) if time_with_gate else 0.0

    tokens_no_gate = sum(r["tokens_used"] for r in results_no_gate)
    tokens_with_gate = sum(r["tokens_used"] for r in results_with_gate)

    # Identify cases fixed by the gate
    fixed_cases = []
    for r_no, r_with in zip(results_no_gate, results_with_gate):
        if (not r_no["is_correct"]) and r_with["is_correct"] and r_with.get("gate_triggered"):
            fixed_cases.append(r_no["case_id"])

    # Print Comparison Table
    print("\n" + "=" * 80)
    print("                    EVALUATION SUMMARY & COMPARISON TABLE")
    print("=" * 80)
    print(f"{'Metric':<34} | {'Without Code-Gate':<20} | {'With Code-Gate':<20}")
    print("-" * 80)
    print(f"{'Accuracy (%)':<34} | {f'{acc_no_gate:.1f}% ({correct_no_gate}/{total_cases})':<20} | {f'{acc_with_gate:.1f}% ({correct_with_gate}/{total_cases})':<20}")
    print(f"{'Tasks Correct':<34} | {f'{correct_no_gate} / {total_cases}':<20} | {f'{correct_with_gate} / {total_cases}':<20}")
    print(f"{'Tasks Fixed by Code-Gate':<34} | {'-':<20} | {f'{len(fixed_cases)} tasks':<20}")
    if fixed_cases:
        print(f"  -> Fixed Tasks: {', '.join(fixed_cases)}")
    print(f"{'Average Execution Time':<34} | {f'{avg_time_no_gate:.2f} s':<20} | {f'{avg_time_with_gate:.2f} s':<20}")
    print(f"{'Total Tokens Consumed':<34} | {f'{tokens_no_gate:,}':<20} | {f'{tokens_with_gate:,}':<20}")
    print("=" * 80)

    # Detailed Task-by-Task Table
    print("\nDETAILED TASK BREAKDOWN:")
    print(f"{'Task ID':<9} | {'Category':<24} | {'Without Gate':<14} | {'With Gate':<14} | {'Gate Action'}")
    print("-" * 80)
    for r_no, r_with in zip(results_no_gate, results_with_gate):
        status_no = "PASS" if r_no["is_correct"] else "FAIL"
        status_with = "PASS" if r_with["is_correct"] else "FAIL"
        gate_action = "Intervened & Corrected" if r_with.get("gate_triggered") else ("Passed Directly" if r_with["is_correct"] else "Failed")
        print(f"{r_no['case_id']:<9} | {r_no['category'][:24]:<24} | {status_no:<14} | {status_with:<14} | {gate_action}")
    print("-" * 80)

    # Save detailed output to eval_results.json
    output_data = {
        "summary": {
            "without_gate": {
                "accuracy_percent": round(acc_no_gate, 2),
                "correct_count": correct_no_gate,
                "total_cases": total_cases,
                "avg_execution_time_seconds": round(avg_time_no_gate, 2),
                "total_tokens_consumed": tokens_no_gate,
            },
            "with_gate": {
                "accuracy_percent": round(acc_with_gate, 2),
                "correct_count": correct_with_gate,
                "total_cases": total_cases,
                "fixed_by_gate_count": len(fixed_cases),
                "fixed_cases": fixed_cases,
                "avg_execution_time_seconds": round(avg_time_with_gate, 2),
                "total_tokens_consumed": tokens_with_gate,
            },
        },
        "cases": [
            {
                "case_id": r_no["case_id"],
                "category": r_no["category"],
                "question": r_no["question"],
                "expected_value": r_no["expected_value"],
                "expected_compliant": r_no["expected_compliant"],
                "without_gate": r_no,
                "with_gate": r_with,
            }
            for r_no, r_with in zip(results_no_gate, results_with_gate)
        ],
    }

    results_file = Path(args.output)
    if not results_file.is_absolute():
        results_file = PROJECT_ROOT / args.output

    with results_file.open("w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False)

    print(f"\nDetailed evaluation log saved to: {results_file.resolve()}\n")


if __name__ == "__main__":
    main()
