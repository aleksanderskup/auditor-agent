# Project Context: Industrial Spec & BOM Auditor

## Tech Stack & Standards
- Python 3.11+, strict type hints (`typing`), Pydantic v2.
- Use the official `google-genai` SDK (`from google import genai`, `from google.genai import types`). Do NOT use deprecated `google-generativeai` or LangChain.
- Keep modules cleanly separated inside `src/`.

## Critical Engineering Rules
1. **Zero Mental Math:** The LLM agent must NEVER calculate numbers in text. Every arithmetic operation must be executed via `python_calculator`.
2. **Revision Awareness:** `list_documents` must scan headers and explicitly flag superseding files (e.g., `Errata`, `Rev 2`).
3. **Code-Gated Validation:** Before returning a final answer, `validator.py` must verify that calculations used the Python tool, revisions were checked, and page citations are present. On failure, feed the exact error back to the model for self-correction.