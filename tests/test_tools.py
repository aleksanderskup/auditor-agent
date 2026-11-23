"""Unit tests for deterministic tools in src/tools.py.

All tests run completely offline without calling any LLM API.
"""

from __future__ import annotations

import fitz
import pytest

from src.tools import list_documents, python_calculator, search_pdf


class TestPythonCalculator:
    """Tests for the python_calculator tool."""

    def test_correct_calculations(self) -> None:
        """Verifies arithmetic expressions, math module usage, and print output."""
        # Simple arithmetic expression
        res1 = python_calculator("40.0 * (1 - 0.025 * 4)")
        assert "36.0" in res1

        # Math module function
        res2 = python_calculator("math.sqrt(3) * 17.0 * 40 * (0.0185 / 4.0) * 0.85")
        assert "4.63" in res2

        # Explicit print statement
        res3 = python_calculator("total = 100 + 250\nprint(f'Total: {total}')")
        assert "Total: 350" in res3

    def test_syntax_error(self) -> None:
        """Verifies that invalid syntax returns a helpful error string without crashing."""
        res = python_calculator("def broken_syntax(:\n    pass")
        assert "Syntax Error" in res or "Error" in res

    def test_zero_division_error(self) -> None:
        """Verifies that division by zero returns a formatted runtime exception."""
        res = python_calculator("x = 100 / 0")
        assert "ZeroDivisionError" in res

    def test_no_variable_leak_between_calls(self) -> None:
        """Verifies that variables defined in one execution do not persist in subsequent calls."""
        # Execution 1 defines a variable
        res1 = python_calculator("isolated_variable_xyz = 12345\nprint(isolated_variable_xyz)")
        assert "12345" in res1

        # Execution 2 tries to access the variable from Execution 1
        res2 = python_calculator("print(isolated_variable_xyz)")
        assert "NameError" in res2
        assert "isolated_variable_xyz" in res2


class TestDocumentTools:
    """Tests for list_documents and search_pdf using isolated temporary files."""

    def test_list_documents_detects_superseding_revision(
        self, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verifies that list_documents flags errata files with [SUPERSEDING REVISION]."""
        # Create a base PDF
        base_pdf_path = tmp_path / "Device_Specification_Rev1.pdf"
        doc1 = fitz.open()
        p1 = doc1.new_page()
        p1.insert_text((50, 50), "Line 1: Device Specification Rev 1.0 Initial Release")
        p1.insert_text((50, 70), "Line 2: Rated Current: 25 A")
        doc1.save(str(base_pdf_path))
        doc1.close()

        # Create an errata PDF with 'Errata' in the filename and header
        errata_pdf_path = tmp_path / "Device_Specification_Errata_Rev2.pdf"
        doc2 = fitz.open()
        p2 = doc2.new_page()
        p2.insert_text((50, 50), "Line 1: CRITICAL ERRATA NOTICE - Rev 2.0 Supersedes Rev 1")
        p2.insert_text((50, 70), "Line 2: Rated Current derated to 20 A")
        doc2.save(str(errata_pdf_path))
        doc2.close()

        # Point DOCS_DIR to tmp_path
        monkeypatch.setenv("DOCS_DIR", str(tmp_path))

        docs_summary = list_documents()

        # Base document should be listed without superseding flag
        assert "Device_Specification_Rev1.pdf" in docs_summary
        assert "Device_Specification_Rev1.pdf [SUPERSEDING REVISION]" not in docs_summary

        # Errata document must have the [SUPERSEDING REVISION] flag attached
        assert "Device_Specification_Errata_Rev2.pdf [SUPERSEDING REVISION]" in docs_summary
        assert "CRITICAL ERRATA NOTICE" in docs_summary

    def test_search_pdf(
        self, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verifies search_pdf retrieves relevant text excerpts from pages."""
        pdf_path = tmp_path / "Thermal_Standard.pdf"
        doc = fitz.open()
        p = doc.new_page()
        p.insert_text((50, 50), "Ambient temperature must not exceed 55 degrees Celsius.")
        doc.save(str(pdf_path))
        doc.close()

        monkeypatch.setenv("DOCS_DIR", str(tmp_path))

        result = search_pdf(query="Celsius", filename="Thermal_Standard.pdf")
        assert "Page 1" in result
        assert "Celsius" in result

        missing_result = search_pdf(query="NonExistentKeyword", filename="Thermal_Standard.pdf")
        assert "No matches found" in missing_result
