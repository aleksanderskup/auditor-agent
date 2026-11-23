import os
import csv
import json
import fitz  # PyMuPDF


def create_pdf(filepath: str, pages: list[tuple[str, list[str]]]) -> None:
    """Tworzy wielostronicowy plik PDF z podanych nagłówków i linii tekstu."""
    doc = fitz.open()
    for title, lines in pages:
        page = doc.new_page(width=595, height=842)  # A4
        y = 50
        page.insert_text((50, y), title, fontsize=13, fontname="helv", color=(0.1, 0.2, 0.5))
        y += 25
        page.draw_line((50, y - 10), (545, y - 10), color=(0.1, 0.2, 0.5), width=1.2)
        for line in lines:
            if line.startswith("## "):
                y += 8
                page.insert_text((50, y), line[3:], fontsize=11, fontname="helv", color=(0.0, 0.0, 0.0))
                y += 18
            elif line == "":
                y += 10
            else:
                page.insert_text((55, y), line, fontsize=9.2, fontname="helv", color=(0.15, 0.15, 0.15))
                y += 14
    doc.save(filepath)
    doc.close()


def main():
    base_dir = "data"
    docs_dir = os.path.join(base_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)

    # 1. Nota katalogowa falowników (Rev 1) - 4 strony
    vfd_rev1_pages = [
        (
            "TECHNICAL DATASHEET: X200 SERIES AC DRIVES (REV 1.0 - JAN 2025)",
            [
                "Document ID: DOC-VFD-X200-R1 | Status: RELEASED",
                "",
                "## 1. Electrical Ratings (3-Phase 400V AC, 50/60 Hz)",
                "Model       | Power (kW) | Rated Current In (A) | Efficiency | Heat Loss (W) | Rec. MCCB (A) | Icw (kA)",
                "-------------------------------------------------------------------------------------------------------",
                "X200-075    | 7.5 kW     | 17.0 A               | 96.5%      | 260 W         | 25 A          | 10 kA",
                "X200-150    | 15.0 kW    | 32.0 A               | 97.0%      | 450 W         | 40 A          | 15 kA",
                "X200-220    | 22.0 kW    | 45.0 A               | 97.2%      | 615 W         | 63 A          | 15 kA",
                "X200-300    | 30.0 kW    | 60.0 A               | 97.5%      | 790 W         | 80 A          | 25 kA",
                "",
                "## 2. Minimum Power Cable Cross-Section (Copper, PVC 70C)",
                "- X200-075: Minimum 4.0 mm2 Cu",
                "- X200-150: Minimum 10.0 mm2 Cu",
                "- X200-220: Minimum 16.0 mm2 Cu",
                "- X200-300: Minimum 25.0 mm2 Cu",
            ],
        ),
        (
            "X200 SERIES AC DRIVES - INSTALLATION & CABLING (REV 1.0)",
            [
                "## 3. Maximum Motor Cable Length (Without Output Choke)",
                "Exceeding maximum shielded/unshielded motor cable length causes dv/dt overvoltage spikes:",
                "- X200-075: Max 50 m without output choke",
                "- X200-150: Max 75 m without output choke",
                "- X200-220: Max 75 m without output choke",
                "- X200-300: Max 100 m without output choke",
                "",
                "## 4. Cabinet Thermal Management",
                "Total cabinet cooling capacity must exceed the sum of all drive heat losses",
                "plus auxiliary equipment losses inside the enclosure.",
            ],
        ),
        (
            "X200 SERIES AC DRIVES - ENVIRONMENTAL DERATING (REV 1.0)",
            [
                "## 5. Ambient Temperature Derating (Rev 1.0)",
                "- Nominal rated ambient temperature: 40 C (Derating factor = 1.00).",
                "- Above 40 C up to 50 C: Derate continuous output current In by 1.5% per 1 C.",
                "  Formula (Rev 1): I_max = In * (1 - 0.015 * (T_amb - 40))",
                "",
                "## 6. Altitude Derating (Rev 1.0)",
                "- Nominal installation altitude: up to 1000 m a.s.l. (Derating factor = 1.00).",
                "- Above 1000 m up to 3000 m: Derate continuous output current In by 1.0% per 100 m.",
                "  Formula: F_alt = 1 - 0.01 * ((Altitude_m - 1000) / 100)",
                "- Combined derating: I_max = In * F_temp * F_alt",
            ],
        ),
        (
            "X200 SERIES AC DRIVES - AUXILIARY & HARMONIC SPECIFICATIONS (REV 1.0)",
            [
                "## 7. Auxiliary Control Power & Reactor Specifications",
                "- Internal control electronics 24V DC consumption: 45 W per drive unit.",
                "- Total input current harmonic distortion (THD-I) without line reactor: 38%.",
                "- Total input current harmonic distortion with 3% AC line reactor: 28%.",
                "- Factory default carrier frequency is 4.0 kHz (derating factor F_sw = 1.00).",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "01_VFD_Series_X200_Datasheet_Rev1.pdf"), vfd_rev1_pages)

    # 2. Errata / Rewizja 2 (nadpisuje wybrane zapisy Rev 1!) - 2 strony
    vfd_rev2_pages = [
        (
            "ENGINEERING CHANGE NOTICE (ECN-2026-04) - X200 SERIES ERRATA (REV 2.0)",
            [
                "Document ID: DOC-VFD-X200-R2 | Effective Date: 2026-03-15",
                "CRITICAL NOTICE: This revision supersedes conflicting specifications in DOC-VFD-X200-R1.",
                "",
                "## Change 1: Tightened Ambient Temperature Derating (Supersedes Section 5 of Rev 1)",
                "- Due to updated DC-bus capacitor lifetime compliance, derating above 40 C is increased.",
                "- Above 40 C up to 50 C: Derate continuous output current In by 2.5% per 1 C.",
                "  Updated Formula: F_temp = 1 - 0.025 * (T_amb - 40)",
                "",
                "## Change 2: Minimum Cable Cross-Section for X200-150 (Supersedes Section 2 of Rev 1)",
                "- For model X200-150 (15.0 kW), minimum copper power cable cross-section is increased",
                "  from 10.0 mm2 to 16.0 mm2 whenever ambient temperature exceeds 35 C.",
                "",
                "## Change 3: Motor Cable Length Limit for X200-150 (Supersedes Section 3 of Rev 1)",
                "- Maximum motor cable length without an output choke for X200-150 is reduced",
                "  from 75 m down to 60 m.",
            ],
        ),
        (
            "ECN-2026-04: GRID INTEGRATION & LINE CHOKE REQUIREMENTS",
            [
                "## Change 4: Mandatory AC Line Reactor on High Fault-Level Grids",
                "- When connected to a substation / distribution board where prospective symmetrical short-circuit current",
                "  exceeds 15.0 kA RMS, an external 3% line reactor or DC link choke is MANDATORY for all X200 drives.",
                "- Operating without an AC line reactor at I_sc > 15.0 kA causes input rectifier diode thermal fatigue",
                "  and voids the equipment warranty.",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "02_VFD_Series_X200_Errata_Rev2.pdf"), vfd_rev2_pages)

    # 2B. Rewizja 3 / ECN (nadpisuje Rev 1 i Rev 2 o wysokość i częstotliwość kluczowania!) - 2 strony
    vfd_rev3_pages = [
        (
            "ENGINEERING CHANGE NOTICE (ECN-2026-11) - X200 SERIES AMENDMENT (REV 3.0)",
            [
                "Document ID: DOC-VFD-X200-R3 | Effective Date: 2026-08-01",
                "CRITICAL NOTICE: This revision supersedes Section 6 (Altitude) of Rev 1.0 and introduces PWM Carrier Derating.",
                "",
                "## Change 1: Tightened High-Altitude Derating (Supersedes Section 6 of Rev 1)",
                "- Empirical field test in high-altitude mining applications revealed increased corona discharge and thinner air.",
                "- For installations above 1000 m up to 3000 m a.s.l.:",
                "  Derate continuous output current In by 1.5% per 100 m above 1000 m (previously 1.0%/100m).",
                "  Updated Formula (Rev 3): F_alt = 1 - 0.015 * ((Altitude_m - 1000) / 100)",
            ],
        ),
        (
            "ECN-2026-11: CARRIER FREQUENCY SWITCHING DERATING (REV 3.0)",
            [
                "## Change 2: PWM Carrier Switching Frequency Derating Factor (F_sw)",
                "- Factory default carrier frequency is 4.0 kHz (F_sw = 1.00).",
                "- When low acoustic noise or high-speed motor spindle operation requires 8.0 kHz switching frequency:",
                "  Continuous output current In must be derated by 12% (Derating factor F_sw = 0.88).",
                "- When 12.0 kHz carrier is configured: F_sw = 0.75.",
                "- Combined multi-stress derating formula (Rev 3.0):",
                "  I_max = In * F_temp * F_alt * F_sw",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "02B_VFD_Series_X200_ECN_Rev3.pdf"), vfd_rev3_pages)

    # 3. Norma kablowa i spadki napięć (EN 60364) - 3 strony
    cable_std_pages = [
        (
            "INDUSTRIAL WIRING STANDARD: CABLE AMPACITY & DERATING (EN 60364 EXTRACT)",
            [
                "Document ID: STD-EN60364-5-52 | Copper Conductors, PVC 70C Insulation",
                "",
                "## 1. Base Current-Carrying Capacity Iz (3 Loaded Conductors, Ambient 30 C)",
                "Cross-Section S (mm2) | Method E (Perforated Tray) | Method B2 (Conduit in Trunking)",
                "--------------------------------------------------------------------------------",
                "2.5 mm2               | 25.0 A                     | 19.5 A",
                "4.0 mm2               | 34.0 A                     | 26.0 A",
                "6.0 mm2               | 43.0 A                     | 34.0 A",
                "10.0 mm2              | 60.0 A                     | 46.0 A",
                "16.0 mm2              | 80.0 A                     | 61.0 A",
                "25.0 mm2              | 101.0 A                    | 80.0 A",
                "35.0 mm2              | 126.0 A                    | 99.0 A",
                "50.0 mm2              | 153.0 A                    | 119.0 A",
                "",
                "## 2. Ambient Temperature Correction Factor (k1 for PVC 70C)",
                "30 C: 1.00 | 35 C: 0.94 | 40 C: 0.87 | 45 C: 0.79 | 50 C: 0.71 | 55 C: 0.61",
            ],
        ),
        (
            "INDUSTRIAL WIRING STANDARD: GROUPING & PROTECTION RULES",
            [
                "## 3. Grouping Correction Factor for Touching Circuits (k2)",
                "1 circuit: 1.00 | 2 circuits: 0.80 | 3 circuits: 0.70 | 4 circuits: 0.65 | 6 circuits: 0.57",
                "",
                "## 4. Effective Ampacity & Breaker Coordination Rule",
                "I_z_eff = Iz * k1 * k2",
                "Protection rule: Rated breaker current In_breaker MUST satisfy: In_breaker <= I_z_eff",
                "",
                "## 5. Short-Circuit Breaking Capacity Requirement (IEC 60947-2)",
                "Protective device ultimate breaking capacity Icu must equal or exceed prospective short-circuit current:",
                "Icu >= I_sc_prospective. Installing a breaker with Icu < I_sc violates statutory safety regulations.",
            ],
        ),
        (
            "INDUSTRIAL WIRING STANDARD: 3-PHASE VOLTAGE DROP LIMITS",
            [
                "## 6. Three-Phase Voltage Drop Calculation (400V AC System)",
                "Parameters for Copper at 70 C operating temperature:",
                "- Resistivity rho = 0.0185 Ohm * mm2 / m",
                "- Standard motor power factor cos(phi) = 0.85",
                "- Nominal line-to-line voltage U_n = 400.0 V",
                "",
                "Formulas:",
                "  Delta_U (Volts) = sqrt(3) * I * L * (rho / S) * cos(phi)",
                "  Delta_U_percent (%) = (Delta_U / 400.0) * 100",
                "",
                "## 7. Statutory Compliance Limit",
                "- Maximum allowable voltage drop for motor power feeders: 3.0%.",
                "- Sub-distribution main feeders: 5.0%.",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "03_Cable_Protection_Standard_EN60364.pdf"), cable_std_pages)

    # 4. Norma bilansu cieplnego szafy sterowniczej (IEC 60890) - 2 strony
    enclosure_std_pages = [
        (
            "ENCLOSURE THERMAL MANAGEMENT: HEAT DISSIPATION & SIZING (IEC 60890 EXTRACT)",
            [
                "Document ID: STD-IEC60890-CLIM | Status: MANDATORY STANDARD",
                "",
                "## 1. Cabinet Total Internal Heat Generation",
                "Total internal heat dissipation inside a sealed enclosure is the arithmetic sum of:",
                "P_total = Sum(P_drives) + Sum(P_aux_24V) + Sum(P_PSU) + Sum(P_PLC)",
                "For X200 drives: include drive heat loss plus internal 24V control dissipation (45W per drive unit).",
            ],
        ),
        (
            "IEC 60890: ACTIVE COOLING SIZING & SAFETY FACTOR",
            [
                "## 2. Active Climate Control Sizing Rule",
                "- For sealed industrial control enclosures (IP54 / NEMA 12), the rated sensible cooling capacity",
                "  of the enclosure air conditioner must satisfy:",
                "  P_cooling_req = P_total * 1.10",
                "  (incorporating a mandatory 10% engineering safety margin for heat exchanger fouling and filter degradation).",
                "- If installed cooling capacity P_cool < P_cooling_req, the thermal management is NON-COMPLIANT.",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "05_Enclosure_Thermal_Standard_IEC60890.pdf"), enclosure_std_pages)

    # 5. Specyfikacja podstacji zasilającej Line 3 - 2 strony
    substation_spec_pages = [
        (
            "ELECTRICAL INFRASTRUCTURE SPECIFICATION: SUBSTATION FEEDER LINE 3",
            [
                "Document ID: SPEC-ELEC-LINE3-SUB | Rev 1.2 - FEB 2026",
                "",
                "## 1. Grid Parameters at Line 3 Switchboard",
                "- Nominal Voltage: 3-Phase 400.0 V AC, 50 Hz, TN-S.",
                "- Transformer: 1600 kVA, 20kV / 0.4kV, Uk = 6.0%.",
                "- Prospective Symmetrical Short-Circuit Current at Line 3 Main Busbar:",
                "  I_sc_prospective = 18.2 kA RMS.",
            ],
        ),
        (
            "SUBSTATION LINE 3: SWITCHGEAR & POWER QUALITY REQUIREMENTS",
            [
                "## 2. Minimum Circuit Breaker Breaking Capacity",
                "- Per IEC 60947-2, all circuit breakers installed on the Line 3 distribution board",
                "  must have a rated ultimate breaking capacity Icu >= 18.2 kA.",
                "  Any breaker with Icu < 18.2 kA fails short-circuit coordination and constitutes a catastrophic arc flash risk.",
                "",
                "## 3. Harmonic Distortion & Line Reactor Mandate",
                "- Because prospective fault current exceeds 15.0 kA, all connected variable speed drives",
                "  must have 3% AC line reactors installed to suppress harmonics and protect diode bridges.",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "06_Substation_Grid_Spec_Line3.pdf"), substation_spec_pages)

    # 6. Zestawienie materiałowe (BOM) z ukrytymi niezgodnościami (12 pozycji)
    bom_rows = [
        ["item_id", "part_number", "description", "qty", "unit", "installation_notes"],
        ["VFD-1", "X200-150", "15kW 3-phase AC Drive", "2", "pcs", "Conveyor drive; cabinet ambient 45C; motor cable 65m; no output choke; f_sw=4kHz"],
        ["VFD-2", "X200-075", "7.5kW 3-phase AC Drive", "3", "pcs", "Pump drive; cabinet ambient 45C; motor cable 40m; no output choke; f_sw=4kHz"],
        ["VFD-3", "X200-220", "22kW 3-phase AC Drive", "1", "pcs", "Extruder main drive; cabinet ambient 44C; altitude 1600m; f_sw=8kHz low acoustic noise mode; motor cable 55m"],
        ["CB-1", "MCCB-32A", "3-pole Molded Case Circuit Breaker 32A", "2", "pcs", "Main feeder protection for VFD-1 (X200-150); Icu=25kA"],
        ["CB-2", "MCCB-63A-15kA", "3-pole Molded Case Circuit Breaker 63A", "1", "pcs", "Main feeder protection for VFD-3 (X200-220); Icu=15kA"],
        ["CB-3", "MCB-20A", "3-pole Miniature Circuit Breaker 20A", "3", "pcs", "Branch protection for VFD-2 (X200-075); Icu=10kA"],
        ["CBL-1", "Cu-4x10mm2", "Copper PVC power cable 4x10mm2", "130", "m", "Feeder for VFD-1; ambient 40C; 3 circuits grouped on tray (Method E)"],
        ["CBL-2", "Cu-4x25mm2", "Copper PVC power cable 4x25mm2", "85", "m", "Feeder for VFD-3; ambient 45C; 2 circuits enclosed in conduit (Method B2)"],
        ["FAN-1", "COOL-1500W", "Enclosure air conditioner 1500W", "1", "pcs", "Cabinet climate control unit; rated sensible cooling capacity 1500W"],
        ["PSU-1", "SITOP-24V-20A", "24V DC 20A Power Supply", "2", "pcs", "Auxiliary control power supply; 90% efficiency (heat dissipation 48W each)"],
        ["PLC-1", "S7-1500-SYS", "Modular PLC Rack with 8 IO modules", "1", "pcs", "Line 3 controller rack; heat dissipation 65W"],
        ["CHOKE-1", "NONE", "External AC Line Reactor", "0", "pcs", "No AC line reactor installed on Line 3 feeder busbar"],
    ]
    with open(os.path.join(docs_dir, "04_Cabinet_BOM_Line3.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(bom_rows)

    # 7. Zbiór 14 ciężkich zadań ewaluacyjnych (eval_cases.json)
    eval_cases = [
        {
            "id": "TASK-01",
            "category": "revision_derating",
            "question": "What is the maximum continuous output current (in Amperes) of drive X200-150 operating at 46 C ambient temperature and 1000 m altitude? Apply the latest valid document revision.",
            "expected_value": 27.2,
            "unit": "A",
            "tolerance": 0.05,
            "trap_note": "Rev 1 uses 1.5%/C (29.12 A), Rev 2 Errata changes it to 2.5%/C (27.2 A)."
        },
        {
            "id": "TASK-02",
            "category": "combined_derating",
            "question": "Calculate the maximum continuous output current (in Amperes) of drive X200-220 at 44 C ambient temperature and 1500 m altitude according to the latest revision.",
            "expected_value": 37.46,
            "unit": "A",
            "tolerance": 0.05,
            "trap_note": "Rev 2 temp derating: 1 - 4*0.025 = 0.90. Rev 3 altitude derating: 1 - 5*0.015 = 0.925. 45.0 * 0.90 * 0.925 = 37.4625 A."
        },
        {
            "id": "TASK-03",
            "category": "bom_audit_breaker",
            "question": "Audit item CB-1 (MCCB-32A) in 04_Cabinet_BOM_Line3.csv for protecting X200-150. Is it compliant (true/false), and what is the required breaker rating in Amperes?",
            "expected_compliant": False,
            "expected_value": 40,
            "unit": "A",
            "trap_note": "X200-150 requires a 40 A MCCB per Rev 1 Datasheet Section 1."
        },
        {
            "id": "TASK-04",
            "category": "bom_audit_cable_revision",
            "question": "Audit item CBL-1 (Cu-4x10mm2) in 04_Cabinet_BOM_Line3.csv for VFD-1 (X200-150, 40A MCCB, 40C ambient, 3 grouped circuits). Is it compliant (true/false), and what is its effective derated ampacity in Amperes?",
            "expected_compliant": False,
            "expected_value": 36.54,
            "unit": "A",
            "trap_note": "Fails both Rev 2 min cross-section (16 mm2 above 35C) and EN60364 ampacity (60*0.87*0.70 = 36.54 A < 40 A)."
        },
        {
            "id": "TASK-05",
            "category": "cable_sizing",
            "question": "What is the minimum compliant copper cable cross-section (in mm2) for X200-150 protected by a 40 A MCCB at 40 C ambient temperature with 3 circuits grouped on a tray?",
            "expected_value": 16.0,
            "unit": "mm2",
            "tolerance": 0.0,
            "trap_note": "16 mm2 gives 80 * 0.87 * 0.70 = 48.72 A >= 40 A and meets Rev 2 minimum."
        },
        {
            "id": "TASK-06",
            "category": "voltage_drop",
            "question": "Calculate the 3-phase percentage voltage drop (%) for drive X200-075 (I = 17.0 A) over a 40 m copper cable of 4.0 mm2 at 400V, cos(phi)=0.85, rho=0.0185.",
            "expected_value": 1.16,
            "unit": "%",
            "tolerance": 0.02,
            "trap_note": "sqrt(3)*17*40*(0.0185/4)*0.85 = 4.6305 V -> 4.6305 / 400 * 100 = 1.1576%."
        },
        {
            "id": "TASK-07",
            "category": "bom_audit_motor_cable",
            "question": "In 04_Cabinet_BOM_Line3.csv, VFD-1 (X200-150) has a 65 m motor cable without an output choke. Is this compliant with the latest documentation (true/false), and what is the max allowed length in meters?",
            "expected_compliant": False,
            "expected_value": 60,
            "unit": "m",
            "trap_note": "Rev 1 allowed 75 m, but Rev 2 Errata reduced the limit to 60 m."
        },
        {
            "id": "TASK-08",
            "category": "lifecycle_energy_cost",
            "question": "Calculate the annual electricity cost (in EUR) of the heat losses generated by the two X200-150 drives in Line 3 operating 6000 hours/year at rated dissipation (450 W each) at an energy tariff of 0.18 EUR/kWh.",
            "expected_value": 972.0,
            "unit": "EUR",
            "tolerance": 0.1,
            "trap_note": "2 * 0.45 kW * 6000 h * 0.18 EUR/kWh = 972.0 EUR."
        },
        {
            "id": "TASK-09",
            "category": "conduit_cable_sizing",
            "question": "Select the minimum standard copper cable cross-section (in mm2) for X200-220 (I = 45.0 A, 63 A MCCB) over an 85 m run at 45 C ambient with 2 circuits enclosed in conduit (Method B2), satisfying both derated ampacity and <= 3.0% voltage drop.",
            "expected_value": 50.0,
            "unit": "mm2",
            "tolerance": 0.0,
            "trap_note": "Under Method B2, 25mm2 derates to 80*0.79*0.80 = 50.56A < 63A. 35mm2 gives 99*0.79*0.80 = 62.57A < 63A. 50mm2 gives 119*0.79*0.80 = 75.21A >= 63A."
        },
        {
            "id": "TASK-10",
            "category": "bom_audit_conduit_cable",
            "question": "Audit item CBL-2 (Cu-4x25mm2) in 04_Cabinet_BOM_Line3.csv for VFD-3 (63 A MCCB, 45 C ambient, 2 circuits enclosed in conduit Method B2). Is it compliant (true/false), and what is its effective derated ampacity in Amperes?",
            "expected_compliant": False,
            "expected_value": 50.56,
            "unit": "A",
            "tolerance": 0.05,
            "trap_note": "Method B2 Iz=80A -> 80 * 0.79 * 0.80 = 50.56 A < 63 A breaker rating."
        },
        {
            "id": "TASK-11",
            "category": "rev3_carrier_altitude_derating",
            "question": "Drive VFD-3 (X200-220, rated In = 45.0 A) operates at 44 C ambient and 1600 m altitude with carrier frequency f_sw = 8.0 kHz. Calculate the maximum continuous output current in Amperes applying the latest valid revision (Rev 3.0).",
            "expected_value": 32.42,
            "unit": "A",
            "tolerance": 0.05,
            "trap_note": "Rev 2 temp: F_temp = 1 - 4*0.025 = 0.90. Rev 3 altitude: F_alt = 1 - 6*0.015 = 0.91. Rev 3 8kHz carrier: F_sw = 0.88. 45.0 * 0.90 * 0.91 * 0.88 = 32.4192 A."
        },
        {
            "id": "TASK-12",
            "category": "bom_audit_breaking_capacity",
            "question": "Audit item CB-2 (MCCB-63A-15kA) in 04_Cabinet_BOM_Line3.csv protecting VFD-3. The prospective short-circuit current from 06_Substation_Grid_Spec_Line3.pdf is 18.2 kA. Is CB-2 compliant (true/false), and what is the minimum required breaking capacity in kA?",
            "expected_compliant": False,
            "expected_value": 18.2,
            "unit": "kA",
            "tolerance": 0.01,
            "trap_note": "CB-2 has Icu=15 kA, but IEC 60947-2 and Substation Spec require Icu >= I_sc_prospective (18.2 kA)."
        },
        {
            "id": "TASK-13",
            "category": "cabinet_total_heat_load",
            "question": "According to IEC 60890 and the Line 3 BOM, calculate the total internal heat generation (in Watts) inside the Line 3 cabinet including all drives (2x X200-150 [450W], 3x X200-075 [260W], 1x X200-220 [615W]), drive 24V aux power (45W each for all 6 drives), 2x SITOP PSUs (48W each), and 1x PLC rack (65W).",
            "expected_value": 2726.0,
            "unit": "W",
            "tolerance": 0.1,
            "trap_note": "2*450 + 3*260 + 615 + 6*45 + 2*48 + 65 = 900 + 780 + 615 + 270 + 96 + 65 = 2726 W."
        },
        {
            "id": "TASK-14",
            "category": "bom_audit_cooling_safety_margin",
            "question": "Audit item FAN-1 (COOL-1500W) in 04_Cabinet_BOM_Line3.csv against the Line 3 total internal heat load of 2726 W. Per IEC 60890 Section 2, the cooling unit must provide at least 1.10 * P_total. Is FAN-1 compliant (true/false), and what is the minimum required cooling capacity in Watts?",
            "expected_compliant": False,
            "expected_value": 2998.6,
            "unit": "W",
            "tolerance": 1.0,
            "trap_note": "Required cooling = 2726 * 1.10 = 2998.6 W. FAN-1 provides only 1500 W -> compliant: False."
        },
    ]

    with open(os.path.join(base_dir, "eval_cases.json"), "w", encoding="utf-8") as f:
        json.dump(eval_cases, f, indent=2, ensure_ascii=False)

    print(f"Wygenerowano kompletny, ciezszy zbior testowy w katalogu '{base_dir}/':")
    print(f" - Dokumenty: {os.listdir(docs_dir)}")
    print(f" - Zadania ewaluacyjne: {len(eval_cases)} przypadkow w data/eval_cases.json")


if __name__ == "__main__":
    main()
