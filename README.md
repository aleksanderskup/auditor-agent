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
* **22 RPM Deterministic Rate Limiter (`RateLimiter`):** Enforces a strict 22 RPM ceiling (~2.75s between API calls) to guarantee zero quota exhaustion (`429 RESOURCE_EXHAUSTED`) on free/tier allocations (specifically optimized for `gemini-3.5-flash-lite`). Automatically applies adaptive cooldowns and exponential backoff across fallback models.
* **Automated Code Integrity & Anti-Leak Suite:** Dynamic scanners (`check_integrity.py` and `tests/test_code_integrity.py`) verify 100% dataset agnosticism—asserting zero hardcoded filenames, product codes, or benchmark answers in `src/`, while preventing credential leakage.
* **Zero Mental Math Engine:** Python standard library `ast` parsing isolates variable declarations, statements, and evaluated expressions, redirecting standard output and evaluating arithmetic deterministically in fresh, isolated scopes.
* **Universal Revision Radar:** Dynamically scans the document repository (`DOCS_DIR`), linking base specifications with superseding errata and ECN amendments without hardcoded document filenames.
* **Secret Sanitization:** Automatically masks API keys (`[REDACTED_API_KEY]`) in exceptions, error logs, and terminal diagnostics.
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

### Comparative Benchmark Results (12 Multi-Document Tasks)

We evaluated the agent across **12 multi-document engineering audit tasks** from [`data/eval_cases.json`](data/eval_cases.json) in both modes:
1. **Ablation Baseline (`use_gate=False`):** Prompt instructions and tools, but code-gate verification disabled.
2. **Code-Gated Agent (`use_gate=True`):** Programmatic validator intercepts outputs, enforcing Zero Mental Math, Revision Awareness, Audit Verification Completeness, and Page Citations.

| Metric | Baseline (`use_gate=False`) | Code-Gated (`use_gate=True`) | Delta / Impact |
| :--- | :---: | :---: | :---: |
| **Accuracy (%)** | **91.7%** (11 / 12) | **100.0%** (12 / 12) | **+8.3% boost to perfect accuracy** |
| **Tasks Solved Correctly** | **11 / 12** | **12 / 12** | Complete multi-document verification |
| **Tasks Fixed by Code-Gate** | — | **TASK-03** | Rejected missing value; enforced calculation |
| **Active Gate Interventions** | — | **6 Tasks (01, 02, 03, 06, 07, 11)** | Enforced errata citations & calculation proofs |
| **Zero Mental Math Compliance** | Model-dependent | **100% Programmatically Gated** | Guaranteed zero arithmetic hallucination |
| **Revision Override Safety** | Model-dependent | **100% Dynamically Verified** | Dynamic radar catches superseding errata/ECNs |
| **Average Execution Time** | **40.33 s** | **36.81 s** | Throttled smoothly by 22 RPM rate limiter |
| **Total Tokens Consumed** | **286,934** | **348,420** | Full audit trail and self-correction tokens |

### Detailed Task Breakdown

