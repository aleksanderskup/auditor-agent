"""Unit tests for deterministic engineering tools in src/tools.py.

All tests run completely offline and verify calculator isolation, sandbox security,
and document listing/search.
"""

from __future__ import annotations

import fitz
import pytest

from src.tools import list_documents, python_calculator, read_csv, read_excel_bom, search_pdf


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
        res3 = python_calculator("total = sum([100, 250, 50])\nprint(f'Total: {total}')")
        assert "Total: 400" in res3

    def test_syntax_error(self) -> None:
        """Verifies that invalid syntax returns a helpful error string without crashing."""
        res = python_calculator("def broken_syntax(:\n    pass")
        assert "SyntaxError" in res or "Error" in res

    def test_zero_division_error(self) -> None:
        """Verifies that division by zero returns a formatted runtime exception."""
        res = python_calculator("x = 100 / 0")
        assert "ZeroDivisionError" in res

    def test_no_variable_leak_between_calls(self) -> None:
        """Verifies that variables defined in one execution do not persist in subsequent calls."""
        res1 = python_calculator("isolated_variable_xyz = 12345\nprint(isolated_variable_xyz)")
        assert "12345" in res1

        res2 = python_calculator("print(isolated_variable_xyz)")
        assert "NameError" in res2
        assert "isolated_variable_xyz" in res2

    def test_security_sandbox_restricted_builtins(self) -> None:
        """Verifies that dangerous builtins (open, __import__, eval, exec) are strictly blocked."""
        # open is blocked
        res_open = python_calculator("f = open('/etc/passwd', 'r')")
        assert "NameError" in res_open
        assert "open" in res_open

        # __import__ is blocked
        res_import = python_calculator("__import__('os').system('ls')")
        assert "NameError" in res_import
        assert "__import__" in res_import

        # eval is blocked
        res_eval = python_calculator("eval('2 + 2')")
        assert "NameError" in res_eval
        assert "eval" in res_eval

        # exec is blocked
        res_exec = python_calculator("exec('x = 1')")
        assert "NameError" in res_exec
        assert "exec" in res_exec

    def test_security_sandbox_ast_restrictions(self) -> None:
        """Verifies that import statements, excessive exponentiation, and oversize code are blocked."""
        # import statements blocked
        res_import = python_calculator("import os\nprint(os.getcwd())")
        assert "SafetyRestriction" in res_import
        assert "'import' statements are restricted" in res_import

        res_from_import = python_calculator("from sys import exit\nexit(0)")
        assert "SafetyRestriction" in res_from_import
        assert "'import' statements are restricted" in res_from_import

        # Large exponentiation blocked to prevent CPU resource exhaustion
        res_pow = python_calculator("x = 2 ** 50000")
        assert "SafetyRestriction" in res_pow
        assert "Exponent too large" in res_pow

        # Code length cap
        long_code = "# comment\n" * 1500 + "x = 1"
        res_len = python_calculator(long_code)
        assert "SafetyRestriction" in res_len
        assert "exceeds maximum limit" in res_len

    def test_safe_math_builtins_accessible(self) -> None:
        """Verifies that permitted safe builtins operate properly."""
        code = (
            "vals = [10.5, 2.3, 8.7, -4.0]\n"
            "print('min:', min(vals))\n"
            "print('max:', max(vals))\n"
            "print('round:', round(sum(vals), 1))\n"
            "print('abs:', abs(vals[-1]))\n"
            "print('len:', len(vals))\n"
            "print('range_len:', len(list(range(5))))"
        )
        res = python_calculator(code)
        assert "min: -4.0" in res
        assert "max: 10.5" in res
        assert "round: 17.5" in res
        assert "abs: 4.0" in res
        assert "len: 4" in res
        assert "range_len: 5" in res


