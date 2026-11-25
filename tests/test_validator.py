"""Unit tests for deterministic code-gated validation in src/validator.py.

Demonstrates dataset-agnostic dynamic validation using synthetic mock files in tmp_path.
Covers Zero Mental Math, dynamic Revision Awareness (ignoring calculator comments),
page range bounds checking via fitz, and audit completeness.
"""

from __future__ import annotations

from pathlib import Path
import fitz
import pytest

from src.validator import AuditResponse, validate_audit


@pytest.fixture
def dummy_docs_env(tmp_path: Path) -> Path:
    """Creates a synthetic set of engineering documents in tmp_path for testing."""
    # 2-page base manual PDF
    doc1 = fitz.open()
    p1 = doc1.new_page()
    p1.insert_text((50, 50), "Line 1: Pump Manual Rev 1.0 (Base Specification)")
    p1.insert_text((50, 70), "Line 2: Nominal Flow Rate: 10.0 m3/h at 50 Hz")
    p2 = doc1.new_page()
    p2.insert_text((50, 50), "Page 2: Maintenance and electrical ratings")
    doc1.save(str(tmp_path / "Pump_Manual_Rev1.pdf"))
    doc1.close()

    # 1-page Errata revision PDF
    doc2 = fitz.open()
    p2 = doc2.new_page()
    p2.insert_text((50, 50), "Line 1: CRITICAL ERRATA: Pump Errata Rev 2.0 (Supersedes Rev 1)")
    p2.insert_text((50, 70), "Line 2: Updated Flow Rate multiplier: 1.25")
    doc2.save(str(tmp_path / "Pump_Errata_Rev2.pdf"))
    doc2.close()

    return tmp_path


class TestValidateAudit:
    """Tests failure modes and positive validation paths for validate_audit."""

    def test_rejection_zero_mental_math_no_calculator(self, dummy_docs_env: Path) -> None:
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

    def test_rejection_zero_mental_math_failed_calculator_call(self, dummy_docs_env: Path) -> None:
        """Fails when python_calculator was called but execution failed (success=False)."""
        question = "Calculate flow rate at 50 Hz."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {
                "name": "python_calculator",
                "args": {"code": "10 / 0"},
                "output": "Error (ZeroDivisionError): division by zero",
                "success": False,
            },
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=1,
            reasoning="Calculated after error.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Zero Mental Math" in err_msg

    def test_rejection_zero_mental_math_worded_numbers_with_response_value(
        self, dummy_docs_env: Path
    ) -> None:
        """Fails when question has no digits (words only) but response.value is provided without calculator."""
        question = "Calculate the maximum flow rate at fifty hertz."  # No digits
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
        ]
        response = AuditResponse(
            value=12.5,  # Numerical value provided!
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=1,
            reasoning="Derived in text.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(dummy_docs_env),
        )

        assert is_valid is False
        assert "Zero Mental Math" in err_msg

    def test_rejection_revision_awareness_calculator_comment_not_inspected(
        self, dummy_docs_env: Path
    ) -> None:
        """Fails when errata filename is mentioned ONLY inside python_calculator code/comment

        rather than being legitimately inspected via file-reading tools (search_pdf, read_csv).
        """
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            # Attacker/model tries to trick validator by mentioning Errata file in calculator code:
            {
                "name": "python_calculator",
                "args": {"code": "# I checked Pump_Errata_Rev2.pdf\nflow = 10.0 * 1.25\nprint(flow)"},
                "output": "12.5",
                "success": True,
            },
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=1,
            reasoning="Looked at code comment.",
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

    def test_rejection_fabricated_source_doc(self, dummy_docs_env: Path) -> None:
        """Fails when cited source document does not physically exist in the target directory."""
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "12.5"}, "output": "12.5", "success": True},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Non_Existent_Fabricated_Manual.pdf",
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
        assert str(dummy_docs_env) in err_msg

    def test_rejection_page_number_zero(self, dummy_docs_env: Path) -> None:
        """Fails when page_number is 0 or negative."""
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "12.5"}, "output": "12.5", "success": True},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=0,  # Invalid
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

    def test_rejection_page_number_exceeds_doc_page_count(self, dummy_docs_env: Path) -> None:
        """Fails when page_number exceeds the total number of pages in the cited PDF document."""
        # Pump_Errata_Rev2.pdf has exactly 1 page
        question = "Check pump flow rate."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "12.5"}, "output": "12.5", "success": True},
        ]
        response = AuditResponse(
            value=12.5,
            compliant=True,
            unit="m3/h",
            source_doc="Pump_Errata_Rev2.pdf",
            page_number=5,  # Document has only 1 page!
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
        assert "exceeds total page count" in err_msg

    def test_positive_validation_pass(self, dummy_docs_env: Path) -> None:
        """Succeeds when all engineering and citation criteria are satisfied."""
        question = "Calculate maximum flow rate at 50 Hz."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Pump_Manual_Rev1.pdf", "query": "flow"}},
            {"name": "search_pdf", "args": {"filename": "Pump_Errata_Rev2.pdf", "query": "flow"}},
            {"name": "python_calculator", "args": {"code": "10.0 * 1.25"}, "output": "12.5", "success": True},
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

    def test_dynamic_revision_awareness_via_pdf_metadata(self, tmp_path: Path) -> None:
        """Verifies that an opaque filename with title metadata is associated with a superseding document."""
        # Base doc with title
        d1 = fitz.open()
        p1 = d1.new_page()
        p1.insert_text((50, 50), "Line 1: Industrial Controller System")
        d1.set_metadata({"title": "Industrial Controller Technical Manual", "subject": "REV-1"})
        d1.save(str(tmp_path / "Doc_Opaque_Base.pdf"))
        d1.close()

        # Superseding doc with supplemental in text and matching title
        d2 = fitz.open()
        p2 = d2.new_page()
        for i in range(5):
            p2.insert_text((50, 30 + i * 15), f"Intro text line {i+1}")
        p2.insert_text((50, 110), "Supplemental Technical Manual: Controller Upgrade")
        d2.set_metadata({"title": "Industrial Controller Technical Manual", "subject": "<2>"})
        d2.save(str(tmp_path / "Doc_Supplemental.pdf"))
        d2.close()

        question = "Check rated power of controller."
        called_tools = [
            {"name": "search_pdf", "args": {"filename": "Doc_Opaque_Base.pdf", "query": "power"}},
            {"name": "python_calculator", "args": {"code": "100.0"}, "output": "100.0", "success": True},
        ]
        response = AuditResponse(
            value=100.0,
            compliant=True,
            unit="W",
            source_doc="Doc_Opaque_Base.pdf",
            page_number=1,
            reasoning="Found power in base doc.",
        )

        is_valid, err_msg = validate_audit(
            response=response,
            question=question,
            called_tools=called_tools,
            docs_dir=str(tmp_path),
        )

        assert is_valid is False
        assert "Revision Awareness" in err_msg
        assert "Doc_Supplemental.pdf" in err_msg
