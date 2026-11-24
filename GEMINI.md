# Project Context: Industrial Spec & BOM Auditor Agent

## 1. Objective & Architecture
Autonomous, code-gated LLM agent designed to audit industrial automation hardware specifications, perform thermal/electrical calculations, and verify Bill-of-Materials (BOM) compliance across multi-revision engineering documentation.

- **Core Stack:** Python 3.12+, official `google-genai` SDK (`genai.Client`), Pydantic v2, PyMuPDF (`fitz`).
- **No Heavy Frameworks:** Do NOT use LangChain, LlamaIndex, or CrewAI. Build an explicit, observable `while` loop with manual tool dispatch.
- **Model Configuration:** All primary and fallback model names (e.g., `MODEL_NAME`, `FALLBACK_MODELS`) and API keys (`GEMINI_API_KEY`) must be loaded strictly from `.env`. Never hardcode model identifiers or secrets in `src/`.

## 2. Core Engineering Rules

### Rule 1: Zero Mental Math
- Never compute arithmetic, derating curves, percentage drops, or electrical formulas in raw text generation.
- Every numerical calculation must be executed deterministically via the `python_calculator` tool.
- Calculations must adhere to sandbox boundaries: no `import` statements (the `math` module is pre-imported), no `while` loops, code <= 10,000 characters, and exponents <= 10,000 to prevent CPU exhaustion. Execution times out after 5.0s.

### Rule 2: Revision Awareness & Hierarchy
- Industrial documentation includes superseding revisions (`Errata`, `Rev 2`, `ECN`, `Amendment`).
- Always inspect available files via `list_documents()` first to detect `[SUPERSEDING REVISION]` flags.
- Whenever a base specification document (`Rev 1` / `Datasheet`) is consulted, any superseding revision or errata in the repository must also be checked before concluding.
- Bills of Materials (BOM) may be supplied as CSV or Excel (`.xlsx`) files. Inspect using `read_csv` or `read_excel_bom` (targeting specific sheets where applicable).

### Rule 3: No Dataset Hardcoding (Universal Validation)
- Never hardcode specific filenames, product IDs, or expected values from `data/docs/` inside `src/`.
- All validation rules, superseding revision checks, and citation existence verifications in `src/validator.py` must dynamically inspect the target directory (`docs_dir`) at runtime.

### Rule 4: Manual Tool-Call Loop (Disable AFC)
- Always set `automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)` in `GenerateContentConfig`.
- Every tool execution must pass through the explicit `while` loop in `src/agent.py` (capped at 12 steps) so that `called_tools` maintains a complete, deterministic audit trail.

### Rule 5: Audit Completeness & Verifiable Citations
- Final outputs must strictly conform to the Pydantic `AuditResponse` schema (`value`, `compliant`, `unit`, `source_doc`, `page_number`, `reasoning`).
- When answering compliance/audit questions (`compliant: true/false`), always populate both `compliant` and the calculated numerical `value` (with `unit`) used to verify compliance.
- `source_doc` must match an actual file in `docs_dir`, and `page_number` must be a valid 1-indexed integer (`>= 1`).

### Rule 6: Large Document Context Protection & Query Specificity
- Multi-page manuals and international standards (100+ to 500+ pages) must never be queried with broad, single-word keywords (e.g., "motor", "voltage", "current") or `query="ALL"`.
- Queries in `search_pdf` must use high-specificity technical identifiers: exact table/figure numbers (e.g., `Fig. G12`, `Table B.52.14`), parameter codes (e.g., `T1-13`, `A1-02`), standard clauses, or exact product/ferrule part numbers.
- Always heed `[Note: ... lower-ranked pages omitted]` warnings. If the top results do not contain the target specification, refine the search query with additional co-occurring technical tokens rather than expanding page limits.
- When `search_pdf` outputs `[Structured Table N]` blocks, prioritize these Markdown tables over raw text for extracting tabular data (e.g. conductor ampacities, correction factors).

## 3. Code Quality & Workflow Standards
- Use full Python type annotations (`typing`) and clear docstrings on all tools (used directly as schemas for Gemini function calling).
- Implement exponential backoff retry logic for transient API errors (`429 RESOURCE_EXHAUSTED`, `503 UNAVAILABLE`) with fallback across `FALLBACK_MODELS`.
- Run `python3 check_integrity.py` to verify zero hardcoding, zero benchmark leakage, and proper git security before committing or concluding audits.
- Ensure all unit tests in `tests/` execute completely offline in < 1s via `pytest`, maintaining zero external network or compiled binary dependencies.
- Never commit `.env`, `.venv/`, or `__pycache__/` to Git.