class TestDocumentTools:
    """Tests for list_documents and search_pdf using isolated temporary files."""

    def test_list_documents_detects_superseding_revision(
        self, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verifies that list_documents flags errata files with [SUPERSEDING REVISION]."""
        base_pdf_path = tmp_path / "Device_Specification_Rev1.pdf"
        doc1 = fitz.open()
        p1 = doc1.new_page()
        p1.insert_text((50, 50), "Line 1: Device Specification Rev 1.0 Initial Release")
        p1.insert_text((50, 70), "Line 2: Rated Current: 25 A")
        doc1.save(str(base_pdf_path))
        doc1.close()

        errata_pdf_path = tmp_path / "Device_Specification_Errata_Rev2.pdf"
        doc2 = fitz.open()
        p2 = doc2.new_page()
        p2.insert_text((50, 50), "Line 1: CRITICAL ERRATA NOTICE - Rev 2.0 Supersedes Rev 1")
        p2.insert_text((50, 70), "Line 2: Rated Current derated to 20 A")
        doc2.save(str(errata_pdf_path))
        doc2.close()

        monkeypatch.setenv("DOCS_DIR", str(tmp_path))

        docs_summary = list_documents()

        assert "Device_Specification_Rev1.pdf" in docs_summary
        assert "Device_Specification_Rev1.pdf [SUPERSEDING REVISION]" not in docs_summary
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

    def test_read_excel_bom(
        self, tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verifies read_excel_bom reads Excel .xlsx spreadsheets into Markdown tables."""
        import zipfile
        excel_path = tmp_path / "Cabinet_BOM.xlsx"

        rows = [
            ["Item", "Designation", "Part_Number", "Rating_A"],
            ["1", "Feeder_1", "VFD_Drive_X", "45.0"],
            ["2", "Feeder_2", "Motor_Breaker_Y", "63.0"],
        ]

        # Generate minimal valid xlsx
        with zipfile.ZipFile(excel_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
                '</Types>',
            )
            zf.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                '</Relationships>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
                '</Relationships>',
            )
            zf.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Line_BOM" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            shared_strings = []
            ss_map = {}
            sheet_rows = []
            for r_idx, row in enumerate(rows, start=1):
                cell_strs = []
                for c_idx, val in enumerate(row, start=1):
                    col_letter = chr(ord("A") + c_idx - 1)
                    ref = f"{col_letter}{r_idx}"
                    sval = str(val)
                    if sval not in ss_map:
                        ss_map[sval] = len(shared_strings)
                        shared_strings.append(sval)
                    s_idx = ss_map[sval]
                    cell_strs.append(f'<c r="{ref}" t="s"><v>{s_idx}</v></c>')
                sheet_rows.append(f'<row r="{r_idx}">{" ".join(cell_strs)}</row>')

            sst_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared_strings)}">'
                + "".join(f"<si><t>{s}</t></si>" for s in shared_strings)
                + "</sst>"
            )
            zf.writestr("xl/sharedStrings.xml", sst_xml)

            sheet_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                + "".join(sheet_rows)
                + "</sheetData></worksheet>"
            )
            zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)

        monkeypatch.setenv("DOCS_DIR", str(tmp_path))

        # Test default sheet loading
        table_output = read_excel_bom(filename="Cabinet_BOM.xlsx")
        assert "| Item" in table_output
        assert "Designation" in table_output
        assert "Feeder_1" in table_output
        assert "63.0" in table_output

        # Test explicit sheet name loading
        table_output_sheet = read_excel_bom(filename="Cabinet_BOM.xlsx", sheet_name="Line_BOM")
        assert "| Item" in table_output_sheet
        assert "Line_BOM" in table_output_sheet

        # Test non-existent sheet error
        missing_sheet = read_excel_bom(filename="Cabinet_BOM.xlsx", sheet_name="NoSuchSheet")
        assert "Error: Sheet 'NoSuchSheet' not found" in missing_sheet
        assert "Line_BOM" in missing_sheet

        # Test missing file
        missing_file = read_excel_bom(filename="NonExistent.xlsx")
        assert "Error: Excel file 'NonExistent.xlsx' not found" in missing_file
