"""Generator of a synthetic calibration laboratory dataset.

Everything produced here is invented. Instrument ids, dates, errors,
uncertainties, technicians and certificate numbers come from a seeded
pseudo-random generator and describe no real laboratory, instrument or
person.

The laboratory has three measurement families (pressure, temperature,
torque), each arranged in three levels:

1. one reference standard flagged as national reference, calibrated outside
   the laboratory;
2. two working standards calibrated against it;
3. eight process instruments calibrated against the working standards.

With ``with_defects=False`` the dataset is clean: it produces no finding on
:data:`SAMPLE_AS_OF`. With ``with_defects=True`` (the default) one or more
defects of every kind the package checks for are planted, and each expected
finding is listed in ``dataset.metadata["planted_defects"]``.
"""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import date, timedelta

from .records import CalibrationRecord, Dataset, Instrument, add_months

__all__ = ["DEFAULT_SEED", "SAMPLE_AS_OF", "make_sample"]

DEFAULT_SEED = 17025
SAMPLE_AS_OF = date(2026, 6, 30)
_START = date(2023, 1, 9)

_FAMILIES = (
    {
        "key": "P",
        "parameter": "pressure",
        "unit": "bar",
        "range": (0.0, 250.0),
        "root": "Reference pressure balance",
        "working": "Digital pressure calibrator",
        "field_prefix": "PG",
        "field": "Process pressure gauge",
        "tolerances": (0.01, 0.05, 0.5),
    },
    {
        "key": "T",
        "parameter": "temperature",
        "unit": "degC",
        "range": (-50.0, 400.0),
        "root": "Reference platinum resistance thermometer",
        "working": "Dry-block temperature calibrator",
        "field_prefix": "TT",
        "field": "Process temperature transmitter",
        "tolerances": (0.01, 0.05, 0.5),
    },
    {
        "key": "Q",
        "parameter": "torque",
        "unit": "N.m",
        "range": (10.0, 1000.0),
        "root": "Reference torque transducer",
        "working": "Torque wrench calibrator",
        "field_prefix": "TW",
        "field": "Torque wrench",
        "tolerances": (0.1, 0.5, 4.0),
    },
)

_FIELD_COUNT = 8
_SIX_MONTH_POSITIONS = (1, 2, 5, 6)
_CRITICALITY_CYCLE = ("high", "medium", "low", "medium")
_TECHNICIANS = tuple(f"Technician {n:02d}" for n in range(1, 6))
_EXTERNAL = "External reference laboratory"


def _clip(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))


def _instruments() -> list[Instrument]:
    instruments = []
    for family in _FAMILIES:
        key = family["key"]
        low, high = family["range"]
        root_tol, working_tol, field_tol = family["tolerances"]
        common = {
            "parameter": family["parameter"],
            "unit": family["unit"],
            "range_min": low,
            "range_max": high,
        }
        instruments.append(
            Instrument(
                id=f"RS-{key}-01",
                description=f"{family['root']} (calibrated externally)",
                tolerance=root_tol,
                interval_months=12,
                criticality="high",
                is_national_reference=True,
                **common,
            )
        )
        for number in (1, 2):
            instruments.append(
                Instrument(
                    id=f"WS-{key}-{number:02d}",
                    description=f"{family['working']} (working standard)",
                    tolerance=working_tol,
                    interval_months=12,
                    criticality="high",
                    **common,
                )
            )
        for number in range(1, _FIELD_COUNT + 1):
            instruments.append(
                Instrument(
                    id=f"{family['field_prefix']}-{number:03d}",
                    description=family["field"],
                    tolerance=field_tol,
                    interval_months=6 if number in _SIX_MONTH_POSITIONS else 12,
                    criticality=_CRITICALITY_CYCLE[(number - 1) % 4],
                    **common,
                )
            )
    return instruments


def _record(
    rng: random.Random,
    instrument: Instrument,
    on: date,
    standards: list[str],
    procedure: str,
    external: bool,
) -> CalibrationRecord:
    tol = instrument.tolerance
    as_found = _clip(rng.gauss(0.0, 0.25 * tol), 0.8 * tol)
    if abs(as_found) > 0.5 * tol:
        as_left = _clip(rng.gauss(0.0, 0.1 * tol), 0.3 * tol)
    else:
        as_left = as_found
    return CalibrationRecord(
        record_id="",
        instrument_id=instrument.id,
        date=on,
        due_date=add_months(on, instrument.interval_months),
        technician=_EXTERNAL if external else rng.choice(_TECHNICIANS),
        procedure_id=procedure,
        temperature_c=round(rng.uniform(19.0, 22.0), 1),
        humidity_pct=round(rng.uniform(35.0, 55.0), 1),
        as_found_error=round(as_found, 5),
        as_left_error=round(as_left, 5),
        tolerance=tol,
        expanded_uncertainty=round(tol / rng.uniform(5.0, 8.0), 5),
        coverage_factor=2.0,
        reference_standard_ids=list(standards),
        decision="pass",
        certificate_number="",
    )


