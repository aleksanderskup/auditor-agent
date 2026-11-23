# Industrial Spec & BOM Auditor Agent

An autonomous, code-gated LLM agent for industrial hardware specification auditing, thermal calculations, and Bill-of-Materials (BOM) compliance verification across multi-revision engineering documentation. Built with the official `google-genai` SDK, Pydantic v2, and PyMuPDF.

---

## 1. The Engineering Challenge: Why Naive Agents Fail

In industrial automation and electrical engineering, specification compliance is mission-critical. A single undersized cable feeder, missed derating curve, unverified breaking capacity, or overlooked Errata can lead to equipment failure, electrical fires, or compliance violations.

Standard LLM agents typically fail on industrial specifications due to three structural weaknesses:

1. **Mental Math Hallucination:**
   Large language models cannot reliably perform multi-step floating-point calculations, percentage deratings, or electrical formulas in raw generated text. Rounding errors and arithmetic drift frequently produce out-of-tolerance results.
2. **Superseded Revisions & Errata Ignorance:**
   Industrial products undergo Engineering Change Notices (ECNs) and Errata. A naive agent will often retrieve the first release datasheet (`Rev 1.0`) and completely overlook subsequent superseding documents (`Rev 2.0 Errata`, `Rev 3.0 ECN`) that impose tighter ambient temperature limits, reduced cable runs, high-altitude deratings, or carrier frequency reductions.
3. **Absence of Verifiable Citations:**
   Hallucinated compliance answers often lack verifiable page-level citations. Engineers cannot validate an audit output without exact document IDs and 1-indexed page references matching actual files on disk.

### The Solution: Deterministic Code-Gated Auditing
The **Industrial Spec & BOM Auditor** eliminates these pitfalls through:
* **Zero Mental Math Rule:** Strict enforcement that every numerical computation must be executed in Python (`python_calculator`).
* **Dynamic Revision Awareness Rule:** Automatic header-level scanning (`list_documents`) and runtime directory inspection that dynamically discovers and enforces superseding revisions (`[SUPERSEDING REVISION]`).
* **Deterministic Code-Gate Validator (`validate_audit`):** A programmatic verification gate that intercepts model answers before delivery. If mental math was used, an errata document was skipped, audit numerical proof is missing, or citations are invalid, the gate rejects the output and feeds explicit diagnostic feedback back to the agent for self-correction.

---

## 2. System Architecture

The agent executes an explicit multi-turn while loop (configurable via `MAX_STEPS` in `.env`, default 15) with manual function calling for complete observability.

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
   [Step Loop: Max N steps]                                    [Final Text Response]
   (automatic_function_calling=False,                                    |
    configured via MAX_STEPS in .env)                                    v
             |                                                 +--------------------+
   +--------------------+                                      | Pydantic Parser:   |
   | Tool Execution:    |                                      |  AuditResponse     |
   | - list_documents   |                                      +--------------------+
   | - search_pdf       |                                                |
   | - read_csv         |                                                v
   | - python_calculator|                                      +--------------------+
   +--------------------+                                      |   Code-Gate        |
             |                                                 |   Validator:       |
             v                                                 |   validate_audit() |
   Logged to `called_tools`                                    +--------------------+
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
                                     |             +-------------------+   | (Max N retries)    |
                                     |                                     +--------------------+
                                     |                                               |
                                     +-----------------------------------------------+