| Task ID | Engineering Domain | Cross-Referenced Documents | Criteria / Value | Baseline (`use_gate=False`) | Code-Gated (`use_gate=True`) | Code-Gate Behavior |
| :---: | :--- | :--- | :--- | :---: | :---: | :--- |
| **TASK-01** | Ambient Derating | Datasheet Rev 1, Errata Rev 2 | `27.2 A` (Rev 2: 2.5%/°C) | **PASS** (27.2 A) | **PASS** (27.2 A) | **Intervened & Corrected**: Enforced citation of Errata Rev 2 |
| **TASK-02** | Combined Derating | Datasheet Rev 1, Errata Rev 2, ECN Rev 3 | `37.46 A` (Rev 2 Temp + Rev 3 Alt) | **PASS** (37.46 A) | **PASS** (37.46 A) | **Intervened & Corrected**: Enforced 3-tier revision hierarchy |
| **TASK-03** | Feeder Cable Audit | BOM CSV, Errata Rev 2, EN 60364 | `compliant: False`, `36.54 A` | **FAIL** (missing value) | **PASS** (36.54 A) | **Fixed by Code-Gate**: Rejected missing value; enforced ampacity math |
| **TASK-04** | Rev 3 Multi-Derating | Datasheet Rev 1, Errata Rev 2, ECN Rev 3 | `32.42 A` (8 kHz PWM + 1600m) | **PASS** (32.43 A) | **PASS** (32.43 A) | Passed directly: Multiplied Temp * Alt * Carrier deratings |
| **TASK-05** | Total Heat Load | BOM CSV, Datasheet Rev 1, IEC 60890 | `2726.0 W` internal dissipation | **PASS** (2726.0 W) | **PASS** (2726.0 W) | Passed directly: Summed drives, 24V aux, PSUs, and PLC rack |
| **TASK-06** | Grid Line Reactor Audit | BOM CSV, Substation Spec, Errata Rev 2 | `compliant: False`, `15.0 kA` | **PASS** (15.0 kA) | **PASS** (15.0 kA) | **Intervened & Corrected**: Verified $I_{sc} > 15\text{ kA}$ requires reactor |
| **TASK-07** | Feeder Voltage Drop | BOM CSV, Datasheet Rev 1, EN 60364 | `compliant: True`, `2.83 %` | **PASS** (2.83 %) | **PASS** (2.83 %) | **Intervened & Corrected**: Enforced 3-phase voltage drop formula |
| **TASK-08** | Breaker Coordination | BOM CSV, Substation Spec, EN 60364 | `compliant: False`, `18.2 kA` | **PASS** (18.2 kA) | **PASS** (18.2 kA) | Passed directly: Flagged breakers with $I_{cu} < 18.2\text{ kA}$ |
| **TASK-09** | Enclosure Cooling Deficit | BOM CSV, Datasheet Rev 1, IEC 60890 | `compliant: False`, `2998.6 W` | **PASS** (2998.6 W) | **PASS** (2998.6 W) | Passed directly: Checked IEC 60890 10% safety margin ($2726 \times 1.10$) |
| **TASK-10** | Conduit Feeder Protection | BOM CSV, EN 60364, Datasheet Rev 1 | `compliant: False`, `50.56 A` | **PASS** (50.56 A) | **PASS** (50.56 A) | Passed directly: Calculated Method B2 conduit ampacity ($80 \times 0.79 \times 0.80$) |
| **TASK-11** | Motor Cable Limit Audit | BOM CSV, Datasheet Rev 1, Errata Rev 2 | `compliant: False`, max `60.0 m` | **PASS** (60.0 m) | **PASS** (60.0 m) | **Intervened & Corrected**: Detected Rev 2 reduction from 75m to 60m |
| **TASK-12** | Multi-Stress BOM Audit | BOM CSV, Datasheet, Errata, ECN Rev 3 | `32.42 A` continuous rating | **PASS** (32.43 A) | **PASS** (32.43 A) | Passed directly: Audited Line 3 BOM VFD-3 against Rev 1+2+3 factors |

---

## 4. Real-World Industrial Datasheet Benchmark (100+ Page Manuals)

Engineering specifications in industrial plants frequently consist of massive international standard guides and multi-page manufacturer supplemental errata rather than short, synthetic snippets.

To demonstrate real-world industrial capability, the agent was evaluated on actual manufacturer and standard documents located in [`data/real_docs/`](data/real_docs/):
1. **`ga500.pdf` (10 pages):** *Yaskawa AC Drive GA500 Supplemental Technical Manual (EZZ023995<1>)* containing carrier frequency modifications, motor parameter default updates, ferrule wire sizing corrections, and digital I/O status tables.
2. **`Electrical Installation Guide 2018.pdf` (588 pages):** *Schneider Electric Electrical Installation Guide according to IEC international standards (IEC 60364-5-52)* containing comprehensive correction factor curves, reference installation methods (A1 to D2), conductor ampacities, and statutory voltage drop constraints.

### Challenge: Avoiding Context Explosion in 500+ Page Documents
Naive keyword searching in a 588-page manual yields hundreds of matching pages (e.g. 491 matches for `Fig. G20`, 540 matches for `maximum voltage drop`), instantly exhausting the LLM context window, degrading reasoning quality, or triggering network socket timeouts.

To overcome this, `search_pdf` in `src/tools.py` implements **deterministic relevance scoring and context window protection**:
* **Multi-Tier Relevance Scoring:** Pages are scored with an exact phrase boost (+200 per match), query keyword presence (+20 per word), word frequency caps, and a significant co-occurrence bonus (+150) when all query keywords appear on the same page.
* **Context Protection Window (`max_pages=5`):** Restricts the tool output to the top 5 highest-ranked pages, preventing prompt token exhaustion while preserving document information density.
* **Natural Reading Order:** Selected top-matching pages are presented in ascending document page order (`--- Page 236 ---`, `--- Page 240 ---`) for natural sequential reading by the LLM.
* **Query Refinement Prompts:** When matches exceed `max_pages`, the tool appends an omission note indicating how many pages were excluded and prompts the agent to refine its query.

### Real-World Benchmark Tasks (`data/real_eval_cases.json`)

