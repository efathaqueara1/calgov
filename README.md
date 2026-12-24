# calgov

Measurement-governance checks for calibration records: data-quality gates,
traceability-chain validation, impact analysis after an out-of-tolerance
finding, a tamper-evident record log, and a Markdown audit-readiness report.

Pure Python, standard library only, no runtime dependencies.

> **What this is not.** calgov does not certify anything. It is not endorsed
> by any accreditation body. Passing its checks does **not** mean that a
> laboratory conforms to ISO/IEC 17025 or to any other standard. The checks
> are the author's engineering checks. They are informed by ISO/IEC 17025:2017
> (its themes of technical records, metrological traceability, reporting of
> results and decision rules) and by ILAC P10 (policy on metrological
> traceability), but they do not quote, paraphrase or replace those
> documents. Consult the standards themselves, and your accreditation body,
> for what is actually required.

## What it does

Given an instrument register and a set of calibration records, calgov:

- runs **data-quality gates** over every record (missing fields, inconsistent
  dates, duplicates, missing uncertainty, out-of-tolerance results, low test
  uncertainty ratio, overdue instruments, dangling ids);
- **validates the traceability chain** of every calibration, upward through
  the reference standards that were used, to an instrument flagged as a
  national reference, checking that each standard was within its calibration
  due date on the day it was used;
- performs **reverse traceability (impact analysis)**: when a standard is
  found out of tolerance, it lists every calibration performed with it since
  its last good calibration, and everything that depends on those;
- seals the records in a **SHA-256 hash chain** so that a later edit, removal
  or reordering is detectable and can be located;
- writes a **Markdown report** that puts all of this on a few pages.

## The problem

A calibration result is only as good as the records behind it. In practice
the weak points are rarely the measurement itself. They are a record with no
uncertainty, a due date typed a year late, a working standard that was used
three weeks after its own calibration lapsed, or a reference standard found
out of tolerance with nobody able to say which of last year's calibrations
relied on it. These are hard to see in a spreadsheet of a few hundred rows
and tedious to check by hand before every audit.

calgov turns those questions into repeatable checks that give the same
answer every time and take about a second on the bundled sample.

## Install

Python 3.10 or newer. From a clone of this repository:

```
pip install .
```

Nothing else is installed. To run from a checkout without installing, put
the `src` folder on `PYTHONPATH`.

To run the tests (requires `pytest`):

```
python -m pytest -q
```

## Quick start: command line

```
python -m calgov make-sample lab.json
python -m calgov audit lab.json --as-of 2026-06-30 -o report.md
python -m calgov impact lab.json --standard WS-P-01
python -m calgov seal lab.json -o log.json
python -m calgov verify log.json
```

| Command | What it does |
| --- | --- |
| `make-sample OUT.json [--seed N] [--clean]` | Writes a synthetic laboratory dataset. With `--clean`, no defects are planted. |
| `audit FILE.json --as-of YYYY-MM-DD [-o REPORT.md] [--log LOG.json] [--min-tur RATIO]` | Runs every check and prints or writes the report. With `--log`, also verifies a sealed log and that the dataset still matches it. |
| `impact FILE.json --standard ID [--record RECORD_ID]` | Lists the calibrations to review for each as-found out-of-tolerance calibration of the standard, or for the one calibration named with `--record`. |
| `seal FILE.json -o LOG.json` | Writes the hash-chained log and prints its head hash. |
| `verify LOG.json [--data FILE.json] [--expect-head HASH]` | Verifies the chain; optionally checks a dataset against it and the head hash against one you kept. |

Exit codes: `0` success; `1` when `audit` has critical findings or `verify`
fails; `2` when the command could not run (unreadable or invalid input).
This makes `audit` usable as a gate in a script.

Example, on the bundled sample:

```
$ python -m calgov impact examples/sample_lab.json --standard WS-P-01
Standard WS-P-01, found out of tolerance at record CAL-0100 on 2025-02-07
  Last good calibration: CAL-0054 on 2024-02-16
  Review window: 2024-02-16 to 2025-02-07, boundary dates included
  Calibrations to review: 6
    level  record    instrument  date        standard (its calibration in force)
    1      CAL-0056  PG-005      2024-03-02  WS-P-01 (CAL-0054)
    1      CAL-0074  PG-003      2024-05-27  WS-P-01 (CAL-0054)
    1      CAL-0077  PG-001      2024-06-15  WS-P-01 (CAL-0054)
    1      CAL-0078  PG-007      2024-06-26  WS-P-01 (CAL-0054)
    1      CAL-0080  PG-005      2024-08-29  WS-P-01 (CAL-0054)
    1      CAL-0090  PG-001      2024-12-01  WS-P-01 (CAL-0054)
```

