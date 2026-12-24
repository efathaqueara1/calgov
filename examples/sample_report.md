# Calibration audit-readiness report

- **As-of date:** 2026-06-30
- **Dataset:** 33 instruments, 167 calibration records
- **Produced by:** calgov 0.1.0
- **Data notice:** the dataset declares itself synthetic; it does not describe a real laboratory

> This report lists the results of automated engineering checks on the records supplied. It is not a certificate, an assessment or a statement of conformity with ISO/IEC 17025 or any other standard, and it is not endorsed by any accreditation body. A report without findings does not mean that a laboratory conforms to a standard.

## Summary

| Severity | Findings |
| --- | --- |
| critical | 10 |
| major | 19 |
| minor | 2 |
| **total** | 31 |

**Result: 10 critical finding(s).** These need to be resolved or explained before the records are presented for audit.

- Instruments whose latest calibration has an unbroken chain to a national reference: 32 of 33
- Instruments overdue on the as-of date: 2
- As-found out-of-tolerance events: 4, of which 2 have downstream calibrations to review (13 calibration(s) in total)
- Hash chain: sealed log verified and dataset matches it

### Findings by check

| Code | Check | Description | Count |
| --- | --- | --- | --- |
| CG001 | MISSING_FIELD | Required field is missing from a record | 2 |
| CG002 | DATE_ORDER | Due date is not after the calibration date | 1 |
| CG003 | INTERVAL_MISMATCH | Due date is inconsistent with the approved interval | 2 |
| CG004 | DUPLICATE_RECORD_ID | Record id is used by more than one record | 1 |
| CG005 | DUPLICATE_CERTIFICATE | Certificate number is used by more than one record | 1 |
| CG006 | UNCERTAINTY_INVALID | Expanded uncertainty or coverage factor is missing or not positive | 2 |
| CG007 | AS_FOUND_OOT | As-found error is outside the tolerance | 4 |
| CG008 | AS_LEFT_OOT | As-left error is outside the tolerance | 1 |
| CG009 | LOW_TUR | Test uncertainty ratio is below the configured minimum | 1 |
| CG010 | OVERDUE | Instrument is overdue for calibration on the as-of date | 2 |
| CG011 | UNKNOWN_INSTRUMENT | Record refers to an instrument that is not in the register | 1 |
| CG012 | UNKNOWN_STANDARD | Record lists a reference standard that is not in the register | 1 |
| TR001 | BROKEN_CHAIN | Traceability chain does not reach a national reference | 2 |
| TR002 | STANDARD_EXPIRED | Reference standard was past its due date when it was used | 3 |
| TR003 | CYCLE | Traceability chain loops back to the instrument itself | 1 |
| TR004 | UPSTREAM_DEFECT | Chain depends on an upstream calibration that has a traceability defect | 6 |

## Findings

