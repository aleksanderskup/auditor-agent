"""Unit tests for SpecAuditorAgent in src/agent.py using mock genai.Client.

All tests run completely offline and verify tool execution logging, gate self-correction,
and emergency step-limit synthesis.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock
import fitz
import pytest

try:
    from google.genai import types
except (ImportError, Exception):
    from src.agent import types
from src.agent import SpecAuditorAgent


@pytest.fixture
def dummy_agent_docs(tmp_path: Path) -> Path:
    """Creates a dummy specification PDF inside tmp_path for verifiable citations."""
    doc_path = tmp_path / "Motor_Spec.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Line 1: Industrial Motor Specification")
    page.insert_text((50, 70), "Line 2: Motor 1: 10 kW | Motor 2: 5 kW")
    doc.save(str(doc_path))
    doc.close()
    return tmp_path


class TestSpecAuditorAgentMock:
    """Tests agent execution loop, tool calling, and code-gated self-correction."""

    def test_gate_self_correction_flow(self, dummy_agent_docs: Path) -> None:
        """Simulates an agent response violating Zero Mental Math, rejected by validate_audit,

        and successfully self-correcting on retry by invoking python_calculator.
        Expected: gate_triggered=True, gate_passed=True, correction_attempts=1.
        """
        # --- Response 1: Text output without calculator call (breaks Zero Mental Math) ---
        resp1 = MagicMock()
        resp1.function_calls = None
        resp1.text = json.dumps({
            "value": 15.0,
            "compliant": True,
            "unit": "kW",
            "source_doc": "Motor_Spec.pdf",
            "page_number": 1,
            "reasoning": "Mental arithmetic in raw text: 10 + 5 = 15 kW.",
        })
        resp1.candidates = [
            MagicMock(content=types.Content(role="model", parts=[types.Part.from_text(text=resp1.text)]))
        ]
        resp1.usage_metadata = MagicMock(prompt_token_count=120, candidates_token_count=45, total_token_count=165)

        # --- Response 2: Model receives gate feedback and calls python_calculator ---
        fn_call = MagicMock()
        fn_call.name = "python_calculator"
        fn_call.args = {"code": "10.0 + 5.0"}

        resp2 = MagicMock()
        resp2.function_calls = [fn_call]
        resp2.text = None
        resp2.candidates = [
            MagicMock(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name=fn_call.name, args=fn_call.args)],
                )
            )
        ]
        resp2.usage_metadata = MagicMock(prompt_token_count=180, candidates_token_count=35, total_token_count=215)

        # --- Response 3: Model returns verified final response conforming to schema ---
        resp3 = MagicMock()
        resp3.function_calls = None
        resp3.text = json.dumps({
            "value": 15.0,
            "compliant": True,
            "unit": "kW",
            "source_doc": "Motor_Spec.pdf",
            "page_number": 1,
            "reasoning": "Calculated deterministically using python_calculator tool: 10 + 5 = 15.0 kW.",
        })
        resp3.candidates = [
            MagicMock(content=types.Content(role="model", parts=[types.Part.from_text(text=resp3.text)]))
        ]
        resp3.usage_metadata = MagicMock(prompt_token_count=240, candidates_token_count=65, total_token_count=305)

        # Mock genai.Client
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [resp1, resp2, resp3]

        agent = SpecAuditorAgent(
            model_name="mock-gemini-model",
            fallback_models=[],
            use_gate=True,
            client=mock_client,
            docs_dir=str(dummy_agent_docs),
            max_steps=15,
            max_gate_retries=2,
        )

        audit_result = agent.audit(
            question="Calculate total power for 2 motors: 10 kW and 5 kW."
        )

        # Assertions on gate behavior and self-correction
        assert audit_result["gate_triggered"] is True, "Gate should have triggered on Turn 1"
        assert audit_result["gate_passed"] is True, "Final result should pass gate after correction"
        assert audit_result["gate_status"]["correction_attempts"] == 1
        assert audit_result["result"]["value"] == 15.0
        assert audit_result["result"]["unit"] == "kW"
        assert audit_result["result"]["source_doc"] == "Motor_Spec.pdf"
        assert audit_result["result"]["page_number"] == 1

        # Assert tool call logging with success flag and output
        assert len(audit_result["called_tools"]) == 1
        logged_call = audit_result["called_tools"][0]
        assert logged_call["name"] == "python_calculator"
        assert logged_call["args"] == {"code": "10.0 + 5.0"}
        assert logged_call["success"] is True
        assert "15.0" in logged_call["output"]

    def test_direct_pass_without_gate_trigger(self, dummy_agent_docs: Path) -> None:
        """Verifies that an agent turn calling python_calculator first passes without gate trigger."""
        fn_call = MagicMock()
        fn_call.name = "python_calculator"
        fn_call.args = {"code": "25.0 * 2"}

        resp1 = MagicMock()
        resp1.function_calls = [fn_call]
        resp1.text = None
        resp1.candidates = [
            MagicMock(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name=fn_call.name, args=fn_call.args)],
                )
            )
        ]
        resp1.usage_metadata = MagicMock(prompt_token_count=100, candidates_token_count=20, total_token_count=120)

        resp2 = MagicMock()
        resp2.function_calls = None
        resp2.text = json.dumps({
            "value": 50.0,
            "compliant": True,
            "unit": "kW",
            "source_doc": "Motor_Spec.pdf",
            "page_number": 1,
            "reasoning": "Calculated via tool directly.",
        })
        resp2.candidates = [
            MagicMock(content=types.Content(role="model", parts=[types.Part.from_text(text=resp2.text)]))
        ]
        resp2.usage_metadata = MagicMock(prompt_token_count=150, candidates_token_count=40, total_token_count=190)

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [resp1, resp2]

        agent = SpecAuditorAgent(
            model_name="mock-gemini-model",
            fallback_models=[],
            use_gate=True,
            client=mock_client,
            docs_dir=str(dummy_agent_docs),
        )

        audit_result = agent.audit(question="Calculate power: 25.0 * 2.")

        assert audit_result["gate_triggered"] is False
        assert audit_result["gate_passed"] is True
        assert audit_result["gate_status"]["correction_attempts"] == 0
        assert audit_result["result"]["value"] == 50.0

    def test_step_limit_emergency_synthesis_validation(self, dummy_agent_docs: Path) -> None:
        """Verifies that reaching max_steps triggers emergency synthesis and runs validate_audit on it."""
        # Step 1: Model calls tool
        fn_call = MagicMock()
        fn_call.name = "search_pdf"
        fn_call.args = {"filename": "Motor_Spec.pdf", "query": "Motor"}

        resp1 = MagicMock()
        resp1.function_calls = [fn_call]
        resp1.text = None
        resp1.candidates = [
            MagicMock(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name=fn_call.name, args=fn_call.args)],
                )
            )
        ]

        # Step 2: Emergency synthesis after max_steps=1 reached; returns invalid JSON (no value for compliance)
        resp2 = MagicMock()
        resp2.function_calls = None
        resp2.text = json.dumps({
            "value": None,
            "compliant": False,
            "unit": "",
            "source_doc": "Motor_Spec.pdf",
            "page_number": 1,
            "reasoning": "Emergency synthesis without numerical value",
        })
        resp2.candidates = [
            MagicMock(content=types.Content(role="model", parts=[types.Part.from_text(text=resp2.text)]))
        ]

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [resp1, resp2]

        agent = SpecAuditorAgent(
            model_name="mock-gemini-model",
            client=mock_client,
            use_gate=True,
            docs_dir=str(dummy_agent_docs),
            max_steps=1,
        )

        audit_result = agent.audit(question="Audit motor compliance.")

        # Emergency response had compliant=False, value=None -> rejected by validate_audit
        assert audit_result["gate_passed"] is False
        assert "emergency_validation_error" in audit_result["gate_status"]