A full report produced from the sample is in
[`examples/sample_report.md`](examples/sample_report.md).

## Quick start: Python

```python
from datetime import date
from calgov import TraceabilityGraph, load_json, render_report, run_audit, seal, verify

dataset = load_json("examples/sample_lab.json")

# All checks at once
result = run_audit(dataset, as_of=date(2026, 6, 30))
print(result.counts)                      # {'critical': 10, 'major': 19, 'minor': 2}
for finding in result.findings:
    print(finding.severity, finding.code, finding.record_id, finding.message)
report_markdown = render_report(result)

# One traceability chain
graph = TraceabilityGraph(dataset)
chain = graph.verify(dataset.records_for("PG-001")[-1])
print(chain.ok, chain.roots, chain.depth)  # True ('RS-P-01',) 2

# Impact of a standard found out of tolerance
impact = graph.impact("RS-Q-01")
print(impact.window_start, impact.window_end, impact.record_ids)

# Tamper-evident log
log = seal(dataset)
print(verify(log).ok)                      # True
log["entries"][50]["payload"]["as_found_error"] = 0.0
print(verify(log).first_bad_index)         # 50
```

[`examples/quickstart.py`](examples/quickstart.py) is a runnable version.
Individual gates can be called on their own (`calgov.gates.check_tur(dataset)`
and so on), thresholds are set through `GateConfig`, and CSV files are read
with `calgov.load_csv(instruments_path, records_path)`.

## The checks

Every check returns `Finding(severity, code, record_id, message)` objects
(plus `instrument_id`). Default severities are listed below; any of them can
be changed with `GateConfig(severity_overrides={"CG009": "major"})`.

### Data-quality gates

| Code | Name | Fires when | Default severity |
| --- | --- | --- | --- |
| CG001 | MISSING_FIELD | A record lacks any of: date, due date, technician, procedure id, temperature, humidity, as-found error, as-left error, tolerance, decision, certificate number | major |
| CG002 | DATE_ORDER | The due date is not after the calibration date | major |
| CG003 | INTERVAL_MISMATCH | The due date differs from calibration date + approved interval by more than `interval_tolerance_days` (default 7) | major if later, minor if earlier |
| CG004 | DUPLICATE_RECORD_ID | A record id is used by more than one record | major |
| CG005 | DUPLICATE_CERTIFICATE | A certificate number is used by more than one record | major |
| CG006 | UNCERTAINTY_INVALID | Expanded uncertainty or coverage factor is missing or not positive | major |
| CG007 | AS_FOUND_OOT | The absolute as-found error exceeds the tolerance | critical if the instrument is used as a reference standard, otherwise major |
| CG008 | AS_LEFT_OOT | The absolute as-left error exceeds the tolerance | critical; major if the decision is `fail` or `conditional_fail` |
| CG009 | LOW_TUR | Tolerance / expanded uncertainty is below `min_tur` (default 4) | minor |
| CG010 | OVERDUE | On the as-of date, the instrument's latest calibration is past due, has no due date, or does not exist | critical for high-criticality instruments, otherwise major |
| CG011 | UNKNOWN_INSTRUMENT | A record's instrument id is not in the register | major |
| CG012 | UNKNOWN_STANDARD | A listed reference standard id is not in the register | major |

On the test uncertainty ratio: the default of 4:1 is a widely used industry
rule of thumb, not a requirement taken from a standard. Set `min_tur` (or
`--min-tur`) to whatever your laboratory's documented decision rule calls for.

### Traceability checks

| Code | Name | Fires when | Default severity |
| --- | --- | --- | --- |
| TR001 | BROKEN_CHAIN | A non-root record lists no standard, lists a standard that is not in the register, or lists a standard that had no calibration on or before the day it was used | critical |
| TR002 | STANDARD_EXPIRED | The standard's calibration in force on the day of use was already past its due date, or has no due date | critical |
| TR003 | CYCLE | Walking upward from a record leads back to the same instrument | critical |
| TR004 | UPSTREAM_DEFECT | The record's own links are sound, but a calibration further up its chain has one of the defects above | major |

How a chain is evaluated:

1. Start from a calibration record. If its instrument is flagged
   `is_national_reference`, the chain ends there.
2. Otherwise, for each reference standard the record lists, find that
   standard's most recent calibration dated on or before the day of use.
3. That calibration must exist and its due date must not be earlier than the
   day of use ("performed and not yet due").