def _schedule(
    rng: random.Random,
    instrument: Instrument,
    first: date,
    as_of: date,
    early: tuple[int, int],
    standards: list[str],
    procedure: str,
    external: bool = False,
) -> list[CalibrationRecord]:
    """Calibrations from ``first`` to ``as_of``, each a little before the due date."""
    records = []
    on = first
    while on <= as_of:
        record = _record(rng, instrument, on, standards, procedure, external)
        records.append(record)
        on = record.due_date - timedelta(days=rng.randint(*early))
    return records


def _generate_clean(rng: random.Random, as_of: date) -> Dataset:
    instruments = _instruments()
    by_id = {instrument.id: instrument for instrument in instruments}
    records: list[CalibrationRecord] = []
    for family in _FAMILIES:
        key = family["key"]
        root = by_id[f"RS-{key}-01"]
        root_first = _START + timedelta(days=rng.randint(0, 20))
        records += _schedule(
            rng, root, root_first, as_of, (5, 25), [], "EXT-CAL", external=True
        )
        working_first = {}
        for number in (1, 2):
            working = by_id[f"WS-{key}-{number:02d}"]
            first = root_first + timedelta(days=rng.randint(20, 50))
            working_first[number] = first
            records += _schedule(
                rng, working, first, as_of, (5, 25), [root.id], f"CP-{key}-01"
            )
        for number in range(1, _FIELD_COUNT + 1):
            field = by_id[f"{family['field_prefix']}-{number:03d}"]
            which = 1 if number % 2 else 2
            first = working_first[which] + timedelta(days=rng.randint(15, 120))
            records += _schedule(
                rng,
                field,
                first,
                as_of,
                (1, 15),
                [f"WS-{key}-{which:02d}"],
                f"CP-{key}-02",
            )

    records.sort(key=lambda record: (record.date, record.instrument_id))
    for sequence, record in enumerate(records, start=1):
        record.record_id = f"CAL-{sequence:04d}"
        prefix = "EXT" if record.technician == _EXTERNAL else "CERT"
        record.certificate_number = f"{prefix}-{record.date.year}-{sequence:04d}"
    return Dataset(instruments=instruments, records=records)