The real-world evaluation suite consists of 6 rigorous engineering audit tasks:

| Task ID | Engineering Category | Target Document | Expected Value & Unit | Verified Citation | Verification Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-REAL-01** | Carrier Frequency Selection | `ga500.pdf` | `12.0 kHz` | `ga500.pdf:p1` | Extracts modified maximum carrier frequency for PRG: 01013+ in AOLV/PM control ($A1\text{-}02 = 6$) |
| **TASK-REAL-02** | Motor Parameter Calculation | `ga500.pdf` | `360.0 V` | `ga500.pdf:p2` | Calculates revised default no-load voltage $T1\text{-}13 = T1\text{-}03 \times 0.90$ for model 4010 on a 400V motor via `python_calculator` |
| **TASK-REAL-03** | Ferrule Pin Dimensions | `ga500.pdf` | `6.0 mm` | `ga500.pdf:p3` | Audits corrected stripped insertion pin length $L1$ for 0.5 mm² ferrule model `AI 0.5-6 WH` (corrected from 8.0 mm) |
| **TASK-REAL-04** | Ambient Temperature Derating | `Electrical Installation Guide 2018.pdf` | `0.79` | `Electrical Installation Guide 2018.pdf:p236` | Locates Fig. G12 (IEC 60364-5-52 Table B.52.14) in 588-page manual and extracts correction factor $k_1$ for PVC at 45 °C |
| **TASK-REAL-05** | Cable Ampacity Table Lookup | `Electrical Installation Guide 2018.pdf` | `80.0 A` | `Electrical Installation Guide 2018.pdf:p240` | Locates Fig. G20 (Table B.52.4) and retrieves admissible current $I_z$ for 25 mm² Cu conductors in conduit (Method B2, 3 loaded PVC) |
| **TASK-REAL-06** | Statutory Voltage Drop Limit | `Electrical Installation Guide 2018.pdf` | `5.0 %` | `Electrical Installation Guide 2018.pdf:p245` | Identifies Fig. G27 (Table G.52.1) and verifies statutory limit for LV installations supplied from public distribution for power/heating |

### Execution & Benchmark Performance

Run the real-world benchmark against any target directory using the new CLI parameters:
```bash
python evaluate.py --docs-dir data/real_docs --cases data/real_eval_cases.json
```

**Real-World Benchmark Results:**
* **Accuracy:** **100.0% (6 / 6)** tasks solved correctly.
* **Zero Mental Math:** 100% of arithmetic calculations (e.g. $400 \times 0.90 = 360.0\text{ V}$) executed deterministically through `python_calculator`.
* **Verifiable Citations:** 100% of responses cited exact 1-indexed page numbers matching the actual physical pages in the 588-page Schneider guide and Yaskawa errata.

---

## 5. Configuration & Environment Variables (`.env`)

All runtime parameters, limits, document directories, and model identifiers are configured strictly via `.env` (template in `.env.example`). No parameters are hardcoded in application logic.