4. Repeat from that calibration. The chain is sound when every branch reaches
   a national reference without a defect.

A defect is reported with its own code at the record where the defective link
sits. Records below it are given one TR004 each rather than a repeat of the
original defect, so the report shows the cause once and its reach separately.

### Impact analysis

For a standard found out of tolerance at calibration *T*:

- the **review window** starts at the standard's last good calibration before
  *T* (the most recent one whose as-left error was within tolerance) and ends
  at *T*. If the standard was not left within tolerance at *T*, the window
  runs on to its next calibration, or stays open. Boundary dates are included;
- **level 1** is every calibration that used the standard inside the window;
- **level n+1** is every calibration that used a level-n instrument while its
  affected calibration was the one in force.

The result is the set of calibrations a laboratory would need to look at. It
is a list for review, not a verdict that those results are wrong.

### Integrity checks

| Code | Name | Fires when | Default severity |
| --- | --- | --- | --- |
| IN001 | LOG_INVALID | A sealed log supplied to `audit --log` fails hash-chain verification | critical |
| IN002 | LOG_DATASET_MISMATCH | The dataset differs from what the supplied log sealed | critical |

`seal` writes one entry per instrument and per record. Each entry holds the
item's canonical JSON and `SHA-256(index, kind, id, payload, previous hash)`.
`verify` recomputes the chain and reports the position of the first entry
that was modified, removed, inserted or moved.

## Record schema

A dataset is one JSON file:

```json
{
  "schema_version": 1,
  "metadata": {},
  "instruments": [
    {
      "id": "WS-P-01",
      "description": "Digital pressure calibrator (working standard)",
      "parameter": "pressure",
      "unit": "bar",
      "range_min": 0.0,
      "range_max": 250.0,
      "tolerance": 0.05,
      "interval_months": 12,
      "criticality": "high",
      "is_national_reference": false
    }
  ],
  "records": [
    {
      "record_id": "CAL-0054",
      "instrument_id": "WS-P-01",
      "date": "2024-02-16",
      "due_date": "2025-02-16",
      "technician": "Technician 02",
      "procedure_id": "CP-P-01",
      "temperature_c": 20.4,
      "humidity_pct": 44.1,
      "as_found_error": 0.0121,
      "as_left_error": 0.0121,
      "tolerance": 0.05,
      "expanded_uncertainty": 0.0074,
      "coverage_factor": 2.0,
      "reference_standard_ids": ["RS-P-01"],
      "decision": "pass",
      "certificate_number": "CERT-2024-0054"
    }
  ]
}
```

(The values above illustrate the format; they are not copied from a real
certificate.)

### Instrument

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `id` | string | yes | Unique instrument id |
| `tolerance` | number > 0 | yes | Symmetric acceptance limit (plus or minus) for the instrument error, in `unit` |
| `interval_months` | integer > 0 | yes | Approved calibration interval |
| `description`, `parameter`, `unit` | string | no | Free text |
| `range_min`, `range_max` | number | no | Measuring range |
| `criticality` | `low` / `medium` / `high` | no (default `medium`) | Used for the severity of an overdue finding |
| `is_national_reference` | boolean | no (default `false`) | Marks a chain root: a standard whose own calibration is obtained outside the laboratory, for example from a national metrology institute |

### Calibration record

| Field | Type | Meaning |
| --- | --- | --- |
| `record_id` | string, required | Record identifier |
| `instrument_id` | string, required | Instrument calibrated |
| `date`, `due_date` | `YYYY-MM-DD` | Calibration date and next due date |
| `technician`, `procedure_id` | string | Who performed it and under which procedure |
| `temperature_c`, `humidity_pct` | number | Environmental conditions |
| `as_found_error`, `as_left_error` | number | Instrument error before and after adjustment, in the instrument's unit |
| `tolerance` | number > 0 | Symmetric limit applied at this calibration |
| `expanded_uncertainty`, `coverage_factor` | number | Expanded measurement uncertainty and its coverage factor *k* |
| `reference_standard_ids` | list of strings | Instrument ids of the standards used |
| `decision` | `pass` / `fail` / `conditional_pass` / `conditional_fail` | Statement of conformity |
| `certificate_number` | string | Certificate identifier |

Loading is strict about structure and lenient about completeness. Unknown
fields, wrong types, malformed dates, values outside the allowed vocabulary,
a non-positive tolerance and duplicate instrument ids are rejected with a
message that names the file, the record and the field. Empty or absent
values are accepted, because reporting them is the job of the gates.

### CSV

