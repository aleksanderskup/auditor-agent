"""Validation module for Industrial Spec & BOM Auditor.

Provides Pydantic response models and deterministic, dataset-agnostic gate validation rules
to ensure calculations use python_calculator, superseded revisions are checked dynamically,
audit tasks contain numerical values, and page citations match actual files on disk.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import warnings

try:
    from pydantic import BaseModel, Field
except (ImportError, Exception):  # pragma: no cover
    # Pure Python fallback for environments without compiled pydantic_core (e.g. sandboxes)
    class BaseModel:  # type: ignore
        """Fallback BaseModel replicating Pydantic v2 interface."""

        def __init__(self, **data: Any) -> None:
            annotations = getattr(self.__class__, "__annotations__", {})
            for field in annotations:
                default_val = getattr(self.__class__, field, None)
                setattr(self, field, data.get(field, default_val))
            for k, v in data.items():
                setattr(self, k, v)

        def model_dump(self) -> Dict[str, Any]:
            annotations = getattr(self.__class__, "__annotations__", {})
            return {k: getattr(self, k, None) for k in annotations}

        @classmethod
        def model_validate(cls, data: Dict[str, Any]) -> Any:
            return cls(**data)


class AuditResponse(BaseModel):
    """Structured audit response model required for all spec audit questions.

    Attributes:
        value: Numerical result of calculation/derating (or None if boolean check).
        compliant: Boolean compliance status (True/False, or None if pure calculation).
        unit: Unit of measure (e.g. 'A', 'mm2', 'W', '%', 'EUR', or empty string).
        source_doc: Exact filename of the cited source document.
        page_number: 1-indexed page number of the cited specification in source_doc.
        reasoning: Step-by-step technical explanation and calculation formulas.
    """

    value: Optional[float] = None
    compliant: Optional[bool] = None
    unit: str = ""
    source_doc: str = ""
    page_number: int = 0
    reasoning: str = ""


SUPERSEDING_PATTERN = re.compile(
    r"(\b(errata|rev\s*[2-9]|revision\s*[2-9]|revision\s*[c-z]|rev\s*[c-z]|ecn|supersedes|superseding|amendment|supplemental|supplement)\b|<[2-9]>)",
    re.IGNORECASE,
)

STOP_TOKENS: Set[str] = {
    "pdf", "csv", "txt", "rev1", "rev2", "rev", "r1", "r2",
    "datasheet", "errata", "ecn", "doc", "standard", "specification",
    "amendment", "version", "v1", "v2", "the", "and", "for",
}


def _extract_file_preview_lines(filepath: Path, max_lines: int = 10) -> List[str]:
    """Extracts first few non-empty text lines from a PDF or text file."""
    if not filepath.is_file():
        return []

    if filepath.name.lower().endswith(".pdf"):
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=FutureWarning)
                import fitz
            with fitz.open(filepath) as doc:
                lines: List[str] = []
                for page in doc:
                    text = page.get_text()
                    for line in text.splitlines():
                        cleaned = line.strip()
                        if cleaned:
                            lines.append(cleaned)
                            if len(lines) >= max_lines:
                                return lines
                return lines
        except Exception:
            return []
    else:
        try:
            lines = []
            with filepath.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    cleaned = line.strip()
                    if cleaned:
                        lines.append(cleaned)
                        if len(lines) >= max_lines:
                            return lines
            return lines
        except Exception:
            return []


def _is_superseding_file(filepath: Path) -> bool:
    """Dynamically checks if a file is a superseding document from its name, metadata, and header lines."""
    preview_lines = _extract_file_preview_lines(filepath, max_lines=10)
    meta_parts: List[str] = []
    if filepath.name.lower().endswith(".pdf") and filepath.is_file():
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=FutureWarning)
                import fitz
            with fitz.open(filepath) as doc:
                meta = doc.metadata or {}
                for k in ("title", "subject", "author"):
                    if meta.get(k):
                        meta_parts.append(str(meta[k]))
        except Exception:
            pass
    content_to_scan = f"{filepath.name} {' '.join(meta_parts)} {' '.join(preview_lines)}"
    return bool(SUPERSEDING_PATTERN.search(content_to_scan))


def _extract_meaningful_tokens(name: str) -> Set[str]:
    """Tokenizes a filename or title into significant semantic identifiers, ignoring pure digits."""
    raw_tokens = re.split(r"[_.\-\s]+", name.lower())
    return {
        t for t in raw_tokens
        if t and not t.isdigit() and t not in STOP_TOKENS and len(t) > 1
    }


def _extract_document_tokens(target: Union[Path, str]) -> Set[str]:
    """Extracts semantic tokens from filename and, if a file exists, its PDF title metadata."""
    target_path = Path(target) if not isinstance(target, Path) else target
    tokens = _extract_meaningful_tokens(target_path.name)
    if target_path.is_file() and target_path.name.lower().endswith(".pdf"):
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=FutureWarning)
                import fitz
            with fitz.open(target_path) as doc:
                meta = doc.metadata or {}
                title = meta.get("title")
                if title:
                    tokens.update(_extract_meaningful_tokens(title))
                subject = meta.get("subject")
                if subject:
                    tokens.update(_extract_meaningful_tokens(subject))
        except Exception:
            pass
    return tokens


def _are_documents_associated(base: Union[Path, str], superseding: Union[Path, str]) -> bool:
    """Determines dynamically if a superseding document is associated with a base document."""
    tokens_base = _extract_document_tokens(base)
    tokens_super = _extract_document_tokens(superseding)
    overlap = tokens_base.intersection(tokens_super)
    return len(overlap) >= 1 and any(len(t) >= 3 for t in overlap)


def _file_was_inspected(called_tools: List[Dict[str, Any]], filename: str) -> bool:
    """Checks if a specific file was targeted or accessed in file-reading tools (search_pdf, read_csv)."""
    fn_lower = filename.lower()
    fn_stem = Path(filename).stem.lower()

    FILE_READING_TOOLS = {"search_pdf", "read_csv", "read_excel_bom"}

    for call in called_tools:
        tool_name = call.get("name") or call.get("tool") or ""
        if tool_name not in FILE_READING_TOOLS:
            continue

        args = call.get("args") or call.get("arguments") or {}
        if isinstance(args, dict):
            for val in args.values():
                if isinstance(val, str):
                    val_lower = val.lower()
                    if fn_lower in val_lower or fn_stem in val_lower:
                        return True
        elif isinstance(args, str):
            args_lower = args.lower()
            if fn_lower in args_lower or fn_stem in args_lower:
                return True
    return False


def _resolve_docs_path(docs_dir: str) -> Path:
    """Resolves the documents directory path reliably."""
    direct_path = Path(docs_dir)
    if direct_path.is_dir():
        return direct_path

    repo_path = Path(__file__).resolve().parent.parent / docs_dir
    if repo_path.is_dir():
        return repo_path

    return direct_path


def validate_audit(
    response: AuditResponse,
    question: str,
    called_tools: List[Dict[str, Any]],
    docs_dir: Optional[str] = None,
) -> Tuple[bool, str]:
    """Validates an audit response dynamically without hardcoded document names.

    The validation gate rejects the response (returns False and an actionable error
    message for model self-correction) if:
    1. Zero Mental Math: The question contains numeric parameters, but called_tools contains
       no calls to 'python_calculator'.
    2. Dynamic Revision Awareness: The agent opened a document, but a dynamically
       discovered superseding revision/errata file in docs_dir was not inspected.
    3. Audit Verification Completeness: The question is an audit verification ('compliant' is not None),
       but 'value' is None. Both are required for technical audit verification.
    4. Code-Gated Citations: 'source_doc' does not physically exist on disk in docs_dir,
       or 'page_number' < 1. Available files in docs_dir are dynamically listed on failure.

    Args:
        response: Parsed AuditResponse from the model.
        question: Original audit question posed to the agent.
        called_tools: List of logged tool call dictionaries during agent execution.
        docs_dir: Directory path containing the target engineering documents.
                  If None, loaded from DOCS_DIR environment variable (default: 'data/docs').

    Returns:
        Tuple of (is_valid: bool, error_message: str). If valid, error_message is empty.
    """
    effective_docs_dir = docs_dir or os.getenv("DOCS_DIR", "data/docs")
    docs_path = _resolve_docs_path(effective_docs_dir)

    # 1. Zero Mental Math rule
    has_numbers = bool(re.search(r"\d", question)) or (response.value is not None)
    if has_numbers:
        # Require at least one successful call to python_calculator
        successful_calc_calls = [
            call for call in called_tools
            if (call.get("name") == "python_calculator" or call.get("tool") == "python_calculator")
            and call.get("success", True)
        ]
        if not successful_calc_calls:
            return (
                False,
                "Code-Gated Validation Error [Zero Mental Math]: "
                "The question contains numerical parameters or a numerical value was produced, "
                "but no successful call to 'python_calculator' was logged. "
                "Per engineering rules, mental arithmetic in text is strictly forbidden. "
                "You must execute all arithmetic operations and formula calculations via 'python_calculator'.",
            )

        # Check whether any successful call's output contains the calculated number (with tolerance)
        # OR returned a non-empty result without error.
        has_valid_output = False
        for call in successful_calc_calls:
            out_str = str(call.get("output", "")).strip()
            if not out_str or any(out_str.startswith(err_pfx) for err_pfx in ("Error:", "Syntax Error:", "Runtime Error:")):
                continue

            if response.value is not None:
                found_numbers = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", out_str)
                for num_str in found_numbers:
                    try:
                        val_f = float(num_str)
                        if abs(val_f - float(response.value)) <= max(0.05, 0.02 * abs(float(response.value))):
                            has_valid_output = True
                            break
                    except ValueError:
                        pass
                if has_valid_output:
                    break
                if not any(out_str.startswith(err_pfx) for err_pfx in ("Error", "Syntax Error", "Runtime Error")):
                    has_valid_output = True
                    break
            else:
                if not any(out_str.startswith(err_pfx) for err_pfx in ("Error", "Syntax Error", "Runtime Error")):
                    has_valid_output = True
                    break

        if not has_valid_output:
            return (
                False,
                "Code-Gated Validation Error [Zero Mental Math]: "
                "'python_calculator' was called but failed or returned no valid mathematical output. "
                "Ensure arithmetic expressions evaluate successfully without runtime errors.",
            )

    # 2. Dynamic Revision Awareness rule
    if docs_path.is_dir():
        all_doc_files = sorted([p for p in docs_path.iterdir() if p.is_file()], key=lambda p: p.name)
        superseding_doc_files = [p for p in all_doc_files if _is_superseding_file(p)]

        for doc in all_doc_files:
            # If the agent consulted or cited this document
            if _file_was_inspected(called_tools, doc.name) or (doc.name.lower() in str(response.source_doc or "").lower()):
                # Check for dynamically associated superseding revisions in docs_dir
                for sup_doc in superseding_doc_files:
                    if sup_doc.name != doc.name and _are_documents_associated(doc, sup_doc):
                        if not _file_was_inspected(called_tools, sup_doc.name):
                            return (
                                False,
                                f"Code-Gated Validation Error [Revision Awareness]: "
                                f"'{doc.name}' was consulted, but superseding revision file "
                                f"'{sup_doc.name}' was not checked. "
                                f"Superseding revisions contain critical errata/ECNs and override conflicting specifications. "
                                f"You must inspect '{sup_doc.name}' before concluding.",
                            )

    # 3. Compliance audit completeness rule (Audit tasks require numerical value verification)
    if response.compliant is not None and response.value is None:
        return (
            False,
            "Code-Gated Validation Error [Audit Verification]: "
            "Audit tasks require both 'compliant' (bool) and the calculated numerical 'value' (float) for verification.",
        )

    # 4. Code-Gated Citations rule (Dynamic file existence verification)
    available_filenames: List[str] = []
    if docs_path.is_dir():
        available_filenames = sorted([p.name for p in docs_path.iterdir() if p.is_file()])

    available_listing = (
        f"Available documents in '{effective_docs_dir}': {', '.join(available_filenames)}"
        if available_filenames
        else f"No documents found in directory '{effective_docs_dir}'"
    )

    if not response.source_doc or not str(response.source_doc).strip():
        return (
            False,
            f"Code-Gated Validation Error [Page Citations]: "
            f"'source_doc' is missing or empty. You must cite an existing source document. "
            f"{available_listing}.",
        )

    # Verify physical file existence on disk
    cited_name = str(response.source_doc).strip()
    resolved_file: Optional[Path] = None
    if os.path.isfile(cited_name):
        resolved_file = Path(cited_name)
    elif docs_path.is_dir() and (docs_path / cited_name).is_file():
        resolved_file = docs_path / cited_name
    elif docs_path.is_dir() and (docs_path / Path(cited_name).name).is_file():
        resolved_file = docs_path / Path(cited_name).name

    if resolved_file is None:
        if any(sep in cited_name.lower() for sep in (" and ", " & ", ",", ";")):
            return (
                False,
                f"Code-Gated Validation Error [Page Citations]: "
                f"'source_doc' contains multiple filenames ('{cited_name}'). "
                f"You must cite the single exact document on disk (such as the superseding errata/ECN) "
                f"that validates your final conclusion. {available_listing}.",
            )
        return (
            False,
            f"Code-Gated Validation Error [Page Citations]: "
            f"Cited 'source_doc' ('{cited_name}') does not exist on disk in '{effective_docs_dir}'. "
            f"{available_listing}.",
        )

    if response.page_number is None or response.page_number < 1:
        return (
            False,
            f"Code-Gated Validation Error [Page Citations]: "
            f"'page_number' must be an integer >= 1 (received: {response.page_number}). "
            f"Cite the 1-indexed page number of the verified source specification.",
        )

    if resolved_file.name.lower().endswith(".pdf"):
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=FutureWarning)
                import fitz
            with fitz.open(resolved_file) as doc:
                total_pages = len(doc)
                if response.page_number > total_pages:
                    return (
                        False,
                        f"Code-Gated Validation Error [Page Citations]: "
                        f"'page_number' ({response.page_number}) exceeds total page count ({total_pages}) "
                        f"of cited document '{resolved_file.name}'.",
                    )
        except Exception:
            pass

    return (True, "")
