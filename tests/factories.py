"""Small builders for hand-crafted test data."""

from __future__ import annotations

from datetime import date

from calgov.records import CalibrationRecord, Dataset, Instrument, add_months

AS_OF = date(2025, 6, 1)


def inst(instrument_id: str = "PG-1", **overrides) -> Instrument:
    values = dict(
        id=instrument_id,
        description="Test instrument",
        parameter="pressure",
        unit="bar",
        range_min=0.0,
        range_max=10.0,
        tolerance=0.5,
        interval_months=12,
        criticality="medium",
        is_national_reference=False,
    )
    values.update(overrides)
    return Instrument(**values)


def rec(
    record_id: str,
    instrument_id: str,
    on: date,
    standards: list[str] | None = None,
    months: int = 12,
    **overrides,
) -> CalibrationRecord:
    """A complete, in-tolerance record with a 5:1 test uncertainty ratio."""
    tolerance = overrides.pop("tolerance", 0.5)
    values = dict(
        record_id=record_id,
        instrument_id=instrument_id,
        date=on,
        due_date=add_months(on, months),
        technician="Technician 01",
        procedure_id="CP-01",
        temperature_c=20.0,
        humidity_pct=45.0,
        as_found_error=0.1 * tolerance,
        as_left_error=0.1 * tolerance,
        tolerance=tolerance,
        expanded_uncertainty=tolerance / 5,
        coverage_factor=2.0,
        reference_standard_ids=list(standards or []),
        decision="pass",
        certificate_number=f"CERT-{record_id}",
    )
    values.update(overrides)
    return CalibrationRecord(**values)


def clean_lab() -> Dataset:
    """Three levels, five records, no findings on AS_OF.

    RS-1 (national reference) <- WS-1 (working standard) <- PG-1 (instrument)
    """
    instruments = [
        inst("RS-1", tolerance=0.005, interval_months=24, is_national_reference=True),
        inst("WS-1", tolerance=0.05),
        inst("PG-1", tolerance=0.5),
    ]
    records = [
        rec("RS-1/1", "RS-1", date(2024, 1, 10), [], months=24, tolerance=0.005),
        rec("WS-1/1", "WS-1", date(2024, 2, 1), ["RS-1"], tolerance=0.05),
        rec("PG-1/1", "PG-1", date(2024, 3, 1), ["WS-1"]),
        rec("WS-1/2", "WS-1", date(2025, 1, 20), ["RS-1"], tolerance=0.05),
        rec("PG-1/2", "PG-1", date(2025, 2, 20), ["WS-1"]),
    ]
    return Dataset(instruments=instruments, records=records)


def by_id(dataset: Dataset, record_id: str) -> CalibrationRecord:
    matches = [r for r in dataset.records if r.record_id == record_id]
    assert len(matches) == 1, f"expected exactly one record {record_id}"
    return matches[0]