`calgov.load_csv(instruments.csv, records.csv)` and `calgov.save_csv(...)`
use two files whose column names are the field names above. Several
reference standards go in one cell, separated by `;`. Booleans are `true` or
`false`. Empty cells are missing values. Dataset `metadata` is not stored in
CSV.

## Bundled sample data

**All bundled data are synthetic.** `examples/sample_lab.json` is produced by
`calgov.sample.make_sample()` from a seeded pseudo-random generator. The
instruments, people, dates, errors, uncertainties and certificate numbers are
invented and describe no real laboratory.

The sample has 33 instruments in three families (pressure, temperature,
torque) and three levels (reference standard, working standards, process
instruments), with calibrations from 2023 to mid-2026. Defects of every kind
listed above are planted on purpose, and the file's `metadata.planted_defects`
lists every finding they should produce. The test suite checks that the audit
reports exactly that list, and that the same generator with `--clean`
produces no finding at all.

| File | Content |
| --- | --- |
| `examples/sample_lab.json` | The synthetic dataset (`make-sample`, default seed) |
| `examples/sample_audit_log.json` | Its sealed log (`seal`) |
| `examples/sample_report.md` | Its report (`audit --as-of 2026-06-30 --log ...`) |
| `examples/quickstart.py` | The Python quick start as a script |

## Limitations

- **Not a compliance tool.** See the note at the top. The checks cover a
  small, mechanical part of what a management system for a laboratory
  involves, and their definitions and severities are the author's.
- **It reads records; it cannot tell whether they are true.** A fabricated
  but internally consistent record passes every gate.
- **Tested on synthetic records only.** A search in December 2026 found no
  openly published set of laboratory calibration records; such records are
  normally confidential. The checks have therefore not been run on a real
  laboratory's records.
- **Chain roots are taken on trust.** An instrument flagged
  `is_national_reference` ends the chain. calgov does not see or assess the
  external certificate behind it, the competence of the provider, or the
  measurement uncertainty claimed there.
- **Traceability is checked as a documented chain of valid calibrations
  only.** The tool does not build or check uncertainty budgets, does not
  verify that uncertainty grows properly along the chain, and does not look
  at procedures, competence or intermediate checks.
- **A standard's validity means "calibrated and not past due on the day of
  use".** The chain check does not consider whether that calibration left the
  standard within tolerance; out-of-tolerance results are reported separately
  (CG007, CG008) and through impact analysis.
- **One error value per calibration.** A record holds a single as-found and a
  single as-left error against one symmetric tolerance. Multi-point
  calibrations, asymmetric limits and guard-banded decision rules are not
  modelled; the pass/fail comparison is simple acceptance (|error| compared
  with the tolerance).
- **Dates have day resolution.** A standard calibrated and used on the same
  day is treated as calibrated first. Impact-analysis windows include both
  boundary dates.
- **Impact analysis over-includes by design.** It lists what to review. It
  does not estimate how far any downstream result was actually affected.
- **The as-of date affects only the overdue check and the choice of each
  instrument's latest record.** Record-level gates look at every record in
  the file.
- **The hash chain makes changes evident, it does not prevent them.** Someone
  able to rewrite the whole log can recompute it. Keep the head hash printed
  by `seal` somewhere separate and pass it to `verify --expect-head`. The
  canonical form is Python's `json.dumps` with sorted keys, not RFC 8785.
- **Scale.** Everything is held in memory. In an informal test an audit of
  about 17,000 synthetic records took roughly one second; larger histories
  have not been tested.

## Related publications

The following articles by the author concern the same subject area
(calibration systems and ISO/IEC 17025 in industrial practice). They are
listed as related work only. This software was written separately and was
not used to produce the results reported in them.

1. Haque, E. A. (2024). Design and Simulation of Sustainable Calibration
   Systems for Future Industrial Engineering Applications. *American Journal
   of Advanced Technology and Engineering Solutions*, 4(3), 60–99.
   https://doi.org/10.63125/rh85vs92
2. Haque, E. A. (2025). Quantitative Analysis of Mechanical Testing and Valve
   Performance in the Oil and Gas Sector: Ensuring Compliance with ISO/IEC
   17025 in Global Industrial Infrastructure. *ASRC Procedia: Global
   Perspectives in Science and Scholarship*, 1(1), 1424–1457.
   https://doi.org/10.63125/a5c2w129

## Citing

Citation metadata is in [`CITATION.cff`](CITATION.cff).

## License

MIT. See [`LICENSE`](LICENSE). Copyright (c) 2026 Efat Ara Haque.
