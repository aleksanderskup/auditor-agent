"""Validation module for Industrial Spec & BOM Auditor.

Provides Pydantic response models and deterministic gate validation rules
to ensure calculations use python_calculator, superseded revisions are checked,
and page citations are present.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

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


def _tool_accessed_file(tool_call: Dict[str, Any], keywords: List[str]) -> bool:
    """Helper to detect if a tool call inspected a document matching keywords."""
    args = tool_call.get("args") or tool_call.get("arguments") or {}
    if isinstance(args, dict):
        for val in args.values():
            if isinstance(val, str):
                val_lower = val.lower()
                if any(kw.lower() in val_lower for kw in keywords):
                    return True
    elif isinstance(args, str):
        args_lower = args.lower()
        if any(kw.lower() in args_lower for kw in keywords):
            return True
    return False


def validate_audit(
    response: AuditResponse,
    question: str,
    called_tools: List[Dict[str, Any]],
) -> Tuple[bool, str]:
    """Validates the audit response against engineering rules.

    The validation gate rejects the response (returns False and an actionable error
    message for model self-correction) if:
    1. The question contains numeric values, but called_tools contains no calls
       to 'python_calculator' (Zero Mental Math rule).
    2. Rev 1 ('01_VFD_Series_X200_Datasheet_Rev1.pdf') was accessed in called_tools,
       but superseding file '02_VFD_Series_X200_Errata_Rev2.pdf' was NOT checked
       (Revision Awareness rule).
    3. 'compliant' is not None (an audit task), but 'value' is None (Audit verification rule).
    4. 'source_doc' is missing or empty, or 'page_number' < 1 (Citations rule).

    Args:
        response: Parsed AuditResponse from the model.
        question: Original audit question posed to the agent.
        called_tools: List of logged tool call dictionaries during agent execution.

    Returns:
        Tuple of (is_valid: bool, error_message: str). If valid, error_message is empty.
    """
    # 1. Zero Mental Math rule
    # Check if question contains any digits
    has_numbers = bool(re.search(r"\d", question))
    if has_numbers:
        has_calculator_call = any(
            call.get("name") == "python_calculator" or call.get("tool") == "python_calculator"
            for call in called_tools
        )
        if not has_calculator_call:
            return (
                False,
                "Code-Gated Validation Error [Zero Mental Math]: "
                "The question contains numerical parameters, but 'python_calculator' was never called. "
                "Per engineering rules, mental arithmetic in text is strictly forbidden. "
                "You must execute all arithmetic operations and formula calculations via 'python_calculator'.",
            )

    # 2. Revision Awareness rule
    # If Rev 1 was accessed, Rev 2 Errata MUST also be checked
    rev1_keywords = ["01_VFD_Series_X200_Datasheet_Rev1.pdf", "Datasheet_Rev1", "Rev1"]
    rev2_keywords = ["02_VFD_Series_X200_Errata_Rev2.pdf", "Errata_Rev2", "Rev2"]

    rev1_accessed = any(_tool_accessed_file(call, rev1_keywords) for call in called_tools)
    rev2_checked = any(_tool_accessed_file(call, rev2_keywords) for call in called_tools)

    if rev1_accessed and not rev2_checked:
        return (
            False,
            "Code-Gated Validation Error [Revision Awareness]: "
            "'01_VFD_Series_X200_Datasheet_Rev1.pdf' was consulted, but superseding file "
            "'02_VFD_Series_X200_Errata_Rev2.pdf' was not checked. "
            "Rev 2 contains critical errata and supersedes Rev 1 specifications. "
            "You must check '02_VFD_Series_X200_Errata_Rev2.pdf' before concluding.",
        )

    # 3. Compliance audit completeness rule (Audit tasks require numerical value verification)
    if response.compliant is not None and response.value is None:
        return (
            False,
            "Code-Gated Validation Error [Audit Verification]: "
            "Audit tasks require both 'compliant' (bool) and the calculated numerical 'value' (float) for verification.",
        )

    # 4. Code-Gated Citations rule
    if not response.source_doc or not str(response.source_doc).strip():
        return (
            False,
            "Code-Gated Validation Error [Page Citations]: "
            "'source_doc' is missing or empty. You must cite the exact source document "
            "(e.g., '02_VFD_Series_X200_Errata_Rev2.pdf', '03_Cable_Protection_Standard_EN60364.pdf', "
            "or '04_Cabinet_BOM_Line3.csv').",
        )

    if response.page_number is None or response.page_number < 1:
        return (
            False,
            f"Code-Gated Validation Error [Page Citations]: "
            f"'page_number' must be an integer >= 1 (received: {response.page_number}). "
            "You must cite the specific 1-indexed page number from the source document.",
        )

    return (True, "")
