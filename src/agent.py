"""Agent module implementing the SpecAuditorAgent for industrial audits.

Uses the official google-genai SDK, coordinates tools via an explicit while loop (capped at 12 steps per GEMINI.md Rule 4),
and incorporates code-gated validation with automatic self-correction.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception as exc:
    logger.debug("Skipping python-dotenv initialization: %s", exc)

try:
    from google import genai
    from google.genai import types
except (ImportError, Exception):
    genai = None  # type: ignore

    class _FallbackPart:
        def __init__(self, text: Optional[str] = None, function_response: Optional[Dict[str, Any]] = None) -> None:
            self.text = text
            self.function_response = function_response

        @classmethod
        def from_text(cls, text: str) -> _FallbackPart:
            return cls(text=text)

        @classmethod
        def from_function_response(cls, name: str, response: Dict[str, Any]) -> _FallbackPart:
            return cls(function_response={"name": name, "response": response})

        @classmethod
        def from_function_call(cls, name: str, args: Dict[str, Any]) -> _FallbackPart:
            part = cls()
            from unittest.mock import MagicMock
            part.function_call = MagicMock(name=name, args=args)
            return part

    class _FallbackContent:
        def __init__(self, role: str, parts: List[Any]) -> None:
            self.role = role
            self.parts = parts

    class _FallbackAutomaticFunctionCallingConfig:
        def __init__(self, disable: bool = False, **kwargs: Any) -> None:
            self.disable = disable
            for k, v in kwargs.items():
                setattr(self, k, v)

    class _FallbackGenerateContentConfig:
        def __init__(self, **kwargs: Any) -> None:
            for k, v in kwargs.items():
                setattr(self, k, v)

    class _FallbackTypes:
        Part = _FallbackPart
        Content = _FallbackContent
        GenerateContentConfig = _FallbackGenerateContentConfig
        AutomaticFunctionCallingConfig = _FallbackAutomaticFunctionCallingConfig

    types = _FallbackTypes()  # type: ignore

from src.rate_limiter import RateLimiter
from src.tools import list_documents, python_calculator, read_csv, read_excel_bom, search_pdf
from src.validator import AuditResponse, validate_audit

SYSTEM_INSTRUCTION = """You are an Industrial Specification & BOM Auditor agent.
Your mission is to perform strict, deterministic engineering audits of industrial datasheets,
errata, electrical standards, and BOM CSV/Excel files.

CRITICAL ENGINEERING RULES:
1. ZERO MENTAL MATH: You must NEVER calculate numbers or formulas mentally in text.
   Every single arithmetic operation, derating factor, formula evaluation, or sum MUST
   be executed using the `python_calculator` tool.
2. REVISION AWARENESS: Always inspect available files via `list_documents` first to detect
   [SUPERSEDING REVISION] flags. Whenever a base specification document (Rev 1 / Datasheet)
   is consulted, any superseding revision or errata in the repository must also be checked
   before concluding.
3. CITATION REQUIREMENTS: Always cite the exact source document filename (found in the document repository)
   and the specific 1-indexed page number (>= 1).
4. FINAL OUTPUT FORMAT: When you have concluded your inspection and calculations, output your final answer
   strictly as a JSON object matching this schema:
   {
     "value": <float or null>,
     "compliant": <true or false or null>,
     "unit": "<string unit of measure, e.g. 'A', 'mm2', 'W', '%', 'EUR', or ''>",
     "source_doc": "<exact filename of source document>",
     "page_number": <1-indexed integer page number>,
     "reasoning": "<concise step-by-step technical explanation with formulas and tool results>"
   }