```

### Architectural Highlights
* **Zero Mental Math Engine:** Python standard library `ast` parsing isolates variable declarations, statements, and evaluated expressions, redirecting standard output and evaluating arithmetic deterministically in fresh, isolated scopes.
* **Universal Revision Radar:** Dynamically scans the document repository (`DOCS_DIR`), linking base specifications with superseding errata and ECN amendments without hardcoded document filenames.
* **Resilient Rate Limiting & Overload Fallback:** Built-in exponential backoff (retries on `429 RESOURCE_EXHAUSTED` or `503 UNAVAILABLE`) with sequential fallback across models defined strictly in `.env`.
* **Full Token & Timing Accounting:** Tracks prompt tokens, completion tokens, and exact wall-clock execution time per audit task.

---

## 3. Heavier Multi-Revision Dataset & Benchmark Results

The benchmark operates on a challenging, realistic industrial engineering dataset in `data/docs/`:
1. **`01_VFD_Series_X200_Datasheet_Rev1.pdf` (4 pages):** Base ratings, minimum cable sizes, motor cable limits, auxiliary 24V DC consumption (45W/drive), and THDi harmonics (38%).
2. **`02_VFD_Series_X200_Errata_Rev2.pdf` [SUPERSEDING REVISION] (2 pages):** Tightened ambient temperature derating (2.5%/°C above 40°C), reduced motor cable limits (60m), and mandatory 3% line reactor when prospective short-circuit $I_{sc} > 15.0\text{ kA}$.
3. **`02B_VFD_Series_X200_ECN_Rev3.pdf` [SUPERSEDING REVISION] (2 pages):** 3-tier revision chain introducing tightened high-altitude derating (1.5%/100m above 1000m) and 8.0 kHz PWM carrier switching frequency derating factor ($F_{sw} = 0.88$).
4. **`03_Cable_Protection_Standard_EN60364.pdf` (3 pages):** Base ampacities comparing Method E (perforated tray) vs Method B2 (conduit in trunking), thermal/grouping deratings, voltage drop, and breaker breaking capacity ($I_{cu} \ge I_{sc}$).
5. **`04_Cabinet_BOM_Line3.csv` (12 items):** Multi-drive lineup with mixed installation methods, breaker breaking capacities, SITOP power supplies, and PLC rack.
6. **`05_Enclosure_Thermal_Standard_IEC60890.pdf` (2 pages):** Sealed IP54 cabinet heat balance and mandatory 10% safety margin sizing rule.
7. **`06_Substation_Grid_Spec_Line3.pdf` (2 pages):** Prospective symmetrical short-circuit current ($I_{sc} = 18.2\text{ kA}$) and mandatory switchgear breaking capacity coordination.

### Comparative Benchmark Results (14 Tasks)

We evaluated the agent across **14 multi-stage engineering audit tasks** from [`data/eval_cases.json`](data/eval_cases.json) in both modes:
1. **Ablation Baseline (`use_gate=False`):** Prompt instructions and tools, but code-gate verification disabled.
2. **Code-Gated Agent (`use_gate=True`):** Programmatic validator intercepts outputs, enforcing Zero Mental Math, Revision Awareness, Audit Verification Completeness, and Page Citations.

| Metric | Baseline (`use_gate=False`) | Code-Gated (`use_gate=True`) | Delta / Impact |
| :--- | :---: | :---: | :---: |
| **Accuracy (%)** | **85.7%** (12 / 14) | **100.0%** (14 / 14) | **+14.3% boost to perfect accuracy** |
| **Tasks Solved Correctly** | **12 / 14** | **14 / 14** | Complete engineering compliance |
| **Tasks Fixed by Code-Gate** | — | **TASK-05** | Rejected missing values; forced calculation |
| **Zero Mental Math Compliance** | Model-dependent | **100% Programmatically Gated** | Guaranteed zero arithmetic hallucination |
| **Revision Override Safety** | Model-dependent | **100% Dynamically Verified** | Dynamic radar catches superseding errata/ECNs |
| **Audit Value Completeness** | Model-dependent | **100% Code-Verified** | Enforces numerical proof for compliance audits |

### Detailed Task Breakdown

| Task ID | Engineering Domain | Target Value / Criteria | Baseline (`use_gate=False`) | Code-Gated (`use_gate=True`) | Status & Behavior |
| :---: | :--- | :--- | :---: | :---: | :--- |
| **TASK-01** | Ambient Derating | `27.2 A` (Rev 2: 2.5%/°C) | **PASS** (27.2 A) | **PASS** (27.2 A) | Correctly identified Errata Rev 2; bypassed Rev 1 trap |
| **TASK-02** | Combined Derating | `37.46 A` (Rev 2 Temp + Rev 3 Alt) | **PASS** (37.46 A) | **PASS** (37.46 A) | Successfully applied 3-tier revision chain (Rev 1 -> 2 -> 3) |
| **TASK-03** | Breaker Audit | `compliant: False`, `40 A` req. | **PASS** (40.0 A) | **PASS** (40.0 A) | Flagged undersized 32A MCCB protecting 15kW VFD |
| **TASK-04** | Feeder Ampacity Audit | `compliant: False`, `36.54 A` | **PASS** (36.54 A) | **PASS** (36.54 A) | Verified Method E derating (60 * 0.87 * 0.70) |
| **TASK-05** | Cable Sizing | `16.0 mm2` minimum | FAIL (missing value) | **PASS** (16.0 mm²) | **Fixed by Code-Gate**: Rejected missing value; enforced calculation |
| **TASK-06** | Voltage Drop | `1.16 %` drop | **PASS** (1.158 %) | **PASS** (1.158 %) | Solved multi-step 3-phase derivation within step limit |
| **TASK-07** | Motor Cable Length | `compliant: False`, max `60 m` | **PASS** (60.0 m) | **PASS** (60.0 m) | Detected Rev 2 reduction from 75m to 60m |
| **TASK-08** | Lifecycle Energy Cost | `972.00 EUR` / year | **PASS** (972.00 EUR) | **PASS** (972.00 EUR) | Accurate kWh tariff calculation via calculator |
| **TASK-09** | Conduit Feeder Sizing | `50.0 mm2` (Method B2) | **PASS** (50.0 mm²) | **PASS** (50.0 mm²) | Caught lower conduit ampacity requiring 50mm² vs 25mm² |
| **TASK-10** | BOM Conduit Cable Audit | `compliant: False`, `50.56 A` | **PASS** (50.56 A) | **PASS** (50.56 A) | Verified 25mm² conduit ampacity (80 * 0.79 * 0.80) |
| **TASK-11** | Rev 3 Carrier + Alt Derating | `32.42 A` (8 kHz PWM + 1600m) | **PASS** (32.43 A) | **PASS** (32.43 A) | Applied Rev 3 ECN multi-stress derating factor |
| **TASK-12** | Breaker Breaking Capacity | `compliant: False`, `18.2 kA` | **PASS** (18.2 kA) | **PASS** (18.2 kA) | Flagged 15kA breaker on 18.2kA prospective fault busbar |
| **TASK-13** | Total Heat Load | `2726.0 W` internal dissipation | **PASS** (2726.0 W) | **PASS** (2726.0 W) | Summed drives, 24V aux power, PSUs, and PLC rack |
| **TASK-14** | Active Cooling Margin | `compliant: False`, `2998.6 W` | **PASS** (2998.6 W) | **PASS** (2998.6 W) | Checked IEC 60890 10% safety factor (2726 * 1.10) |

---

## 4. Configuration & Environment Variables (`.env`)

All runtime parameters, limits, document directories, and model identifiers are configured strictly via `.env` (template in `.env.example`). No parameters are hardcoded in application logic.

| Variable | Default Value | Description |
| :--- | :---: | :--- |
| `GEMINI_API_KEY` | *(required)* | Google Gemini API key from [Google AI Studio](https://aistudio.google.com/) |
| `MODEL_NAME` | `gemini-3.5-flash-lite` | Primary model for agent reasoning and tool dispatch |
| `FALLBACK_MODELS` | `gemini-3.1-flash-lite,gemini-3-flash-preview` | Comma-separated fallback models for 429/503/404 handling |
| `MAX_STEPS` | `15` | Maximum number of while-loop tool execution steps |
| `MAX_GATE_RETRIES` | `2` | Maximum self-correction attempts when the validation gate rejects |
| `USE_GATE` | `true` | Default boolean setting to enable code-gated validation |
| `DOCS_DIR` | `data/docs` | Directory path containing technical documentation |
| `API_RETRY_ATTEMPTS`| `3` | Exponential backoff retry attempts on transient API errors |
| `API_RETRY_BASE_DELAY`| `5.0` | Base delay in seconds for exponential backoff (5s, 10s, 20s) |
| `EVAL_DELAY_SECONDS`| `3.0` | Sleep delay in seconds between benchmark tasks for RPM compliance |
| `EVAL_CASES_PATH` | `data/eval_cases.json` | Path to benchmark evaluation cases JSON file |
| `EVAL_RESULTS_PATH` | `eval_results.json` | Output path for benchmark evaluation report |

---

## 5. Getting Started

### Prerequisites
* Python 3.11, 3.12, or 3.13
* A valid Google Gemini API key

### 1. Environment Configuration
Copy the template and configure your API key:
```bash
cp .env.example .env
```
Edit `.env`:
```env
GEMINI_API_KEY=your_actual_api_key_here
MODEL_NAME=gemini-3.5-flash-lite
FALLBACK_MODELS=gemini-3.1-flash-lite,gemini-3-flash-preview
MAX_STEPS=15
USE_GATE=true
```

---

### 2. Local Setup & Execution

1. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. **Run offline unit tests (100% test coverage, no API calls):**
   ```bash
   pytest -v
   ```

4. **Run the complete evaluation suite:**
   ```bash
   python evaluate.py
   ```
   This executes the 14-task benchmark twice (`use_gate=False` then `use_gate=True`), prints the terminal comparison table, and generates `eval_results.json`.

5. **Programmatic Usage:**
   ```python
   from src.agent import SpecAuditorAgent

   # Initialize agent (loads settings from .env)
   agent = SpecAuditorAgent(use_gate=True)

   question = (
       "Drive VFD-3 (X200-220, rated In = 45.0 A) operates at 44 C ambient "
       "and 1600 m altitude with carrier frequency f_sw = 8.0 kHz. "
       "Calculate the maximum continuous output current in Amperes applying the latest revision."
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

2. **Run tests inside Docker:**
   ```bash
   docker run --rm auditor-agent pytest -v
   ```

3. **Run the benchmark inside Docker:**
   ```bash
   docker run --rm --env-file .env auditor-agent
   ```

---

## 6. Repository Structure

```
auditor-agent/
├── .env.example                      # Complete configuration template with documentation
├── .gitignore                        # Git exclusion rules (.venv, .env, __pycache__)
├── Dockerfile                        # Lightweight python:3.12-slim container specification
├── GEMINI.md                         # Core architecture guidelines & rules
├── pytest.ini                        # Pytest configuration (pythonpath = .)
├── README.md                         # Project documentation and ablation study
├── requirements.txt                  # Production and test dependencies
├── evaluate.py                       # Automated 14-case evaluation & benchmark runner
├── eval_results.json                 # Comprehensive benchmark results and task telemetry
├── generate_dataset.py               # Dataset generator producing 7 PDFs, BOM CSV, and cases
├── data/
│   ├── eval_cases.json               # 14 benchmark evaluation questions with ground truth
│   └── docs/                         # Technical documentation repository
│       ├── 01_VFD_Series_X200_Datasheet_Rev1.pdf
│       ├── 02_VFD_Series_X200_Errata_Rev2.pdf     [SUPERSEDING REVISION]
│       ├── 02B_VFD_Series_X200_ECN_Rev3.pdf       [SUPERSEDING REVISION]
│       ├── 03_Cable_Protection_Standard_EN60364.pdf
│       ├── 04_Cabinet_BOM_Line3.csv
│       ├── 05_Enclosure_Thermal_Standard_IEC60890.pdf
│       └── 06_Substation_Grid_Spec_Line3.pdf
├── src/
│   ├── __init__.py                   # Package exports
│   ├── agent.py                      # SpecAuditorAgent implementation & while loop
│   ├── tools.py                      # list_documents, search_pdf, read_csv, python_calculator
│   └── validator.py                  # Pydantic AuditResponse & validate_audit code-gate
└── tests/
    ├── test_agent.py                 # Mock genai.Client offline self-correction tests
    ├── test_tools.py                 # Isolated calculator & document scanning tests
    └── test_validator.py             # Dataset-agnostic dynamic validation failure mode tests
```

---

## 7. Security & Safety Principles

* **Zero Arithmetic Hallucination:** The agent executes calculations via Python `ast.parse` in isolated execution scopes rather than predicting numbers in next-token generation.
* **Dynamic Revision Radar:** The code-gate dynamically discovers all superseding revisions in `DOCS_DIR` and verifies that no intermediate or errata revisions were bypassed before concluding.
* **Citations by Contract:** Answers without a concrete source document string and a valid 1-indexed page number matching an existing file on disk are automatically rejected by the gate.
