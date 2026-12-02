"""Deterministic engineering tools for document analysis, PDF search, CSV inspection, and calculation.

These tools are formatted for use with the official google-genai SDK function calling.
"""

from __future__ import annotations

import ast
import contextlib
import csv
import io
import logging
import math
import os
from pathlib import Path
import re
from typing import Any, Dict, Final, List, Optional, Tuple
import warnings
import xml.etree.ElementTree as ET
import zipfile

logger = logging.getLogger(__name__)

# Suppress PyMuPDF deprecation warning if fitz is imported
with warnings.catch_warnings():
    warnings.filterwarnings("ignore", category=FutureWarning, module="fitz")
    import fitz  # PyMuPDF

__all__: Final[List[str]] = [
    "list_documents",
    "search_pdf",
    "read_csv",
    "read_excel_bom",
    "python_calculator",
]

SAFE_BUILTINS: Final[dict[str, object]] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "len": len,
    "float": float,
    "int": int,
    "bool": bool,
    "str": str,
    "list": list,
    "tuple": tuple,
    "dict": dict,
    "set": set,
    "range": range,
    "enumerate": enumerate,
    "zip": zip,
    "print": print,
    "True": True,
    "False": False,
    "None": None,
}


STOP_WORDS: Final[set[str]] = {
    "in",
    "to",
    "at",
    "of",
    "and",
    "or",
    "is",
    "a",
    "an",
    "the",
    "for",
    "on",
    "by",
    "with",
    "from",
}


def _get_docs_directory() -> Path:
    """Locates and returns the data/docs directory path."""
    env_docs = os.getenv("DOCS_DIR")
    if env_docs:
        p = Path(env_docs).resolve()
        if p.is_dir():
            return p
        repo_env = Path(__file__).resolve().parent.parent / env_docs
        if repo_env.is_dir():
            return repo_env
    cwd_docs = Path("data/docs").resolve()
    if cwd_docs.is_dir():
        return cwd_docs
    repo_docs = Path(__file__).resolve().parent.parent / "data" / "docs"
    if repo_docs.is_dir():
        return repo_docs
    return cwd_docs


def _resolve_document_path(filename: str) -> Optional[Path]:
    """Resolves a document filename to an existing file path."""
    direct_path = Path(filename)
    if direct_path.is_file():
        return direct_path

    docs_dir = _get_docs_directory()
    in_docs = docs_dir / filename
    if in_docs.is_file():
        return in_docs

    basename_in_docs = docs_dir / direct_path.name
    if basename_in_docs.is_file():
        return basename_in_docs

    return None


