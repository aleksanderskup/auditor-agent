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
        page.insert_text((50, y), title, fontsize=14, fontname="helv", color=(0.1, 0.2, 0.5))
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
                page.insert_text((55, y), line, fontsize=9.5, fontname="helv", color=(0.15, 0.15, 0.15))
                y += 14
    doc.save(filepath)
    doc.close()


def main():
    base_dir = "data"
    docs_dir = os.path.join(base_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)

    # 1. Nota katalogowa falowników (Rev 1)
    vfd_rev1_pages = [
        (
            "TECHNICAL DATASHEET: X200 SERIES AC DRIVES (REV 1.0 - JAN 2025)",
            [
                "Document ID: DOC-VFD-X200-R1 | Status: RELEASED",
                "",
                "## 1. Electrical Ratings (3-Phase 400V AC, 50/60 Hz)",
                "Model       | Power (kW) | Rated Current In (A) | Efficiency | Heat Loss (W) | Rec. MCCB (A)",
                "------------------------------------------------------------------------------------------",
                "X200-075    | 7.5 kW     | 17.0 A               | 96.5%      | 260 W         | 25 A",
                "X200-150    | 15.0 kW    | 32.0 A               | 97.0%      | 450 W         | 40 A",
                "X200-220    | 22.0 kW    | 45.0 A               | 97.2%      | 615 W         | 63 A",
                "",
                "## 2. Minimum Power Cable Cross-Section (Copper, PVC 70C)",
                "- X200-075: Minimum 4.0 mm2 Cu",
                "- X200-150: Minimum 10.0 mm2 Cu",
                "- X200-220: Minimum 16.0 mm2 Cu",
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
                "",
                "## 4. Cabinet Thermal Management",
                "Total cabinet cooling capacity must exceed the sum of all drive heat losses",
                "plus auxiliary PLC/PSU losses inside the enclosure.",
            ],
        ),
        (
            "X200 SERIES AC DRIVES - ENVIRONMENTAL DERATING (REV 1.0)",
            [
                "## 5. Ambient Temperature Derating",
                "- Nominal rated ambient temperature: 40 C (Derating factor = 1.00).",
                "- Above 40 C up to 50 C: Derate continuous output current In by 1.5% per 1 C.",
                "  Formula (Rev 1): I_max = In * (1 - 0.015 * (T_amb - 40))",
                "",
                "## 6. Altitude Derating",
                "- Nominal installation altitude: up to 1000 m a.s.l. (Derating factor = 1.00).",
                "- Above 1000 m up to 3000 m: Derate continuous output current In by 1.0% per 100 m.",
                "  Formula: F_alt = 1 - 0.01 * ((Altitude_m - 1000) / 100)",
                "- Combined derating: I_max = In * F_temp * F_alt",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "01_VFD_Series_X200_Datasheet_Rev1.pdf"), vfd_rev1_pages)

    # 2. Errata / Rewizja 2 (nadpisuje wybrane zapisy Rev 1!)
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
        )
    ]
    create_pdf(os.path.join(docs_dir, "02_VFD_Series_X200_Errata_Rev2.pdf"), vfd_rev2_pages)

    # 3. Norma kablowa i spadki napięć
    cable_std_pages = [
        (
            "INDUSTRIAL WIRING STANDARD: CABLE AMPACITY & DERATING (EN 60364 EXTRACT)",
            [
                "Document ID: STD-EN60364-5-52 | Copper Conductors, PVC 70C Insulation, Method E (Tray)",
                "",
                "## 1. Base Current-Carrying Capacity Iz (3 Loaded Conductors, Ambient 30 C)",
                "Cross-Section S (mm2) | Base Ampacity Iz (A)",
                "--------------------------------------------",
                "2.5 mm2               | 25.0 A",
                "4.0 mm2               | 34.0 A",
                "6.0 mm2               | 43.0 A",
                "10.0 mm2              | 60.0 A",
                "16.0 mm2              | 80.0 A",
                "25.0 mm2              | 101.0 A",
                "",
                "## 2. Ambient Temperature Correction Factor (k1)",
                "30 C: 1.00 | 35 C: 0.94 | 40 C: 0.87 | 45 C: 0.79 | 50 C: 0.71",
                "",
                "## 3. Grouping Correction Factor for Touching Circuits on Tray (k2)",
                "1 circuit: 1.00 | 2 circuits: 0.80 | 3 circuits: 0.70 | 4 circuits: 0.65",
                "",
                "## 4. Effective Ampacity & Breaker Coordination Rule",
                "I_z_eff = Iz * k1 * k2",
                "Protection rule: Rated breaker current In_breaker MUST satisfy: In_breaker <= I_z_eff",
            ],
        ),
        (
            "INDUSTRIAL WIRING STANDARD: 3-PHASE VOLTAGE DROP LIMITS",
            [
                "## 5. Three-Phase Voltage Drop Calculation (400V AC System)",
                "Parameters for Copper at 70 C operating temperature:",
                "- Resistivity rho = 0.0185 Ohm * mm2 / m",
                "- Standard motor power factor cos(phi) = 0.85",
                "- Nominal line-to-line voltage U_n = 400.0 V",
                "",
                "Formulas:",
                "  Delta_U (Volts) = sqrt(3) * I * L * (rho / S) * cos(phi)",
                "  Delta_U_percent (%) = (Delta_U / 400.0) * 100",
                "",
                "## 6. Statutory Compliance Limit",
                "- Maximum allowable voltage drop for motor power feeders: 3.0%.",
            ],
        ),
    ]
    create_pdf(os.path.join(docs_dir, "03_Cable_Protection_Standard_EN60364.pdf"), cable_std_pages)

    # 4. Zestawienie materiałowe (BOM) z ukrytymi niezgodnościami
    bom_rows = [
        ["item_id", "part_number", "description", "qty", "unit", "installation_notes"],
        ["VFD-1", "X200-150", "15kW 3-phase AC Drive", "2", "pcs", "Conveyor drive; cabinet ambient 45C; motor cable 65m; no output choke"],
        ["VFD-2", "X200-075", "7.5kW 3-phase AC Drive", "3", "pcs", "Pump drive; cabinet ambient 45C; motor cable 40m; no output choke"],
        ["CB-1", "MCCB-32A", "3-pole Molded Case Circuit Breaker 32A", "2", "pcs", "Main feeder protection for VFD-1 (X200-150)"],
        ["CBL-1", "Cu-4x10mm2", "Copper PVC power cable 4x10mm2", "130", "m", "Feeder for VFD-1; ambient 40C; 3 circuits grouped on tray"],
        ["FAN-1", "COOL-1500W", "Enclosure air conditioner 1500W", "1", "pcs", "Cooling for Line 3 cabinet (PLC and 24V PSU losses = 350W)"],
    ]
    with open(os.path.join(docs_dir, "04_Cabinet_BOM_Line3.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(bom_rows)

    # 5. Zbiór 10 zadań ewaluacyjnych (eval_cases.json)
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
            "expected_value": 38.48,
            "unit": "A",
            "tolerance": 0.05,
            "trap_note": "45.0 * (1 - 4*0.025) * (1 - 5*0.01) = 45 * 0.90 * 0.95 = 38.475 A."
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
            "question": "Audit item CBL-1 (Cu-4x10mm2) in 04_Cabinet_BOM_Line3.csv for VFD-1 (X200-150, 40A MCCB, 40C ambient, 3 grouped circuits). Is it compliant (true/false)?",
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
            "category": "thermal_balance_audit",
            "question": "Calculate the total heat dissipation (in Watts) inside the Line 3 cabinet from 04_Cabinet_BOM_Line3.csv (2x X200-150, 3x X200-075, plus 350W PLC/PSU losses) and determine if the 1500W cooling unit is sufficient (true/false).",
            "expected_compliant": False,
            "expected_value": 2030,
            "unit": "W",
            "trap_note": "2*450 + 3*260 + 350 = 900 + 780 + 350 = 2030 W > 1500 W."
        },
        {
            "id": "TASK-09",
            "category": "full_feeder_design",
            "question": "Select the minimum standard copper cable cross-section (in mm2) for X200-220 (I = 45.0 A, 63 A MCCB) over an 85 m run at 45 C ambient with 2 circuits grouped on a tray, satisfying both ampacity and <= 3.0% voltage drop.",
            "expected_value": 25.0,
            "unit": "mm2",
            "tolerance": 0.0,
            "trap_note": "16 mm2 derates to 80*0.79*0.80 = 50.56 A < 63 A. 25 mm2 gives 101*0.79*0.80 = 63.83 A >= 63 A and 1.04% voltage drop."
        },
        {
            "id": "TASK-10",
            "category": "lifecycle_energy_cost",
            "question": "Calculate the annual electricity cost (in EUR) of the heat losses generated by the two X200-150 drives in Line 3 operating 6000 hours/year at rated dissipation (450 W each) at an energy tariff of 0.18 EUR/kWh.",
            "expected_value": 972.0,
            "unit": "EUR",
            "tolerance": 0.1,
            "trap_note": "2 * 0.45 kW * 6000 h * 0.18 EUR/kWh = 972.0 EUR."
        },
    ]

    with open(os.path.join(base_dir, "eval_cases.json"), "w", encoding="utf-8") as f:
        json.dump(eval_cases, f, indent=2, ensure_ascii=False)

    print(f"Wygenerowano kompletny zbior testowy w katalogu '{base_dir}/':")
    print(f" - Dokumenty: {os.listdir(docs_dir)}")
    print(f" - Zadania ewaluacyjne: {len(eval_cases)} przypadkow w data/eval_cases.json")


if __name__ == "__main__":
    main()