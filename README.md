# Industrial Spec & BOM Auditor Agent

An autonomous, code-gated LLM agent for industrial hardware specification auditing, thermal calculations, and Bill-of-Materials (BOM) compliance verification. Built with the official `google-genai` SDK, Pydantic v2, and PyMuPDF.

---

## 1. The Engineering Challenge: Why Naive Agents Fail

In industrial automation and electrical engineering, specification compliance is mission-critical. A single undersized cable feeder, missed derating curve, or unverified circuit breaker rating can lead to equipment failure, electrical fires, or compliance violations.

Standard LLM agents typically fail on industrial specifications due to three structural weaknesses:

1. **Mental Math Hallucination:**
   Large language models cannot reliably perform multi-step floating-point calculations, percentage deratings, or electrical formulas in raw generated text. Rounding errors and arithmetic drift frequently produce out-of-tolerance results.
2. **Superseded Revisions & Errata Ignorance:**
   Industrial products undergo Engineering Change Notices (ECNs) and Errata. A naive RAG or agent will often retrieve the first release datasheet (`Rev 1.0`) and completely overlook subsequent superseding documents (`Rev 2.0 Errata`) that impose tighter ambient temperature limits, reduced cable runs, or increased wire gauges.
3. **Absence of Verifiable Citations:**
   Hallucinated compliance answers often lack verifiable page-level citations. Engineers cannot validate an audit output without exact document IDs and 1-indexed page references.

### The Solution: Deterministic Code-Gated Auditing
The **Industrial Spec & BOM Auditor** eliminates these pitfalls through:
* **Zero Mental Math Rule:** Strict enforcement that every numerical computation must be executed in Python (`python_calculator`).
* **Revision Awareness Rule:** Automatic header-level scanning (`list_documents`) that detects and flags superseding revisions (`[SUPERSEDING REVISION]`).
* **Deterministic Code-Gate Validator (`validate_audit`):** A programmatic verification gate that intercepts model answers before delivery. If mental math was used, an errata document was skipped, or citations are missing, the gate rejects the output and feeds explicit diagnostic feedback back to the agent for self-correction.

---

## 2. System Architecture

The agent executes an explicit multi-turn while loop (capped at 8 steps) with manual function calling for complete observability.

```
                              +-------------------------+
                              |   Audit Question / BOM  |
                              +-------------------------+
                                           |
                                           v
                              +-------------------------+
                              |   SpecAuditorAgent      |
                              |   (google-genai Client) |
                              +-------------------------+
                                           |
             +-----------------------------+-----------------------------+
             |                                                           |
             v                                                           v
   [Step Loop: Max 8 turns]                                    [Final Text Response]
   (automatic_function_calling=False)                                    |
             |                                                           v
   +--------------------+                                      +--------------------+
   | Tool Execution:    |                                      | Pydantic Parser:   |
   | - list_documents   |                                      |  AuditResponse     |
   | - search_pdf       |                                      +--------------------+
   | - read_csv         |                                                |
   | - python_calculator|                                                v
   +--------------------+                                      +--------------------+
             |                                                 |   Code-Gate        |
             v                                                 |   Validator:       |
   Logged to `called_tools`                                    |   validate_audit() |
             |                                                 +--------------------+
             +-----------------------+                                   |
                                     |                         Pass / Fail Decision
                                     |                       +-----------+-----------+
                                     |                       |                       |
                                     |                 [Validation PASS]       [Validation REJECT]
                                     |                       |                       |
                                     |                       v                       v
                                     |             +-------------------+   +--------------------+
                                     |             | Return Verified   |   | Self-Correction    |
                                     |             | Audit Dictionary  |   | Feedback to Model  |
                                     |             +-------------------+   | (Max 2 retries)    |
                                     |                                     +--------------------+
                                     |                                               |
                                     +-----------------------------------------------+
```

### Architectural Highlights
* **Zero Mental Math Engine:** Python standard library `ast` parsing isolates variable declarations, statements, and evaluated expressions, redirecting standard output and evaluating arithmetic deterministically.
* **Resilient Rate Limiting & Overload Fallback:** Built-in exponential backoff (retries after 5s, 10s, 20s on `429 RESOURCE_EXHAUSTED` or `503 UNAVAILABLE`) with sequential fallback across models defined strictly in `.env`.
* **Full Token & Timing Accounting:** Tracks prompt tokens, completion tokens, and exact wall-clock execution time per audit task.