def list_documents() -> str:
    """Lists all files in data/docs with header previews and superseding revision flags.

    Scans the data/docs repository directory, extracts the first 3 lines of text
    from each document, and checks for revision supersede notices. If 'Errata' or
    'Rev 2' (or similar revision supersede keywords) appears in the document name
    or header, a prominent '[SUPERSEDING REVISION]' flag is attached.

    Returns:
        A formatted summary string listing all documents, their first 3 lines,
        and superseding revision flags where applicable.
    """
    docs_dir = _get_docs_directory()
    if not docs_dir.is_dir():
        return f"Error: Documents directory '{docs_dir}' does not exist."

    entries = sorted(docs_dir.iterdir(), key=lambda p: p.name)
    if not entries:
        return f"Documents directory '{docs_dir}' is empty."

    supersede_pattern = re.compile(
        r"(\b(errata|rev\s*[2-9]|revision\s*[2-9]|revision\s*[c-z]|rev\s*[c-z]|ecn|amendment|supersedes|superseding|supplemental|supplement)\b|<[2-9]>)",
        re.IGNORECASE,
    )
    document_summaries: List[str] = []

    for entry in entries:
        if not entry.is_file():
            continue

        filename = entry.name
        first_lines: List[str] = []
        meta_parts: List[str] = []

        if filename.lower().endswith(".pdf"):
            try:
                with fitz.open(entry) as doc:
                    meta = doc.metadata or {}
                    for k in ("title", "subject", "author"):
                        if meta.get(k):
                            meta_parts.append(str(meta[k]))

                    lines: List[str] = []
                    for page in doc:
                        text = page.get_text()
                        for line in text.splitlines():
                            cleaned = line.strip()
                            if cleaned:
                                lines.append(cleaned)
                                if len(lines) >= 10:
                                    break
                        if len(lines) >= 10:
                            break
                    first_lines = lines
            except Exception as exc:
                first_lines = [f"[Error reading PDF: {exc}]"]
        else:
            try:
                with entry.open("r", encoding="utf-8", errors="replace") as f:
                    lines = []
                    for line in f:
                        cleaned = line.strip()
                        if cleaned:
                            lines.append(cleaned)
                            if len(lines) >= 10:
                                break
                    first_lines = lines
            except Exception as exc:
                first_lines = [f"[Error reading file: {exc}]"]

        header_text = " ".join(meta_parts + first_lines)
        scan_target = f"{filename} {header_text}"
        is_superseding = bool(supersede_pattern.search(scan_target))

        flag = " [SUPERSEDING REVISION]" if is_superseding else ""
        lines_repr = [f"- {filename}{flag}"]
        preview_lines = first_lines[:3]
        for idx, line in enumerate(preview_lines, start=1):
            lines_repr.append(f"  Line {idx}: {line}")
        if not preview_lines:
            lines_repr.append("  (No text found)")

        document_summaries.append("\n".join(lines_repr))

    return "\n\n".join(document_summaries)


def _extract_page_content(page: Any) -> str:
    """Extracts structured text from a PDF page, attempting table extraction where available."""
    text_content = page.get_text().strip()

    # Attempt structured table extraction via PyMuPDF find_tables() if available
    try:
        tabs = page.find_tables()
        if tabs and getattr(tabs, "tables", None):
            table_md_blocks: List[str] = []
            for t_idx, tab in enumerate(tabs.tables, start=1):
                extracted = tab.extract()
                if extracted and len(extracted) > 1:
                    num_cols = max(len(r) for r in extracted)
                    if num_cols > 0:
                        norm = [r + [""] * (num_cols - len(r)) for r in extracted]
                        norm = [[str(c or "").strip() for c in r] for r in norm]
                        widths = [max(max(len(r[c]) for r in norm), 3) for c in range(num_cols)]
                        hdr = "| " + " | ".join(norm[0][c].ljust(widths[c]) for c in range(num_cols)) + " |"
                        sep = "|-" + "-|-".join("-" * widths[c] for c in range(num_cols)) + "-|"
                        rows = [
                            "| " + " | ".join(norm[r_i][c].ljust(widths[c]) for c in range(num_cols)) + " |"
                            for r_i in range(1, len(norm))
                        ]
                        table_md_blocks.append(f"\n[Structured Table {t_idx}]:\n" + "\n".join([hdr, sep] + rows))
            if table_md_blocks:
                return text_content + "\n" + "\n".join(table_md_blocks)
    except Exception as exc:
        logger.debug("Structured table extraction failed on page: %s", exc)

    return text_content