| Severity | Code | Record | Instrument | Message |
| --- | --- | --- | --- | --- |
| critical | CG007 | CAL-0092 | RS-Q-01 | as-found error 0.16 exceeds tolerance +/-0.1; the instrument is used as a reference standard, so calibrations performed with it need an impact review |
| critical | CG007 | CAL-0100 | WS-P-01 | as-found error 0.075 exceeds tolerance +/-0.05; the instrument is used as a reference standard, so calibrations performed with it need an impact review |
| critical | CG008 | CAL-0069 | TT-008 | as-left error 0.6 exceeds tolerance +/-0.5 while the decision is 'pass' |
| critical | CG010 | CAL-0131 | TW-005 | calibration was due 2026-03-19, 103 day(s) before 2026-06-30 (criticality: high) |
| critical | TR001 | CAL-0162 | TW-001 | no reference standard is recorded and TW-001 is not flagged as a national reference |
| critical | TR001 | CAL-0053 | WS-Q-02 | reference standard RS-Q-99 is not in the instrument register |
| critical | TR002 | CAL-0104 | TT-001 | reference standard WS-T-01 was used on 2025-03-01, after its calibration CAL-0052 of 2024-02-05 fell due on 2025-02-05 |
| critical | TR002 | CAL-0107 | TT-003 | reference standard WS-T-01 was used on 2025-03-11, after its calibration CAL-0052 of 2024-02-05 fell due on 2025-02-05 |
| critical | TR002 | CAL-0111 | TT-007 | reference standard WS-T-01 was used on 2025-03-18, after its calibration CAL-0052 of 2024-02-05 fell due on 2025-02-05 |
| critical | TR003 | CAL-0067 | TT-002 | circular traceability: TT-002 <- TT-004 <- TT-002 |
| major | CG001 | CAL-0040 | PG-002 | missing required field(s): technician |
| major | CG001 | CAL-0108 | PG-004 | missing required field(s): humidity_pct |
| major | CG002 | CAL-0060 | PG-004 | due date 2024-02-16 is not after calibration date 2024-03-17 |
| major | CG003 | CAL-0038 | PG-006 | due date 2024-09-25 is 184 day(s) later than the approved interval of 6 month(s) allows (expected 2024-03-25) |
| major | CG004 | CAL-0030 | TW-007 | record id 'CAL-0030' is already used by an earlier record for instrument TW-007 dated 2023-06-10 |
| major | CG005 | CAL-0072 | TW-001 | certificate number 'CERT-2023-0027' is already used by record CAL-0027 (instrument TW-001) |
| major | CG006 | CAL-0068 | PG-002 | coverage factor is missing |
| major | CG006 | CAL-0063 | PG-008 | expanded uncertainty is missing |
| major | CG007 | CAL-0034 | TT-006 | as-found error 0.7 exceeds tolerance +/-0.5 |
| major | CG007 | CAL-0069 | TT-008 | as-found error 0.75 exceeds tolerance +/-0.5 |
| major | CG010 | CAL-0105 | TW-003 | calibration was due 2026-03-02, 120 day(s) before 2026-06-30 (criticality: low) |
| major | CG011 | CAL-0169 | TW-099 | instrument id 'TW-099' is not in the instrument register |
| major | CG012 | CAL-0053 | WS-Q-02 | reference standard id(s) not in the instrument register: RS-Q-99 |
| major | TR004 | CAL-0055 | TW-002 | chain depends on 1 upstream defect(s); nearest: [TR001] at record CAL-0053 (WS-Q-02): reference standard RS-Q-99 is not in the instrument register |
| major | TR004 | CAL-0079 | TW-002 | chain depends on 1 upstream defect(s); nearest: [TR001] at record CAL-0053 (WS-Q-02): reference standard RS-Q-99 is not in the instrument register |
| major | TR004 | CAL-0076 | TW-004 | chain depends on 1 upstream defect(s); nearest: [TR001] at record CAL-0053 (WS-Q-02): reference standard RS-Q-99 is not in the instrument register |
| major | TR004 | CAL-0073 | TW-006 | chain depends on 1 upstream defect(s); nearest: [TR001] at record CAL-0053 (WS-Q-02): reference standard RS-Q-99 is not in the instrument register |
| major | TR004 | CAL-0088 | TW-006 | chain depends on 1 upstream defect(s); nearest: [TR001] at record CAL-0053 (WS-Q-02): reference standard RS-Q-99 is not in the instrument register |
| major | TR004 | CAL-0064 | TW-008 | chain depends on 1 upstream defect(s); nearest: [TR001] at record CAL-0053 (WS-Q-02): reference standard RS-Q-99 is not in the instrument register |
| minor | CG003 | CAL-0081 | PG-006 | due date 2024-12-07 is 90 day(s) earlier than the approved interval of 6 month(s) gives (expected 2025-03-07); confirm the shorter interval is intended |
| minor | CG009 | CAL-0058 | TT-006 | test uncertainty ratio 2.50:1 (tolerance 0.5 / expanded uncertainty 0.2) is below the configured minimum of 4:1 |

## Traceability status

Status of each instrument's most recent calibration on or before the as-of date. `traceable` means every standard in the chain had a calibration that was performed and not yet due on the date it was used, up to an instrument flagged as national reference.