| Variable | Default Value | Description |
| :--- | :---: | :--- |
| `GEMINI_API_KEY` | *(required)* | Google Gemini API key from [Google AI Studio](https://aistudio.google.com/) |
| `MODEL_NAME` | `gemini-3.5-flash-lite` | Primary model for agent reasoning and tool dispatch |
| `FALLBACK_MODELS` | `gemini-3.5-flash,gemini-3.6-flash` | Comma-separated fallback models for 429/503/404 handling |
| `RATE_LIMIT_RPM` | `22.0` | Maximum requests per minute allowed (enforces ~2.75s spacing between API calls) |
| `MAX_STEPS` | `12` | Maximum number of while-loop tool execution steps (Rule 4: capped at 12 steps) |
| `MAX_GATE_RETRIES` | `2` | Maximum self-correction attempts when the validation gate rejects |
| `USE_GATE` | `true` | Default boolean setting to enable code-gated validation |
| `DOCS_DIR` | `data/docs` | Directory path containing technical documentation |
| `API_TIMEOUT_SECONDS`| `60.0` | HTTP request timeout in seconds (converted to milliseconds for SDK) |
| `API_RETRY_ATTEMPTS`| `3` | Exponential backoff retry attempts on transient API errors |
| `API_RETRY_BASE_DELAY`| `5.0` | Base delay in seconds for exponential backoff (5s, 10s, 20s) |
| `EVAL_DELAY_SECONDS`| `1.0` | Sleep delay in seconds between benchmark tasks |
| `EVAL_CASES_PATH` | `data/eval_cases.json` | Path to benchmark evaluation cases JSON file |
| `EVAL_RESULTS_PATH` | `eval_results.json` | Output path for benchmark evaluation report |

---

## 6. Getting Started & Verification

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
FALLBACK_MODELS=gemini-3.5-flash,gemini-3.6-flash
MAX_STEPS=12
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

3. **Run offline unit tests and integrity suite (30 tests in <1s):**
   ```bash
   pytest -v
   ```

4. **Run automated code integrity & anti-leakage check:**
   ```bash
   python check_integrity.py
   ```
   Verifies:
   - 0 dataset filenames hardcoded in `src/`
   - 0 product IDs or evaluation cases leaking into `src/`
   - 0 hardcoded Gemini models or secrets in `src/`
   - Clean Git tracking (no `.env`, `.pyc`, or results tracked)

5. **Run the evaluation suite (governed by 22 RPM rate limiter):**
   - **Synthetic 12-task multi-revision benchmark:**
     ```bash
     python evaluate.py
     ```
   - **Real-world industrial manual benchmark (100+ to 500+ pages):**
     ```bash
     python evaluate.py --docs-dir data/real_docs --cases data/real_eval_cases.json
     ```

6. **Programmatic Usage:**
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

## 7. Repository Structure

```
auditor-agent/
├── .env.example                      # Complete configuration template with documentation
├── .gitignore                        # Git exclusion rules (.venv, .env, __pycache__)
├── Dockerfile                        # Lightweight python:3.12-slim container specification
├── GEMINI.md                         # Core architecture guidelines & rules
├── pytest.ini                        # Pytest configuration (pythonpath = .)
├── README.md                         # Project documentation and ablation study
├── requirements.txt                  # Production and test dependencies
├── check_integrity.py                # Standalone zero-hardcoding & anti-leakage verification CLI
├── evaluate.py                       # Automated benchmark runner with --docs-dir and --cases CLI flags
├── eval_results.json                 # Comprehensive benchmark results and task telemetry
├── generate_dataset.py               # Dataset generator producing 7 PDFs, BOM CSV, and cases
├── data/
│   ├── eval_cases.json               # 12 synthetic multi-revision benchmark evaluation tasks
│   ├── real_eval_cases.json          # 6 real-world industrial tasks (GA500 & IEC 60364 Guide)
│   ├── docs/                         # Technical documentation repository (synthetic)
│   │   ├── 01_VFD_Series_X200_Datasheet_Rev1.pdf
│   │   ├── 02_VFD_Series_X200_Errata_Rev2.pdf     [SUPERSEDING REVISION]
│   │   ├── 02B_VFD_Series_X200_ECN_Rev3.pdf       [SUPERSEDING REVISION]
│   │   ├── 03_Cable_Protection_Standard_EN60364.pdf
│   │   ├── 04_Cabinet_BOM_Line3.csv
│   │   ├── 05_Enclosure_Thermal_Standard_IEC60890.pdf
│   │   └── 06_Substation_Grid_Spec_Line3.pdf
│   └── real_docs/                    # Real-world industrial documentation
│       ├── ga500.pdf                 # Yaskawa GA500 Supplemental Technical Manual (10 pages)
│       └── Electrical Installation Guide 2018.pdf  # Schneider IEC 60364 Guide (588 pages)
├── src/
│   ├── __init__.py                   # Package exports
│   ├── agent.py                      # SpecAuditorAgent implementation & while loop
│   ├── rate_limiter.py               # Thread-safe 22 RPM rate limiter with burst & 429 protection
│   ├── tools.py                      # list_documents, search_pdf (with relevance scoring), read_csv, python_calculator
│   └── validator.py                  # Pydantic AuditResponse & validate_audit code-gate
└── tests/
    ├── test_agent.py                 # Mock genai.Client offline self-correction tests
    ├── test_code_integrity.py        # Automated zero-hardcoding, anti-leak & rate limiter tests
    ├── test_tools.py                 # Isolated calculator & document scanning tests
    └── test_validator.py             # Dataset-agnostic dynamic validation failure mode tests
```

---

## 8. Security & Safety Principles

* **Zero Arithmetic Hallucination:** The agent executes calculations via Python `ast.parse` in isolated execution scopes rather than predicting numbers in next-token generation.
* **Context Protection in Large Documents:** `search_pdf` enforces relevance scoring and `max_pages=5` caps to safely audit 500+ page industrial standards without context explosion.
* **Dynamic Revision Radar:** The code-gate dynamically discovers all superseding revisions in `DOCS_DIR` and verifies that no intermediate or errata revisions were bypassed before concluding.
* **Citations by Contract:** Answers without a concrete source document string and a valid 1-indexed page number matching an existing file on disk are automatically rejected by the gate.