"""


def _load_env_config() -> Dict[str, Any]:
    """Retrieves all agent and runtime configuration strictly from environment and .env file."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env_vars: Dict[str, str] = {}

    if env_path.is_file():
        try:
            with env_path.open("r", encoding="utf-8") as f:
                for line in f:
                    stripped = line.strip()
                    if stripped and not stripped.startswith("#") and "=" in stripped:
                        k, v = stripped.split("=", 1)
                        env_vars[k.strip()] = v.strip().strip("'\"")
        except OSError as exc:
            logger.warning("Failed to read .env file '%s': %s", env_path, exc)

    api_key = os.getenv("GEMINI_API_KEY", env_vars.get("GEMINI_API_KEY", "")).strip()
    if api_key:
        os.environ["GEMINI_API_KEY"] = api_key

    model_name = os.getenv("MODEL_NAME", env_vars.get("MODEL_NAME", "")).strip()
    if model_name:
        os.environ["MODEL_NAME"] = model_name

    # Parse fallback models list from FALLBACK_MODELS or FALLBACK_MODEL in .env
    raw_fallbacks = os.getenv(
        "FALLBACK_MODELS",
        env_vars.get("FALLBACK_MODELS", os.getenv("FALLBACK_MODEL", env_vars.get("FALLBACK_MODEL", ""))),
    ).strip()

    fallback_models: List[str] = []
    if raw_fallbacks:
        for item in raw_fallbacks.split(","):
            cleaned = item.strip().strip("'\"")
            if cleaned and cleaned not in fallback_models:
                fallback_models.append(cleaned)

    # Max while loop steps (default: 12 per GEMINI.md Rule 4)
    max_steps_raw = os.getenv("MAX_STEPS", env_vars.get("MAX_STEPS", "12")).strip()
    try:
        max_steps = int(max_steps_raw)
    except ValueError:
        max_steps = 12

    # Rate Limiter (default: 15.0 RPM for Gemini API Free Tier)
    rate_limit_rpm_raw = os.getenv("RATE_LIMIT_RPM", env_vars.get("RATE_LIMIT_RPM", "15.0")).strip()
    try:
        rate_limit_rpm = float(rate_limit_rpm_raw)
    except ValueError:
        rate_limit_rpm = 15.0

    # API Request Timeout in seconds (prevents hanging indefinitely on stalled connections)
    timeout_raw = os.getenv("API_TIMEOUT_SECONDS", env_vars.get("API_TIMEOUT_SECONDS", "60.0")).strip()
    try:
        api_timeout_seconds = float(timeout_raw)
    except ValueError:
        api_timeout_seconds = 60.0

    # Max gate self-correction retries (default: 2)
    max_gate_retries_raw = os.getenv("MAX_GATE_RETRIES", env_vars.get("MAX_GATE_RETRIES", "2")).strip()
    try:
        max_gate_retries = int(max_gate_retries_raw)
    except ValueError:
        max_gate_retries = 2

    # Default gate enablement (default: True)
    use_gate_raw = os.getenv("USE_GATE", env_vars.get("USE_GATE", "true")).strip().lower()
    use_gate = use_gate_raw in ("true", "1", "yes")

    # Documents directory (default: 'data/docs')
    docs_dir = os.getenv("DOCS_DIR", env_vars.get("DOCS_DIR", "data/docs")).strip()

    # API Retry configuration
    retry_attempts_raw = os.getenv("API_RETRY_ATTEMPTS", env_vars.get("API_RETRY_ATTEMPTS", "4")).strip()
    try:
        api_retry_attempts = int(retry_attempts_raw)
    except ValueError:
        api_retry_attempts = 4

    retry_base_delay_raw = os.getenv("API_RETRY_BASE_DELAY", env_vars.get("API_RETRY_BASE_DELAY", "5.0")).strip()
    try:
        api_retry_base_delay = float(retry_base_delay_raw)
    except ValueError:
        api_retry_base_delay = 5.0

    # Build exponential backoff tuple: e.g. base=5, attempts=4 -> (5.0, 10.0, 20.0, 40.0)
    retry_delays = tuple(api_retry_base_delay * (2 ** i) for i in range(api_retry_attempts))

    return {
        "api_key": api_key,
        "model_name": model_name,
        "fallback_models": fallback_models,
        "max_steps": max_steps,
        "rate_limit_rpm": rate_limit_rpm,
        "api_timeout_seconds": api_timeout_seconds,
        "max_gate_retries": max_gate_retries,
        "use_gate": use_gate,
        "docs_dir": docs_dir,
        "api_retry_attempts": api_retry_attempts,
        "api_retry_base_delay": api_retry_base_delay,
        "retry_delays": retry_delays,
    }