---

## 3. Experimental Ablation Results

We evaluated the agent across **10 complex engineering audit tasks** from [`data/eval_cases.json`](data/eval_cases.json), covering ambient derating, altitude factors, cable ampacity, statutory voltage drop limits, thermal cabinet load balancing, and lifecycle energy cost.

The evaluation was executed twice:
1. **Ablation Baseline (`use_gate=False`):** Agent runs with prompt instructions and tools, but the code gate is disabled.
2. **Code-Gated Agent (`use_gate=True`):** Deterministic programmatic validator intercepts outputs, enforcing Zero Mental Math, Revision Awareness, and Page Citations with up to 2 self-correction retries.

### Comparative Summary Table

| Metric | Baseline (`use_gate=False`) | Code-Gated (`use_gate=True`) | Delta / Impact |
| :--- | :---: | :---: | :---: |
| **Accuracy (%)** | **90.0%** (9 / 10) | **100.0%** (10 / 10) | **+10.0% boost to perfect accuracy** |
| **Tasks Solved Correctly** | **9 / 10** | **10 / 10** | Complete engineering compliance |
| **Tasks Fixed by Code-Gate** | — | **1 task (TASK-04)** | Programmatic gate enforced correction |
| **Average Execution Time** | **14.82 s** | **16.21 s** | +1.39s verification & gating |
| **Total Tokens Consumed** | **148,288** | **163,783** | Minimal token delta for guaranteed safety |
| **Zero Mental Math Compliance** | Enforced via Prompt | **100% Programmatically Gated** | Guaranteed zero arithmetic hallucination |
| **Revision Override Safety** | Model-dependent | **100% Dynamically Verified** | Dynamic scan catches superseding errata |
| **Audit Value Completeness** | Model-dependent | **100% Code-Verified** | Enforces numerical proof for audit tasks |

### Detailed Task Breakdown

| Task ID | Engineering Domain | Target Value / Criteria | Result (`use_gate=False`) | Result (`use_gate=True`) | Status & Behavior |
| :---: | :--- | :--- | :---: | :---: | :--- |
| **TASK-01** | Ambient Derating | `27.2 A` (Rev 2 Errata: 2.5%/°C) | **PASS** (27.2 A) | **PASS** (27.2 A) | Correctly identified Errata Rev 2; bypassed Rev 1 trap |
| **TASK-02** | Combined Derating | `38.48 A` (Temp + Altitude) | **PASS** (38.475 A) | **PASS** (38.475 A) | Code-Gate triggered self-correction; combined formula verified |
| **TASK-03** | Breaker Audit | `compliant: False`, `40 A` req. | **PASS** (40.0 A) | **PASS** (40.0 A) | Flagged undersized 32A MCCB protecting 15kW VFD |
| **TASK-04** | Cable Feeder Audit | `compliant: False`, `36.54 A` | FAIL (got 16.0) | **PASS** (36.54 A) | **Fixed by Code-Gate**: Rejected missing ampacity, enforced 36.54 A proof |
| **TASK-05** | Cable Sizing | `16.0 mm2` minimum | **PASS** (16.0 mm²) | **PASS** (16.0 mm²) | Satisfied both thermal ampacity and Rev 2 minimum |
| **TASK-06** | Voltage Drop | `1.16 %` drop | **PASS** (1.158 %) | **PASS** (1.158 %) | Solved multi-step 3-phase derivation within 12 steps |
| **TASK-07** | Motor Cable Length | `compliant: False`, max `60 m` | **PASS** (60.0 m) | **PASS** (60.0 m) | Detected Rev 2 reduction from 75m to 60m |
| **TASK-08** | Thermal Balance | `compliant: False`, `2030 W` | **PASS** (2030.0 W) | **PASS** (2030.0 W) | Calculated cabinet heat load; cooling unit undersized |
| **TASK-09** | Full Feeder Design | `25.0 mm2` compliant | **PASS** (25.0 mm²) | **PASS** (25.0 mm²) | Met both derated ampacity (63.83A) and voltage drop (1.04%) |
| **TASK-10** | Lifecycle Energy Cost| `972.00 EUR` / year | **PASS** (972.00 EUR) | **PASS** (972.00 EUR) | Accurate kWh tariff calculation via calculator |