def search_pdf(filename: str, query: str, max_pages: int = 5) -> str:
    """Searches a PDF document page-by-page with relevance scoring or retrieves full text.

    Performs a case-insensitive keyword and phrase relevance search across every page
    of the specified PDF file. Pages are scored based on exact phrase matches, keyword
    occurrences, and query coverage. Results are ranked by relevance, and at most
    `max_pages` pages are returned to avoid overflowing the context window.
    If query is 'ALL', returns pages in document order up to `max_pages`.

    Args:
        filename: Name or path of the PDF file (e.g., 'datasheet.pdf').
        query: Case-insensitive search keyword/phrase, or 'ALL' to dump the document.
        max_pages: Maximum number of top-matching pages to return (default: 5).

    Returns:
        Formatted string containing matching page numbers and their contents,
        along with an omission notice if more pages matched, or an error/empty message.
    """
    resolved_path = _resolve_document_path(filename)
    if resolved_path is None:
        return f"Error: PDF file '{filename}' not found."

    effective_max_pages = max(1, max_pages)

    try:
        with fitz.open(resolved_path) as doc:
            total_doc_pages = len(doc)
            if total_doc_pages == 0:
                return f"Document '{filename}' is empty."

            is_all_query = (query.strip().upper() == "ALL")

            if is_all_query:
                pages_to_show = min(total_doc_pages, effective_max_pages)
                pages_output: List[str] = []
                for p_idx in range(pages_to_show):
                    page_text = _extract_page_content(doc[p_idx])
                    pages_output.append(f"--- Page {p_idx + 1} ---\n{page_text}")
                result_str = "\n\n".join(pages_output)
                if total_doc_pages > effective_max_pages:
                    omitted = total_doc_pages - effective_max_pages
                    result_str += (
                        f"\n\n[Note: Document '{filename}' contains {total_doc_pages} total pages. "
                        f"Displaying first {effective_max_pages} pages. {omitted} pages omitted. "
                        f"Refine your query with specific keywords.]"
                    )
                return result_str

            lower_phrase = query.lower().strip()
            tokens = [t for t in re.findall(r"\b[\w\-.]+\b", lower_phrase) if len(t) >= 2]
            sig_tokens = [t for t in tokens if t not in STOP_WORDS]
            if not sig_tokens:
                sig_tokens = tokens if tokens else ([lower_phrase] if lower_phrase else [])

            scored_pages: List[Tuple[int, int, int]] = []  # (score, page_number, page_index)

            for page_index, page in enumerate(doc):
                page_number = page_index + 1
                page_text = page.get_text()
                lower_text = page_text.lower()

                score = 0

                # 1. Exact phrase match boost
                if lower_phrase and lower_phrase in lower_text:
                    score += 200 * lower_text.count(lower_phrase)

                # 2. Token / keyword matches
                if sig_tokens:
                    token_matches = sum(1 for t in sig_tokens if t in lower_text)
                    if token_matches > 0:
                        score += token_matches * 20
                        for t in sig_tokens:
                            score += min(lower_text.count(t), 5) * 2
                        # High bonus if all query tokens appear on this page
                        if token_matches == len(sig_tokens):
                            score += 150

                if score > 0:
                    scored_pages.append((score, page_number, page_index))

            if not scored_pages:
                return f"No matches found for '{query}' in '{filename}'."

            # Rank by score descending, ties broken by page number ascending
            scored_pages.sort(key=lambda item: (-item[0], item[1]))

            total_matches = len(scored_pages)
            selected_pages = scored_pages[:effective_max_pages]

            # Re-order selected pages in natural document page order
            selected_pages.sort(key=lambda item: item[1])

            pages_output = [
                f"--- Page {p_num} ---\n{_extract_page_content(doc[p_idx])}"
                for _, p_num, p_idx in selected_pages
            ]
            result_str = "\n\n".join(pages_output)

            if total_matches > effective_max_pages:
                omitted = total_matches - effective_max_pages
                result_str += (
                    f"\n\n[Note: Found {total_matches} matching pages for '{query}' in '{filename}'. "
                    f"Displaying top {effective_max_pages} pages by relevance. "
                    f"{omitted} lower-ranked pages omitted. Refine your query for more specific results.]"
                )

            return result_str
    except Exception as exc:
        return f"Error reading PDF '{filename}': {type(exc).__name__}: {exc}"