class SpecAuditorAgent:
    """Industrial Specification & BOM Auditor Agent using official google-genai SDK.

    Executes an explicit while loop handling tool calls and enforces
    code-gated validation with automatic self-correction attempts.
    All runtime limits, document paths, and model identifiers are loaded strictly from .env.
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        fallback_models: Optional[List[str]] = None,
        use_gate: Optional[bool] = None,
        client: Optional[Any] = None,
        retry_delays: Optional[tuple[float, ...]] = None,
        docs_dir: Optional[str] = None,
        max_steps: Optional[int] = None,
        max_gate_retries: Optional[int] = None,
        rate_limiter: Optional[RateLimiter] = None,
        api_timeout_seconds: Optional[float] = None,
    ) -> None:
        """Initializes the SpecAuditorAgent.

        Args:
            model_name: Primary Gemini model. If None, loaded from MODEL_NAME in .env.
            fallback_models: List of fallback models on high demand. If None, loaded from FALLBACK_MODELS in .env.
            use_gate: Whether to enforce deterministic code-gated validation (defaults to USE_GATE in .env).
            client: Optional pre-configured genai.Client instance (useful for testing).
            retry_delays: Exponential backoff delays in seconds (defaults to API_RETRY_BASE_DELAY in .env).
            docs_dir: Target documents directory for verification (defaults to DOCS_DIR in .env).
            max_steps: Maximum reasoning and tool execution steps (defaults to MAX_STEPS in .env).
            max_gate_retries: Maximum self-correction retries (defaults to MAX_GATE_RETRIES in .env).
            rate_limiter: Optional RateLimiter instance enforcing RPM constraints.
        """
        cfg = _load_env_config()

        # Primary model strictly from .env unless explicitly passed
        self.model_name = model_name or cfg["model_name"]
        if not self.model_name:
            raise ValueError("MODEL_NAME must be defined in .env file.")

        # Fallback models strictly from .env unless explicitly passed
        self.fallback_models = fallback_models if fallback_models is not None else cfg["fallback_models"]

        self.use_gate = use_gate if use_gate is not None else cfg["use_gate"]
        self.retry_delays = retry_delays if retry_delays is not None else cfg["retry_delays"]
        self.docs_dir = docs_dir or cfg["docs_dir"]
        if self.docs_dir:
            os.environ["DOCS_DIR"] = self.docs_dir
        self.max_steps = max_steps if max_steps is not None else cfg["max_steps"]
        self.max_gate_retries = max_gate_retries if max_gate_retries is not None else cfg["max_gate_retries"]
        self.api_timeout_seconds = api_timeout_seconds if api_timeout_seconds is not None else cfg["api_timeout_seconds"]

        api_key = cfg["api_key"]
        self.api_key = api_key

        if rate_limiter is not None:
            self.rate_limiter = rate_limiter
        elif client is not None:
            # Offline mock clients in unit tests bypass rate limiting
            self.rate_limiter = RateLimiter(rpm=0.0, enabled=False)
        else:
            self.rate_limiter = RateLimiter(rpm=cfg["rate_limit_rpm"])

        if client is not None:
            self.client = client
        else:
            if genai is None:
                raise ImportError(
                    "The official 'google-genai' SDK is not installed. "
                    "Install it via 'pip install google-genai'."
                )
            if not api_key:
                raise ValueError("GEMINI_API_KEY not found in environment or .env file.")
            # In google-genai types.HttpOptions, timeout is in milliseconds (e.g. 60.0s -> 60000ms),
            # but httpx client requires timeout in seconds via client_args.
            timeout_sec = float(self.api_timeout_seconds)
            timeout_ms = int(timeout_sec * 1000.0) if timeout_sec < 1000.0 else int(timeout_sec)
            http_opts = (
                types.HttpOptions(timeout=timeout_ms, client_args={"timeout": timeout_sec})
                if hasattr(types, "HttpOptions")
                else None
            )
            if http_opts is not None:
                self.client = genai.Client(api_key=api_key, http_options=http_opts)
            else:
                self.client = genai.Client(api_key=api_key)

        self.tools: List[Callable[..., str]] = [
            list_documents,
            search_pdf,
            read_csv,
            read_excel_bom,
            python_calculator,
        ]
        self.tool_map: Dict[str, Callable[..., str]] = {
            "list_documents": list_documents,
            "search_pdf": search_pdf,
            "read_csv": read_csv,
            "read_excel_bom": read_excel_bom,
            "python_calculator": python_calculator,
        }

    def _is_transient_error(self, exc: Exception) -> bool:
        """Determines if an API error is transient (429, 503, 504, 408, or network timeout)."""
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        if code in (429, 503, 504, 408):
            return True
        status = str(getattr(exc, "status", "")).upper()
        if status in ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE_EXCEEDED"):
            return True
        exc_str = str(exc).upper()
        return any(
            keyword in exc_str
            for keyword in (
                "429",
                "503",
                "504",
                "408",
                "RESOURCE_EXHAUSTED",
                "UNAVAILABLE",
                "OVERLOADED",
                "TIMEOUT",
                "TIMED OUT",
                "DEADLINE_EXCEEDED",
                "ETIMEDOUT",
            )
        )

    def _sanitize_error(self, exc: Exception) -> Exception:
        """Sanitizes sensitive API keys and secrets from exceptions to prevent data leaks."""
        if not getattr(self, "api_key", None) or len(self.api_key) < 8:
            return exc
        msg = str(exc).replace(self.api_key, "[REDACTED_API_KEY]")
        try:
            return type(exc)(msg)
        except Exception:
            return RuntimeError(msg)

    def _generate_content_with_retry(
        self,
        contents: List[Any],
        config: Any,
    ) -> tuple[Any, str]:
        """Calls generate_content using only models configured in .env with backoff and fallback."""
        # Models chain is composed strictly from .env: primary model followed by configured fallback models
        models_to_try: List[str] = [self.model_name]
        for m in self.fallback_models:
            if m and m not in models_to_try:
                models_to_try.append(m)

        last_error: Optional[Exception] = None

        for model_idx, model in enumerate(models_to_try):
            has_next_model = (model_idx < len(models_to_try) - 1)
            attempts = len(self.retry_delays)

            for attempt in range(attempts + 1):
                try:
                    # Enforce configured RPM rate limiting before every Gemini API call
                    self.rate_limiter.acquire()
                    response = self.client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=config,
                    )
                    return response, model
                except Exception as exc:
                    last_error = exc

                    # If model returns 404 (e.g. preview model not available) and another .env model exists, try next
                    exc_str = str(exc).upper()
                    if ("404" in exc_str or "NOT_FOUND" in exc_str) and has_next_model:
                        break

                    if not self._is_transient_error(exc):
                        if has_next_model:
                            break
                        raise self._sanitize_error(exc)

                    if attempt < attempts:
                        delay = self.retry_delays[attempt]
                        self.rate_limiter.record_rate_limit(backoff_seconds=delay)
                        time.sleep(delay)
                    else:
                        break

        if last_error is not None:
            raise self._sanitize_error(last_error)
        raise RuntimeError("Failed to generate content: unknown error.")

    def _parse_response(self, text: str) -> AuditResponse:
        """Parses model text response into an AuditResponse instance."""
        raw_text = text.strip()
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw_text, re.DOTALL)
        if json_match:
            candidate_json = json_match.group(1)
        else:
            start = raw_text.find("{")
            end = raw_text.rfind("}")
            if start != -1 and end != -1 and end > start:
                candidate_json = raw_text[start : end + 1]
            else:
                candidate_json = raw_text

        data = json.loads(candidate_json)

        # Normalize value to float | None
        val = data.get("value")
        if val is not None:
            if isinstance(val, (int, float)):
                data["value"] = float(val)
            elif isinstance(val, str):
                try:
                    data["value"] = float(val.strip())
                except ValueError:
                    num_match = re.search(r"[-+]?\d*\.?\d+", val)
                    data["value"] = float(num_match.group(0)) if num_match else None
            else:
                data["value"] = None

        # Normalize compliant to bool | None
        comp = data.get("compliant")
        if isinstance(comp, str):
            comp_lower = comp.strip().lower()
            if comp_lower in ("true", "1", "yes"):
                data["compliant"] = True
            elif comp_lower in ("false", "0", "no"):
                data["compliant"] = False
            else:
                data["compliant"] = None

        # Normalize page_number to int
        pg = data.get("page_number")
        if pg is not None:
            try:
                data["page_number"] = int(pg)
            except (ValueError, TypeError):
                data["page_number"] = 0

        return AuditResponse(**data)

    def _record_token_usage(self, response: Any, token_usage: Dict[str, int]) -> None:
        """Accumulates token counts from model response usage metadata."""
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            token_usage["prompt_tokens"] += (
                getattr(response.usage_metadata, "prompt_token_count", 0) or 0
            )
            token_usage["candidates_tokens"] += (
                getattr(response.usage_metadata, "candidates_token_count", 0) or 0
            )
            token_usage["total_tokens"] += (
                getattr(response.usage_metadata, "total_token_count", 0) or 0
            )

    def _dispatch_function_calls(
        self,
        function_calls: List[Any],
        called_tools: List[Dict[str, Any]],
    ) -> List[Any]:
        """Executes requested tool calls deterministically and records execution telemetry."""
        tool_response_parts: List[Any] = []
        for call in function_calls:
            call_name = getattr(call, "name", "")
            call_args = dict(getattr(call, "args", {}) or {})

            # Execute deterministic tool
            func = self.tool_map.get(call_name)
            if func:
                try:
                    output_str = func(**call_args)
                except Exception as exc:
                    output_str = f"Error executing '{call_name}': {type(exc).__name__}: {exc}"
            else:
                output_str = f"Error: Tool '{call_name}' not found."

            out_str_clean = str(output_str).strip()
            is_success = not (
                out_str_clean.startswith("Error")
                or out_str_clean.startswith("Syntax Error")
                or out_str_clean.startswith("Runtime Error")
            )

            # Log tool call AFTER execution with output and success flag
            called_tools.append({
                "name": call_name,
                "tool": call_name,
                "args": call_args,
                "output": output_str,
                "success": is_success,
            })

            tool_response_parts.append(
                types.Part.from_function_response(
                    name=call_name,
                    response={"result": str(output_str)},
                )
            )
        return tool_response_parts

    def _validate_response_with_gate(
        self,
        audit_response: AuditResponse,
        question: str,
        called_tools: List[Dict[str, Any]],
    ) -> tuple[bool, str]:
        """Validates AuditResponse against deterministic code-gated engineering rules."""
        if not self.use_gate:
            return True, ""
        return validate_audit(audit_response, question, called_tools, docs_dir=self.docs_dir)

    def _perform_emergency_synthesis(
        self,
        contents: List[Any],
        config: Any,
        question: str,
        called_tools: List[Dict[str, Any]],
        token_usage: Dict[str, int],
    ) -> tuple[Optional[AuditResponse], bool, bool, str, Dict[str, Any]]:
        """Handles emergency synthesis when the while loop reaches max_steps."""
        gate_status_extra: Dict[str, Any] = {}
        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text="Step limit reached. Please synthesize all gathered data and output your final response strictly as a JSON object matching the AuditResponse schema."
                    )
                ],
            )
        )
        final_resp: Optional[AuditResponse] = None
        gate_passed = False
        gate_triggered = False
        last_used_model = self.model_name

        try:
            resp, last_used_model = self._generate_content_with_retry(
                contents=contents,
                config=config,
            )
            self._record_token_usage(resp, token_usage)
            raw_text = getattr(resp, "text", "") or ""
            final_resp = self._parse_response(raw_text)
        except Exception as exc:
            gate_status_extra["emergency_synthesis_error"] = f"{type(exc).__name__}: {exc}"

        if final_resp is not None:
            if self.use_gate:
                is_valid, validation_err = self._validate_response_with_gate(final_resp, question, called_tools)
                if is_valid:
                    gate_passed = True
                else:
                    gate_triggered = True
                    gate_passed = False
                    gate_status_extra["emergency_validation_error"] = validation_err
            else:
                gate_passed = True

        return final_resp, gate_passed, gate_triggered, last_used_model, gate_status_extra

    def audit(
        self,
        question: str,
        max_steps: Optional[int] = None,
        max_retries: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Runs the audit agent on the given question with explicit tool loop and gate.

        Args:
            question: Engineering audit question or task description.
            max_steps: Maximum loop steps (defaults to MAX_STEPS from .env).
            max_retries: Maximum gate self-correction retries (defaults to MAX_GATE_RETRIES from .env).

        Returns:
            Dictionary containing:
                - 'result': dictionary dump of AuditResponse
                - 'response': AuditResponse object
                - 'gate_triggered': whether validation gate had to intervene
                - 'gate_passed': whether the response ultimately passed validation
                - 'gate_status': detailed gate execution information
                - 'called_tools': history of all logged tool calls
                - 'execution_time': total runtime in seconds
                - 'tokens_used': total token count
                - 'token_usage': dictionary of token breakdown
        """
        start_time = time.perf_counter()
        called_tools: List[Dict[str, Any]] = []
        token_usage: Dict[str, int] = {
            "prompt_tokens": 0,
            "candidates_tokens": 0,
            "total_tokens": 0,
        }

        gate_triggered = False
        gate_passed = False
        gate_attempts = 0
        gate_status_extra: Dict[str, Any] = {}
        effective_max_corrections = max_retries if max_retries is not None else self.max_gate_retries
        effective_max_steps = max_steps if max_steps is not None else self.max_steps

        # Initialize conversation contents
        contents: List[Any] = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=question)],
            )
        ]

        step = 0
        final_audit_response: Optional[AuditResponse] = None
        last_used_model = self.model_name

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=self.tools,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.0,
        )

        while step < effective_max_steps:
            step += 1

            response, last_used_model = self._generate_content_with_retry(
                contents=contents,
                config=config,
            )

            # Accumulate token metrics
            self._record_token_usage(response, token_usage)

            # Case A: Model requested tool/function calls
            if hasattr(response, "function_calls") and response.function_calls:
                if response.candidates and response.candidates[0].content:
                    contents.append(response.candidates[0].content)

                tool_response_parts = self._dispatch_function_calls(response.function_calls, called_tools)

                contents.append(
                    types.Content(
                        role="user",
                        parts=tool_response_parts,
                    )
                )
                continue

            # Case B: Model returned text (no function calls)
            raw_text = getattr(response, "text", "") or ""
            if response.candidates and response.candidates[0].content:
                contents.append(response.candidates[0].content)

            # Parse model text into AuditResponse
            try:
                final_audit_response = self._parse_response(raw_text)
            except Exception as parse_exc:
                if self.use_gate and gate_attempts < effective_max_corrections:
                    gate_attempts += 1
                    gate_triggered = True
                    gate_passed = False
                    contents.append(
                        types.Content(
                            role="user",
                            parts=[
                                types.Part.from_text(
                                    text=(
                                        f"CODE-GATED VALIDATION ERROR: Failed to parse your response as JSON matching AuditResponse.\n"
                                        f"Error: {parse_exc}\n"
                                        "Please provide your final answer strictly as a valid JSON object matching the AuditResponse schema."
                                    )
                                )
                            ],
                        )
                    )
                    continue
                else:
                    final_audit_response = AuditResponse(reasoning=raw_text)
                    gate_passed = False
                    break

            # If gate is enabled, validate against engineering rules
            if self.use_gate:
                is_valid, validation_err = self._validate_response_with_gate(
                    final_audit_response, question, called_tools
                )
                if is_valid:
                    gate_passed = True
                    break
                else:
                    gate_triggered = True
                    gate_passed = False
                    if gate_attempts < effective_max_corrections:
                        gate_attempts += 1
                        contents.append(
                            types.Content(
                                role="user",
                                parts=[
                                    types.Part.from_text(
                                        text=(
                                            f"VALIDATION GATE REJECTION:\n{validation_err}\n\n"
                                            "You must fix this issue. Call the necessary tools (e.g. 'python_calculator' "
                                            "to calculate formulas, or 'search_pdf' on superseding files), then output your "
                                            "updated final JSON response."
                                        )
                                    )
                                ],
                            )
                        )
                        continue
                    else:
                        break
            else:
                gate_passed = True
                break

        if final_audit_response is None:
            # Step limit reached while calling tools; execute emergency synthesis
            (
                final_audit_response,
                gate_passed,
                gate_triggered,
                last_used_model,
                emerg_extra,
            ) = self._perform_emergency_synthesis(
                contents=contents,
                config=config,
                question=question,
                called_tools=called_tools,
                token_usage=token_usage,
            )
            gate_status_extra.update(emerg_extra)

        execution_time = time.perf_counter() - start_time
        result_dict = final_audit_response.model_dump() if final_audit_response else None

        return {
            "result": result_dict,
            "response": final_audit_response,
            "model_used": last_used_model,
            "gate_triggered": gate_triggered,
            "gate_passed": gate_passed,
            "gate_status": {
                "use_gate": self.use_gate,
                "triggered": gate_triggered,
                "passed": gate_passed,
                "correction_attempts": gate_attempts,
                **gate_status_extra,
            },
            "called_tools": called_tools,
            "execution_time": round(execution_time, 3),
            "tokens_used": token_usage["total_tokens"],
            "token_usage": token_usage,
        }

    def run(self, question: str) -> Dict[str, Any]:
        """Alias for audit(question)."""
        return self.audit(question)

    def __call__(self, question: str) -> Dict[str, Any]:
        """Enables calling agent instance directly: agent(question)."""
        return self.audit(question)