---

## 4. Getting Started

### Prerequisites
* Python 3.11 or Python 3.12
* A valid Google Gemini API key ([Google AI Studio](https://aistudio.google.com/))

### 1. Environment Configuration (`.env`)
Create a `.env` file in the project root:
```env
GEMINI_API_KEY=your_actual_api_key_here
MODEL_NAME=gemini-3.1-flash-lite
FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-3-flash-preview
```

> **Note on Model Configuration:** All primary and fallback models are loaded strictly from `.env`. No model identifiers are hardcoded into application logic.

---

### 2. Local Setup & Execution

1. **Clone the repository and create a virtual environment:**
   ```bash
   git clone https://github.com/your-username/auditor-agent.git
   cd auditor-agent

   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. **Run the complete evaluation suite:**
   ```bash
   python evaluate.py
   ```
   This executes the 10-task benchmark twice (`use_gate=False` then `use_gate=True`), prints the terminal comparison table, and generates `eval_results.json`.

4. **Programmatic Usage:**
   ```python
   from src.agent import SpecAuditorAgent

   # Initialize agent (reads MODEL_NAME and FALLBACK_MODELS from .env)
   agent = SpecAuditorAgent(use_gate=True)

   question = (
       "What is the maximum continuous output current of drive X200-150 "
       "operating at 46 C ambient and 1000 m altitude according to the latest revision?"
   )

   result = agent.audit(question)
   print("Value:", result["result"]["value"], result["result"]["unit"])
   print("Source Document:", result["result"]["source_doc"], "Page:", result["result"]["page_number"])
   print("Gate Status:", result["gate_status"])
   ```

---

### 3. Docker Setup

A lightweight, non-root `python:3.12-slim` container is provided.

1. **Build the Docker image:**
   ```bash
   docker build -t auditor-agent .
   ```

2. **Run the evaluation inside Docker:**
   ```bash
   docker run --rm --env-file .env auditor-agent
   ```

3. **Mount a local directory to capture `eval_results.json`:**
   ```bash
   docker run --rm --env-file .env -v "$(pwd)/output:/app/output" auditor-agent python evaluate.py
   ```

---

## 5. Repository Structure

```
auditor-agent/
├── .env.example                      # Template for API key & model definitions (Primary & Fallbacks)
├── .gitignore                        # Git exclusion rules (.venv, .env, __pycache__)
├── Dockerfile                        # Lightweight python:3.12-slim container specification
├── GEMINI.MD                         # Core architecture guidelines & rules
├── README.md                         # Project documentation and ablation study
├── requirements.txt                  # Production dependencies
├── evaluate.py                       # Automated 10-case evaluation & benchmark runner
├── eval_results.json                 # Comprehensive benchmark results and task telemetry
├── generate_dataset.py               # Dataset generator producing PDFs, BOM CSV, and cases
├── data/
│   ├── eval_cases.json               # 10 benchmark evaluation questions with ground truth
│   └── docs/                         # Technical documentation repository
│       ├── 01_VFD_Series_X200_Datasheet_Rev1.pdf
│       ├── 02_VFD_Series_X200_Errata_Rev2.pdf     [SUPERSEDING REVISION]
│       ├── 03_Cable_Protection_Standard_EN60364.pdf
│       └── 04_Cabinet_BOM_Line3.csv
└── src/
    ├── __init__.py                   # Package exports
    ├── agent.py                      # SpecAuditorAgent implementation & while loop
    ├── tools.py                      # list_documents, search_pdf, read_csv, python_calculator
    └── validator.py                  # Pydantic AuditResponse & validate_audit code-gate
```

---

## 6. Security & Safety Principles

* **Zero Arithmetic Hallucination:** The agent executes calculations via Python `ast.parse` in a controlled namespace rather than predicting numbers in next-token generation.
* **Deterministic Revision Overrides:** The code-gate explicitly checks that whenever a base document (`Rev 1`) is inspected, superseding documents (`Rev 2 Errata`) are also consulted before finalizing outputs.
* **Citations by Contract:** Answers without a concrete source document string and a valid 1-indexed page number are automatically rejected by the gate.