def read_csv(filename: str) -> str:
    """Reads and parses a CSV file, returning its content as a readable Markdown table.

    Formats the header and all data rows with aligned columns for optimal LLM readability.

    Args:
        filename: Name or path of the CSV file to inspect (e.g., 'bom.csv').

    Returns:
        A cleanly formatted Markdown table containing all rows and columns,
        or an error message if the file is not found or cannot be parsed.
    """
    resolved_path = _resolve_document_path(filename)
    if resolved_path is None:
        return f"Error: CSV file '{filename}' not found."

    try:
        with resolved_path.open("r", encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            rows = [row for row in reader]

        if not rows:
            return f"CSV file '{filename}' is empty."

        num_cols = max(len(row) for row in rows)
        if num_cols == 0:
            return f"CSV file '{filename}' contains no columns."

        # Pad all rows to uniform column length
        normalized_rows = [row + [""] * (num_cols - len(row)) for row in rows]
        column_widths = [
            max(len(str(row[col_idx])) for row in normalized_rows)
            for col_idx in range(num_cols)
        ]
        # Ensure minimum width of 3 for markdown separators
        column_widths = [max(w, 3) for w in column_widths]

        header = "| " + " | ".join(
            str(normalized_rows[0][col_idx]).ljust(column_widths[col_idx])
            for col_idx in range(num_cols)
        ) + " |"

        separator = "|-" + "-|-".join(
            "-" * column_widths[col_idx] for col_idx in range(num_cols)
        ) + "-|"

        data_rows = [
            "| " + " | ".join(
                str(row[col_idx]).ljust(column_widths[col_idx])
                for col_idx in range(num_cols)
            ) + " |"
            for row in normalized_rows[1:]
        ]

        return "\n".join([header, separator] + data_rows)
    except Exception as exc:
        return f"Error reading CSV '{filename}': {type(exc).__name__}: {exc}"


def read_excel_bom(filename: str, sheet_name: Optional[str] = None) -> str:
    """Reads and parses an Excel (.xlsx) BOM spreadsheet, returning its content as a Markdown table.

    Supports multi-sheet workbooks. If sheet_name is None, reads the first/active worksheet.
    Formats the header and data rows with aligned columns for optimal LLM readability.

    Args:
        filename: Name or path of the Excel (.xlsx) file to inspect (e.g., 'cabinet_bom.xlsx').
        sheet_name: Optional sheet name to target. If omitted, reads the first worksheet.

    Returns:
        A cleanly formatted Markdown table containing all rows and columns,
        or an error message if the file is not found or cannot be parsed.
    """
    resolved_path = _resolve_document_path(filename)
    if resolved_path is None:
        return f"Error: Excel file '{filename}' not found."

    try:
        with zipfile.ZipFile(resolved_path, "r") as zf:
            namelist = set(zf.namelist())

            # 1. Parse shared strings if present
            shared_strings: List[str] = []
            if "xl/sharedStrings.xml" in namelist:
                tree_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in tree_ss.iter():
                    if si.tag.split("}")[-1] == "si":
                        text_parts = [t.text or "" for t in si.iter() if t.tag.split("}")[-1] == "t"]
                        shared_strings.append("".join(text_parts))

            # 2. Map sheet name to internal worksheet xml path
            target_sheet_file = "xl/worksheets/sheet1.xml"
            available_sheets: List[str] = []

            if "xl/workbook.xml" in namelist:
                wb_tree = ET.fromstring(zf.read("xl/workbook.xml"))
                rels_map: Dict[str, str] = {}
                if "xl/_rels/workbook.xml.rels" in namelist:
                    rels_tree = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                    for rel in rels_tree.iter():
                        if rel.tag.split("}")[-1] == "Relationship":
                            r_id = rel.attrib.get("Id", "")
                            target = rel.attrib.get("Target", "")
                            if r_id and target:
                                rels_map[r_id] = target

                for s in wb_tree.iter():
                    if s.tag.split("}")[-1] == "sheet":
                        s_name = s.attrib.get("name", "")
                        r_id = (
                            s.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                            or s.attrib.get("r:id", "")
                        )
                        if s_name:
                            available_sheets.append(s_name)
                        if sheet_name is not None and s_name.lower() == sheet_name.lower():
                            tgt = rels_map.get(r_id, "")
                            if tgt:
                                if not tgt.startswith("xl/"):
                                    tgt = "xl/" + tgt.lstrip("/")
                                target_sheet_file = tgt
                        elif sheet_name is None and not available_sheets[:-1]:
                            # First sheet encountered
                            tgt = rels_map.get(r_id, "")
                            if tgt:
                                if not tgt.startswith("xl/"):
                                    tgt = "xl/" + tgt.lstrip("/")
                                target_sheet_file = tgt

            if sheet_name is not None and available_sheets and sheet_name.lower() not in [s.lower() for s in available_sheets]:
                return f"Error: Sheet '{sheet_name}' not found. Available sheets: {', '.join(available_sheets)}."

            if target_sheet_file not in namelist:
                candidates = [n for n in namelist if n.startswith("xl/worksheets/") and n.endswith(".xml")]
                if not candidates:
                    return f"Error: No worksheets found in Excel file '{filename}'."
                target_sheet_file = sorted(candidates)[0]

            sheet_tree = ET.fromstring(zf.read(target_sheet_file))

            parsed_grid: Dict[Tuple[int, int], str] = {}
            max_r, max_c = -1, -1

            for row_el in sheet_tree.iter():
                if row_el.tag.split("}")[-1] == "row":
                    for c_el in row_el.iter():
                        if c_el.tag.split("}")[-1] == "c":
                            ref = c_el.attrib.get("r", "")
                            m = re.match(r"^([A-Z]+)(\d+)$", ref.upper())
                            if m:
                                col_str, row_str = m.groups()
                                c_idx = 0
                                for ch in col_str:
                                    c_idx = c_idx * 26 + (ord(ch) - ord("A") + 1)
                                c_idx -= 1
                                r_idx = int(row_str) - 1
                            else:
                                continue

                            t_type = c_el.attrib.get("t", "")
                            val_el = None
                            for sub in c_el.iter():
                                if sub.tag.split("}")[-1] == "v":
                                    val_el = sub
                                    break
                            val = val_el.text if val_el is not None else ""

                            if t_type == "s" and val:
                                try:
                                    val = shared_strings[int(val)]
                                except (ValueError, IndexError) as exc:
                                    logger.warning(
                                        "Invalid shared string index %r in '%s': %s",
                                        val,
                                        filename,
                                        exc,
                                    )
                            elif t_type == "b":
                                val = "TRUE" if val == "1" else "FALSE"
                            elif t_type == "inlineStr":
                                text_subs = [t.text or "" for t in c_el.iter() if t.tag.split("}")[-1] == "t"]
                                val = "".join(text_subs)

                            parsed_grid[(r_idx, c_idx)] = val
                            if r_idx > max_r:
                                max_r = r_idx
                            if c_idx > max_c:
                                max_c = c_idx

            if max_r < 0 or max_c < 0:
                sheet_title = sheet_name or (available_sheets[0] if available_sheets else "Sheet1")
                return f"Excel file '{filename}' (sheet: '{sheet_title}') contains no data."

            rows: List[List[str]] = []
            for r in range(max_r + 1):
                row = [parsed_grid.get((r, c), "") for c in range(max_c + 1)]
                if any(str(cell).strip() != "" for cell in row):
                    rows.append(row)

            if not rows:
                return f"Excel file '{filename}' contains no rows."

            num_cols = max(len(r) for r in rows)
            normalized_rows = [r + [""] * (num_cols - len(r)) for r in rows]
            column_widths = [
                max(len(str(normalized_rows[r_i][c_i])) for r_i in range(len(normalized_rows)))
                for c_i in range(num_cols)
            ]
            column_widths = [max(w, 3) for w in column_widths]

            header = "| " + " | ".join(
                str(normalized_rows[0][c_i]).ljust(column_widths[c_i])
                for c_i in range(num_cols)
            ) + " |"

            separator = "|-" + "-|-".join(
                "-" * column_widths[c_i] for c_i in range(num_cols)
            ) + "-|"

            data_rows = [
                "| " + " | ".join(
                    str(normalized_rows[r_i][c_i]).ljust(column_widths[c_i])
                    for c_i in range(num_cols)
                ) + " |"
                for r_i in range(1, len(normalized_rows))
            ]

            sheet_label = f"### Sheet: {sheet_name or (available_sheets[0] if available_sheets else 'Sheet1')}\n\n"
            return sheet_label + "\n".join([header, separator] + data_rows)

    except zipfile.BadZipFile:
        return f"Error: '{filename}' is not a valid zip/xlsx archive."
    except Exception as exc:
        return f"Error reading Excel file '{filename}': {type(exc).__name__}: {exc}"


def python_calculator(code: str) -> str:
    """Executes Python code in an isolated environment with the math module pre-imported.

    Executes calculations or scripts, capturing standard output or evaluating the final expression.
    Useful for precise calculations, formula evaluations, and numeric verification.
    The agent must NEVER calculate numbers mentally in text; use this tool instead.

    Args:
        code: A string containing Python code or mathematical expressions to execute.
            The 'math' module is pre-imported and available in global scope.

    Returns:
        Standard output produced by print() calls, or the string representation of the
        final evaluated expression. In case of an exception, returns an error message.
    """
    cleaned_code = code.strip()

    # Strip markdown code block wrapping if present
    if cleaned_code.startswith("```"):
        lines = cleaned_code.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned_code = "\n".join(lines).strip()

    if not cleaned_code:
        return "Error: Empty code provided."

    if len(cleaned_code) > 10000:
        return "Error (SafetyRestriction): Code length exceeds maximum limit of 10,000 characters."

    execution_scope: dict[str, object] = {
        "math": math,
        "__builtins__": dict(SAFE_BUILTINS),
    }

    try:
        parsed_ast = ast.parse(cleaned_code)
        for node in ast.walk(parsed_ast):
            if isinstance(node, ast.While):
                return (
                    "Error (SafetyRestriction): 'while' loops are restricted in python_calculator "
                    "to prevent infinite execution. Use direct formulas, for-loops, or math functions."
                )
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                return (
                    "Error (SafetyRestriction): 'import' statements are restricted in python_calculator. "
                    "The 'math' module is pre-imported."
                )
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
                if isinstance(node.right, ast.Constant) and isinstance(node.right.value, (int, float)) and node.right.value > 10000:
                    return "Error (SafetyRestriction): Exponent too large (> 10000) to prevent CPU resource exhaustion."

        if not parsed_ast.body:
            return "Executed successfully (empty statement)."

        trailing_expr: Optional[ast.Expression] = None
        if isinstance(parsed_ast.body[-1], ast.Expr):
            trailing_expr = ast.Expression(body=parsed_ast.body[-1].value)
            parsed_ast.body.pop()

        def _execute_sandbox() -> tuple[str, Optional[object]]:
            cap = io.StringIO()
            with contextlib.redirect_stdout(cap):
                if parsed_ast.body:
                    exec_code = compile(parsed_ast, filename="<calculator>", mode="exec")
                    exec(exec_code, execution_scope)

                res = None
                if trailing_expr is not None:
                    eval_code = compile(trailing_expr, filename="<calculator>", mode="eval")
                    res = eval(eval_code, execution_scope)
            return cap.getvalue().strip(), res

        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_execute_sandbox)
            try:
                captured_stdout, eval_result = future.result(timeout=5.0)
            except concurrent.futures.TimeoutError:
                return "Error (TimeoutError): Execution timed out after 5.0s."

        if captured_stdout and eval_result is not None:
            return f"{captured_stdout}\n{eval_result}"
        elif captured_stdout:
            return captured_stdout
        elif eval_result is not None:
            return str(eval_result)
        else:
            return "Executed successfully (no output)."

    except Exception as exc:
        return f"Error ({type(exc).__name__}): {exc}"