| Instrument | Role | Latest record | Date | Status | Detail |
| --- | --- | --- | --- | --- | --- |
| RS-P-01 | national reference | CAL-0138 | 2025-12-11 | root | chain ends here (flagged as national reference) |
| WS-P-01 | reference standard | CAL-0145 | 2026-01-31 | traceable | 1 level(s) to RS-P-01 |
| WS-P-02 | reference standard | CAL-0139 | 2025-12-25 | traceable | 1 level(s) to RS-P-01 |
| PG-001 | instrument | CAL-0164 | 2026-05-02 | traceable | 2 level(s) to RS-P-01 |
| PG-002 | instrument | CAL-0155 | 2026-03-06 | traceable | 2 level(s) to RS-P-01 |
| PG-003 | instrument | CAL-0165 | 2026-05-12 | traceable | 2 level(s) to RS-P-01 |
| PG-004 | instrument | CAL-0158 | 2026-03-11 | traceable | 2 level(s) to RS-P-01 |
| PG-005 | instrument | CAL-0148 | 2026-02-18 | traceable | 2 level(s) to RS-P-01 |
| PG-006 | instrument | CAL-0147 | 2026-02-16 | traceable | 2 level(s) to RS-P-01 |
| PG-007 | instrument | CAL-0168 | 2026-06-05 | traceable | 2 level(s) to RS-P-01 |
| PG-008 | instrument | CAL-0156 | 2026-03-06 | traceable | 2 level(s) to RS-P-01 |
| RS-T-01 | national reference | CAL-0137 | 2025-12-02 | root | chain ends here (flagged as national reference) |
| WS-T-01 | reference standard | CAL-0142 | 2026-01-04 | traceable | 1 level(s) to RS-T-01 |
| WS-T-02 | reference standard | CAL-0140 | 2025-12-25 | traceable | 1 level(s) to RS-T-01 |
| TT-001 | instrument | CAL-0149 | 2026-02-21 | traceable | 2 level(s) to RS-T-01 |
| TT-002 | reference standard | CAL-0150 | 2026-02-22 | traceable | 2 level(s) to RS-T-01 |
| TT-003 | instrument | CAL-0153 | 2026-03-05 | traceable | 2 level(s) to RS-T-01 |
| TT-004 | reference standard | CAL-0160 | 2026-03-22 | traceable | 2 level(s) to RS-T-01 |
| TT-005 | instrument | CAL-0159 | 2026-03-17 | traceable | 2 level(s) to RS-T-01 |
| TT-006 | instrument | CAL-0146 | 2026-02-10 | traceable | 2 level(s) to RS-T-01 |
| TT-007 | instrument | CAL-0152 | 2026-03-03 | traceable | 2 level(s) to RS-T-01 |
| TT-008 | instrument | CAL-0161 | 2026-03-26 | traceable | 2 level(s) to RS-T-01 |
| RS-Q-01 | national reference | CAL-0136 | 2025-11-29 | root | chain ends here (flagged as national reference) |
| WS-Q-01 | reference standard | CAL-0141 | 2025-12-31 | traceable | 1 level(s) to RS-Q-01 |
| WS-Q-02 | reference standard | CAL-0143 | 2026-01-10 | traceable | 1 level(s) to RS-Q-01 |
| TW-001 | instrument | CAL-0162 | 2026-04-02 | not traceable | [TR001] at record CAL-0162: no reference standard is recorded and TW-001 is not flagged as a national reference |
| TW-002 | instrument | CAL-0144 | 2026-01-18 | traceable | 2 level(s) to RS-Q-01 |
| TW-003 | instrument | CAL-0105 | 2025-03-02 | traceable | 2 level(s) to RS-Q-01 |
| TW-004 | instrument | CAL-0167 | 2026-05-19 | traceable | 2 level(s) to RS-Q-01 |
| TW-005 | instrument | CAL-0131 | 2025-09-19 | traceable | 2 level(s) to RS-Q-01 |
| TW-006 | instrument | CAL-0163 | 2026-04-09 | traceable | 2 level(s) to RS-Q-01 |
| TW-007 | instrument | CAL-0166 | 2026-05-15 | traceable | 2 level(s) to RS-Q-01 |
| TW-008 | instrument | CAL-0157 | 2026-03-08 | traceable | 2 level(s) to RS-Q-01 |

