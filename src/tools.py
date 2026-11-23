"""Deterministic engineering tools for document analysis, PDF search, CSV inspection, and calculation.

These tools are formatted for use with the official google-genai SDK function calling.
"""

from __future__ import annotations

import ast
import contextlib
import csv
import io
import math
import os
from pathlib import Path
import re
import sys
from typing import Final, List, Optional
import warnings

# Suppress PyMuPDF deprecation warning if fitz is imported
with warnings.catch_warnings():
    warnings.filterwarnings("ignore", category=FutureWarning, module="fitz")
    import fitz  # PyMuPDF

__all__: Final[List[str]] = [
    "list_documents",
    "search_pdf",
    "read_csv",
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
        r"\b(errata|rev\s*[2-9]|revision\s*[2-9]|ecn|amendment|supersedes|superseding)\b",
        re.IGNORECASE,
    )
    document_summaries: List[str] = []

    for entry in entries:
        if not entry.is_file():
            continue

        filename = entry.name
        first_lines: List[str] = []

        if filename.lower().endswith(".pdf"):
            try:
                with fitz.open(entry) as doc:
                    lines: List[str] = []
                    for page in doc:
                        text = page.get_text()
                        for line in text.splitlines():
                            cleaned = line.strip()
                            if cleaned:
                                lines.append(cleaned)
                                if len(lines) == 3:
                                    break
                        if len(lines) == 3:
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
                            if len(lines) == 3:
                                break
                    first_lines = lines
            except Exception as exc:
                first_lines = [f"[Error reading file: {exc}]"]

        header_text = " ".join(first_lines)
        scan_target = f"{filename} {header_text}"
        is_superseding = bool(supersede_pattern.search(scan_target))

        flag = " [SUPERSEDING REVISION]" if is_superseding else ""
        lines_repr = [f"- {filename}{flag}"]
        for idx, line in enumerate(first_lines, start=1):
            lines_repr.append(f"  Line {idx}: {line}")
        if not first_lines:
            lines_repr.append("  (No text found)")

        document_summaries.append("\n".join(lines_repr))

    return "\n\n".join(document_summaries)


def search_pdf(filename: str, query: str) -> str:
    """Searches a PDF document page-by-page using fitz (PyMuPDF) or retrieves full text.

    Performs a case-insensitive search across every page of the given PDF file.
    Returns the page numbers and extracted text of matching pages. If query is 'ALL',
    returns the complete content of all pages in the PDF.

    Args:
        filename: Name or path of the PDF file (e.g., 'datasheet.pdf').
        query: Case-insensitive search keyword/phrase, or 'ALL' to dump the entire document.

    Returns:
        Formatted string containing matching page numbers and their contents,
        or an error message if the file is not found or no matches exist.
    """
    resolved_path = _resolve_document_path(filename)
    if resolved_path is None:
        return f"Error: PDF file '{filename}' not found."

    try:
        with fitz.open(resolved_path) as doc:
            if len(doc) == 0:
                return f"Document '{filename}' is empty."

            is_all_query = (query.strip().upper() == "ALL")
            lower_query = query.lower()
            matching_pages: List[str] = []

            for page_index, page in enumerate(doc):
                page_number = page_index + 1
                page_text = page.get_text()
                if is_all_query or (lower_query in page_text.lower()):
                    matching_pages.append(f"--- Page {page_number} ---\n{page_text.strip()}")

            if not matching_pages:
                return f"No matches found for '{query}' in '{filename}'."

            return "\n\n".join(matching_pages)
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

    stdout_capture = io.StringIO()
    execution_scope: dict[str, object] = {
        "math": math,
        "__builtins__": dict(SAFE_BUILTINS),
    }

    try:
        parsed_ast = ast.parse(cleaned_code)
        for node in ast.walk(parsed_ast):
            if isinstance(node, ast.While):
                return "Error (SafetyRestriction): 'while' loops are restricted in python_calculator to prevent infinite execution. Use direct formulas, for-loops, or math functions."

        if not parsed_ast.body:
            return "Executed successfully (empty statement)."

        trailing_expr: Optional[ast.Expression] = None
        if isinstance(parsed_ast.body[-1], ast.Expr):
            trailing_expr = ast.Expression(body=parsed_ast.body[-1].value)
            parsed_ast.body.pop()

        with contextlib.redirect_stdout(stdout_capture):
            if parsed_ast.body:
                exec_code = compile(parsed_ast, filename="<calculator>", mode="exec")
                exec(exec_code, execution_scope)

            eval_result: Optional[object] = None
            if trailing_expr is not None:
                eval_code = compile(trailing_expr, filename="<calculator>", mode="eval")
                eval_result = eval(eval_code, execution_scope)

        captured_stdout = stdout_capture.getvalue().strip()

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