def _plant_defects(dataset: Dataset, as_of: date) -> list[dict]:
    """Mutate a clean dataset and return the list of expected findings."""
    planted: list[dict] = []

    def history(instrument_id: str) -> list[CalibrationRecord]:
        return dataset.records_for(instrument_id)

    def expect(code: str, record: CalibrationRecord, note: str) -> None:
        planted.append(
            {
                "code": code,
                "record_id": record.record_id,
                "instrument_id": record.instrument_id,
                "note": note,
            }
        )

    # --- pressure family: gate defects and a working standard found OOT ----
    record = history("WS-P-01")[2]
    record.as_found_error = round(1.5 * record.tolerance, 5)
    record.as_left_error = round(0.1 * record.tolerance, 5)
    expect("CG007", record, "working standard found out of tolerance; impact review needed")

    record = history("PG-002")[1]
    record.technician = None
    expect("CG001", record, "technician missing")

    record = history("PG-004")[2]
    record.humidity_pct = None
    expect("CG001", record, "humidity missing")

    record = history("PG-004")[1]
    record.due_date = record.date - timedelta(days=30)
    expect("CG002", record, "due date before calibration date")

    record = history("PG-006")[1]
    record.due_date = add_months(record.date, 12)
    expect("CG003", record, "due date 6 months beyond the approved 6-month interval")

    record = history("PG-006")[3]
    record.due_date = add_months(record.date, 3)
    expect("CG003", record, "due date 3 months short of the approved 6-month interval")

    record = history("PG-008")[1]
    record.expanded_uncertainty = None
    expect("CG006", record, "expanded uncertainty missing")

    record = history("PG-002")[2]
    record.coverage_factor = None
    expect("CG006", record, "coverage factor missing")

    # --- temperature family: OOT, low TUR, expired standard, cycle ---------
    record = history("TT-006")[1]
    record.as_found_error = round(1.4 * record.tolerance, 5)
    record.as_left_error = round(0.2 * record.tolerance, 5)
    expect("CG007", record, "process instrument found out of tolerance, then adjusted")

    record = history("TT-008")[1]
    record.as_found_error = round(1.5 * record.tolerance, 5)
    record.as_left_error = round(1.2 * record.tolerance, 5)
    expect("CG007", record, "found out of tolerance")
    expect("CG008", record, "left out of tolerance with a pass decision")

    record = history("TT-006")[2]
    record.expanded_uncertainty = round(record.tolerance / 2.5, 5)
    expect("CG009", record, "test uncertainty ratio 2.5:1")

    # Expired standard: a working-standard recalibration is entered as done
    # late, which leaves a gap in which the standard was used past its due date.
    working = history("WS-T-01")
    users = [r for r in dataset.records if "WS-T-01" in r.reference_standard_ids]
    late = None
    for k in (2, 1):
        if k + 1 >= len(working):
            continue
        low = working[k].date + timedelta(days=30)
        high = min(
            working[k].date + timedelta(days=300),
            working[k + 1].date - timedelta(days=40),
        )
        candidates = sorted(
            (r for r in users if low <= r.date <= high), key=lambda r: r.date
        )
        if candidates:
            late = (k, candidates[0])
            break
    if late is None:
        raise RuntimeError("sample generator could not place the expired-standard defect")
    k, used = late
    gap_start = working[k - 1].due_date
    working[k].date = used.date + timedelta(days=20)
    working[k].due_date = add_months(working[k].date, 12)
    gap_end = working[k].date
    for record in sorted(users, key=lambda r: (r.date, r.record_id)):
        if gap_start < record.date < gap_end:
            expect(
                "TR002",
                record,
                f"WS-T-01 was past due between {gap_start} and its late "
                f"recalibration on {gap_end}",
            )

    # Cycle: two process instruments are each recorded as the other's standard.
    partner = history("TT-004")
    first_link = partner[1]
    second_link = next(
        r for r in history("TT-002") if first_link.date < r.date < partner[2].date
    )
    first_link.reference_standard_ids = ["TT-002"]
    second_link.reference_standard_ids = ["TT-004"]
    expect(
        "TR003",
        second_link,
        f"TT-002 calibrated with TT-004, whose governing calibration "
        f"{first_link.record_id} was performed with TT-002",
    )

    # --- torque family: reference found OOT, chain and identity defects ----
    record = history("RS-Q-01")[2]
    record.as_found_error = round(1.6 * record.tolerance, 5)
    record.as_left_error = round(0.2 * record.tolerance, 5)
    expect("CG007", record, "reference standard found out of tolerance; impact review needed")

    working = history("WS-Q-02")
    broken = working[1]
    broken.reference_standard_ids = ["RS-Q-99"]
    expect("CG012", broken, "reference standard id not in the register")
    expect("TR001", broken, "chain ends at an unknown standard")
    for record in sorted(dataset.records, key=lambda r: (r.date, r.record_id)):
        if (
            "WS-Q-02" in record.reference_standard_ids
            and broken.date <= record.date < working[2].date
        ):
            expect(
                "TR004",
                record,
                f"relies on WS-Q-02 while its calibration {broken.record_id} "
                f"had a broken chain",
            )

    wrench = history("TW-001")
    wrench[-1].reference_standard_ids = []
    expect("TR001", wrench[-1], "no reference standard recorded")

    wrench[2].certificate_number = wrench[0].certificate_number
    expect("CG005", wrench[2], "certificate number reused")

    wrench = history("TW-007")
    wrench[1].record_id = wrench[0].record_id
    expect("CG004", wrench[1], "record id reused")

    template = history("TW-001")[0]
    sequence = len(dataset.records) + 1
    stray = replace(
        template,
        record_id=f"CAL-{sequence:04d}",
        instrument_id="TW-099",
        certificate_number=f"CERT-{template.date.year}-{sequence:04d}",
        reference_standard_ids=list(template.reference_standard_ids),
    )
    dataset.records.append(stray)
    expect("CG011", stray, "instrument id not in the register")

    for instrument_id in ("TW-005", "TW-003"):
        records = history(instrument_id)
        while len(records) > 1 and records[-1].due_date >= as_of:
            removed = records.pop()
            dataset.records = [r for r in dataset.records if r is not removed]
        expect(
            "CG010",
            records[-1],
            "latest calibration missing; instrument overdue on the as-of date",
        )

    return planted


def make_sample(
    seed: int = DEFAULT_SEED,
    with_defects: bool = True,
    as_of: date = SAMPLE_AS_OF,
) -> Dataset:
    """Return a synthetic laboratory dataset.

    The same arguments always give the same dataset. ``as_of`` is the date up
    to which calibrations are generated and on which a dataset generated
    without defects has no findings.
    """
    rng = random.Random(seed)
    dataset = _generate_clean(rng, as_of)
    dataset.metadata = {
        "synthetic": True,
        "description": (
            "Synthetic calibration laboratory dataset generated by calgov.sample. "
            "All instruments, people, values and certificate numbers are invented."
        ),
        "generator": "calgov.sample",
        "seed": seed,
        "as_of": as_of.isoformat(),
        "planted_defects": _plant_defects(dataset, as_of) if with_defects else [],
    }
    return dataset