## Overdue instruments

| Instrument | Criticality | Last record | Last calibration | Due date | Days overdue | Note |
| --- | --- | --- | --- | --- | --- | --- |
| TW-003 | low | CAL-0105 | 2025-03-02 | 2026-03-02 | 120 | - |
| TW-005 | high | CAL-0131 | 2025-09-19 | 2026-03-19 | 103 | - |

## Impact analysis

For each calibration with an as-found out-of-tolerance result: the calibrations performed with that instrument since its last good calibration, followed through every level that depends on them.

### TT-006, record CAL-0034 (2023-09-12)

- Last good calibration: CAL-0010 (2023-03-16)
- Review window: 2023-03-16 to 2023-09-12, boundary dates included
- Calibrations to review: 0

### TT-008, record CAL-0069 (2024-04-09)

- Last good calibration: CAL-0023 (2023-04-11)
- Review window: 2023-04-11 to 2025-03-29, boundary dates included
- The window runs past the date of the finding because the instrument was not left within tolerance at that calibration
- Calibrations to review: 0

### RS-Q-01, record CAL-0092 (2024-12-24)

- Last good calibration: CAL-0046 (2024-01-06)
- Review window: 2024-01-06 to 2024-12-24, boundary dates included
- Calibrations to review: 7

| Level | Record | Instrument | Date | Standard used |
| --- | --- | --- | --- | --- |
| 1 | CAL-0050 | WS-Q-01 | 2024-02-02 | RS-Q-01 (under its calibration CAL-0046) |
| 2 | CAL-0057 | TW-003 | 2024-03-07 | WS-Q-01 (under its calibration CAL-0050) |
| 2 | CAL-0070 | TW-005 | 2024-04-09 | WS-Q-01 (under its calibration CAL-0050) |
| 2 | CAL-0072 | TW-001 | 2024-05-07 | WS-Q-01 (under its calibration CAL-0050) |
| 2 | CAL-0030 | TW-007 | 2024-05-28 | WS-Q-01 (under its calibration CAL-0050) |
| 2 | CAL-0086 | TW-005 | 2024-10-03 | WS-Q-01 (under its calibration CAL-0050) |
| 2 | CAL-0089 | TW-001 | 2024-11-06 | WS-Q-01 (under its calibration CAL-0050) |

### WS-P-01, record CAL-0100 (2025-02-07)

- Last good calibration: CAL-0054 (2024-02-16)
- Review window: 2024-02-16 to 2025-02-07, boundary dates included
- Calibrations to review: 6

| Level | Record | Instrument | Date | Standard used |
| --- | --- | --- | --- | --- |
| 1 | CAL-0056 | PG-005 | 2024-03-02 | WS-P-01 (under its calibration CAL-0054) |
| 1 | CAL-0074 | PG-003 | 2024-05-27 | WS-P-01 (under its calibration CAL-0054) |
| 1 | CAL-0077 | PG-001 | 2024-06-15 | WS-P-01 (under its calibration CAL-0054) |
| 1 | CAL-0078 | PG-007 | 2024-06-26 | WS-P-01 (under its calibration CAL-0054) |
| 1 | CAL-0080 | PG-005 | 2024-08-29 | WS-P-01 (under its calibration CAL-0054) |
| 1 | CAL-0090 | PG-001 | 2024-12-01 | WS-P-01 (under its calibration CAL-0054) |

## Record integrity (hash chain)

- Sealed log, hash chain: PASS - all 200 entries verify
- Dataset against sealed log: PASS - dataset matches all 200 sealed entries
- Head hash of the dataset as audited (200 entries): `b25dbf4bffe13e5958fa3fdaba1db611d498916a35a7378a812b0345d97797dd`

A hash chain shows that records were changed; it does not prevent the change. Keep the head hash somewhere separate from the log.

## Scope of this report

The checks are engineering checks defined by the calgov project. They are informed by ISO/IEC 17025:2017 and ILAC P10 but do not reproduce or replace either document. Severities and the test uncertainty ratio threshold are configurable defaults, not requirements of a standard. The tool reads what the records say; it cannot tell whether the records are true.
