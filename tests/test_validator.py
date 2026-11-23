"""Unit tests for deterministic code-gated validation in src/validator.py.

Demonstrates dataset-agnostic dynamic validation using synthetic mock files in tmp_path.
No filenames from data/docs/ are used.
"""

from __future__ import annotations

from pathlib import Path
import fitz
import pytest

from src.validator import AuditResponse, validate_audit


@pytest.fixture
def dummy_docs_env(tmp_path: Path) -> Path:
    """Creates a synthetic set of engineering documents in tmp_path for testing."""
    # Base manual PDF
    doc1 = fitz.open()
    p1 = doc1.new_page()
    p1.insert_text((50, 50), "Line 1: Pump Manual Rev 1.0 (Base Specification)")
    p1.insert_text((50, 70), "Line 2: Nominal Flow Rate: 10.0 m3/h at 50 Hz")
    doc1.save(str(tmp_path / "Pump_Manual_Rev1.pdf"))
    doc1.close()

    # Errata revision PDF
    doc2 = fitz.open()
    p2 = doc2.new_page()
    p2.insert_text((50, 50), "Line 1: CRITICAL ERRATA: Pump Errata Rev 2.0 (Supersedes Rev 1)")
    p2.insert_text((50, 70), "Line 2: Updated Flow Rate multiplier: 1.25")
    doc2.save(str(tmp_path / "Pump_Errata_Rev2.pdf"))
    doc2.close()

    return tmp_path


class TestValidateAudit:
    """Tests the five failure modes and the positive validation path."""

    def test_rejection_zero_mental_math(self, dummy_docs_env: Path) -> None:
        """Fails when question contains numbers but python_calculator was never called."""
        question = "What is the flow rate of the pump operating at 50 Hz?"
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=1,
            reasoning="Mental arithmetic: 10 * 1.25 = 12.5",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Zero Mental Math" in err_msg
        assert "python_calculator" in err_msg

    def test_rejection_missing_superseding_revision(self, dummy_docs_env: Path) -> None:
        """Fails when base document (Rev 1) was opened but Errata (Rev 2) was not checked."""
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "10.0"}},
        ]
        response = AuditResponse(
            value=10.0,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Manual_Rev1.pdf",
            page_number=1,
            reasoning="Extracted from Rev 1",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Revision Awareness" in err_msg
        assert "Pump_Errata_Rev2.pdf" in err_msg

    def test_rejection_audit_value_completeness(self, dummy_docs_env: Path) -> None:
        """Fails on audit verification (compliant is not None) when numerical value is missing (None)."""
        question = "Verify whether the pump meets maximum pressure limits."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "pressure"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "pressure"}},
        ]
        response = AuditResponse(
            value=None,  # Missing numerical value
            compliant=False,
            unit="",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=1,
            reasoning="Pressure exceeds limits according to Errata Rev 2.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Audit Verification" in err_msg
        assert "require both 'compliant' (bool) and the calculated numerical 'value'" in err_msg

    def test_rejection_fabricated_source_doc(self, dummy_docs_env: Path) -> None:
        """Fails when cited source document does not physically exist in the target directory."""
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "12.5"}},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Imaginary_Hallucinated_Document.pdf",
            page_number=1,
            reasoning="Calculated value.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Page Citations" in err_msg
        assert "does not exist on disk" in err_msg
        assert "Pump_Manual_Rev1.pdf" in err_msg

    def test_rejection_invalid_page_number(self, dummy_docs_env: Path) -> None:
        """Fails when page_number is 0 or negative."""
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "12.5"}},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=0,  # Invalid page index
            reasoning="Calculated value.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Page Citations" in err_msg
        assert "page_number" in err_msg

    def test_positive_validation_pass(self, dummy_docs_env: Path) -> None:
        """Succeeds when all engineering and citation criteria are satisfied."""
        question = "Calculate maximum flow rate at 50 Hz."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "10.0 * 1.25"}},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=1,
            reasoning="Calculated 10.0 * 1.25 = 12.5 m3/h using python_calculator per Errata Rev 2.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is True
        assert err_msg == ""
