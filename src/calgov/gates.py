"""Data-quality gates for calibration records.

Each gate is a plain function that takes a :class:`~calgov.records.Dataset`
and returns a list of :class:`Finding` objects. A gate that finds nothing
returns an empty list. :func:`run_gates` runs all of them.

The checks are engineering checks written by the author. They are informed
by ISO/IEC 17025:2017 and ILAC P10 but they are not a restatement of either
document and they do not establish conformity with them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date

from .records import CalibrationRecord, Dataset, add_months

__all__ = [
    "CRITICAL",
    "MAJOR",
    "MINOR",
    "SEVERITIES",
    "CODES",
    "Finding",
    "GateConfig",
    "OverdueItem",
    "REQUIRED_FIELDS",
    "apply_severity_overrides",
    "check_completeness",
    "check_dates",
    "check_duplicates",
    "check_uncertainty",
    "check_as_found",
    "check_as_left",
    "check_tur",
    "check_references",
    "check_overdue",
    "overdue_items",
    "run_gates",
    "severity_rank",
]

CRITICAL = "critical"
MAJOR = "major"
MINOR = "minor"
SEVERITIES = (CRITICAL, MAJOR, MINOR)

#: Finding code -> (short name, one-line description).
CODES: dict[str, tuple[str, str]] = {
    "CG001": ("MISSING_FIELD", "Required field is missing from a record"),
    "CG002": ("DATE_ORDER", "Due date is not after the calibration date"),
    "CG003": ("INTERVAL_MISMATCH", "Due date is inconsistent with the approved interval"),
    "CG004": ("DUPLICATE_RECORD_ID", "Record id is used by more than one record"),
    "CG005": ("DUPLICATE_CERTIFICATE", "Certificate number is used by more than one record"),
    "CG006": ("UNCERTAINTY_INVALID", "Expanded uncertainty or coverage factor is missing or not positive"),
    "CG007": ("AS_FOUND_OOT", "As-found error is outside the tolerance"),
    "CG008": ("AS_LEFT_OOT", "As-left error is outside the tolerance"),
    "CG009": ("LOW_TUR", "Test uncertainty ratio is below the configured minimum"),
    "CG010": ("OVERDUE", "Instrument is overdue for calibration on the as-of date"),
    "CG011": ("UNKNOWN_INSTRUMENT", "Record refers to an instrument that is not in the register"),
    "CG012": ("UNKNOWN_STANDARD", "Record lists a reference standard that is not in the register"),
    "TR001": ("BROKEN_CHAIN", "Traceability chain does not reach a national reference"),
    "TR002": ("STANDARD_EXPIRED", "Reference standard was past its due date when it was used"),
    "TR003": ("CYCLE", "Traceability chain loops back to the instrument itself"),
    "TR004": ("UPSTREAM_DEFECT", "Chain depends on an upstream calibration that has a traceability defect"),
    "IN001": ("LOG_INVALID", "Sealed audit log fails hash-chain verification"),
    "IN002": ("LOG_DATASET_MISMATCH", "Dataset differs from the sealed audit log"),
}

#: Fields the completeness gate expects on every record. Uncertainty,
#: coverage factor and reference standards have dedicated checks
#: (CG006 and TR001) and are therefore not repeated here.
REQUIRED_FIELDS = (
    "date",
    "due_date",
    "technician",
    "procedure_id",
    "temperature_c",
    "humidity_pct",
    "as_found_error",
    "as_left_error",
    "tolerance",
    "decision",
    "certificate_number",
)


@dataclass(frozen=True)
class Finding:
    """One result of a check.

    ``record_id`` is ``None`` for findings that concern an instrument with no
    record at all. ``instrument_id`` is given whenever it is known.
    """

    severity: str
    code: str
    record_id: str | None
    message: str
    instrument_id: str | None = None


@dataclass(frozen=True)
class GateConfig:
    """Tunable parameters of the gates.

    ``min_tur`` is the minimum acceptable test uncertainty ratio. The default
    of 4 reflects the common 4:1 industry rule of thumb; it is not a
    requirement of any standard and should be set to the laboratory's own
    decision rule. ``interval_tolerance_days`` is the number of days by which
    a due date may differ from calibration date plus approved interval before
    CG003 is raised. ``severity_overrides`` maps a finding code to the
    severity the laboratory wants for it.
    """

    min_tur: float = 4.0
    interval_tolerance_days: int = 7
    severity_overrides: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.min_tur > 0:
            raise ValueError("min_tur must be greater than zero")
        if self.interval_tolerance_days < 0:
            raise ValueError("interval_tolerance_days must not be negative")
        for code, severity in self.severity_overrides.items():
            if code not in CODES:
                raise ValueError(f"severity_overrides: unknown finding code {code!r}")
            if severity not in SEVERITIES:
                raise ValueError(
                    f"severity_overrides: severity for {code} must be one of "
                    f"{', '.join(SEVERITIES)}, got {severity!r}"
                )


@dataclass(frozen=True)
class OverdueItem:
    """An instrument whose calibration is not current on the as-of date."""

    instrument_id: str
    criticality: str
    last_record_id: str | None
    last_calibration: date | None
    due_date: date | None
    days_overdue: int | None
    reason: str


def severity_rank(severity: str) -> int:
    """Sort key: critical first."""
    return SEVERITIES.index(severity) if severity in SEVERITIES else len(SEVERITIES)


def apply_severity_overrides(
    findings: Iterable[Finding], config: GateConfig | None
) -> list[Finding]:
    """Return findings with the severities requested in ``config`` applied."""
    overrides = config.severity_overrides if config else {}
    return [
        replace(f, severity=overrides[f.code]) if f.code in overrides else f
        for f in findings
    ]


def _finding(severity: str, code: str, record: CalibrationRecord, message: str) -> Finding:
    return Finding(severity, code, record.record_id, message, record.instrument_id)


def _fmt(value: float) -> str:
    return f"{value:g}"


# --------------------------------------------------------------------------
# Record-level gates
# --------------------------------------------------------------------------


def check_completeness(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG001: every record carries the required fields."""
    findings = []
    for record in dataset.records:
        missing = [name for name in REQUIRED_FIELDS if getattr(record, name) is None]
        if missing:
            findings.append(
                _finding(
                    MAJOR,
                    "CG001",
                    record,
                    f"missing required field(s): {', '.join(missing)}",
                )
            )
    return findings


def check_dates(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG002 and CG003: date order and consistency with the approved interval.

    A due date later than calibration date plus approved interval (beyond the
    configured tolerance in days) is a major finding. A due date earlier than
    that is a minor finding, because a laboratory may shorten an interval on
    purpose; the finding asks for that to be confirmed.
    """
    config = config or GateConfig()
    instruments = dataset.instrument_map()
    findings = []
    for record in dataset.records:
        if record.date is None or record.due_date is None:
            continue
        if record.due_date <= record.date:
            findings.append(
                _finding(
                    MAJOR,
                    "CG002",
                    record,
                    f"due date {record.due_date} is not after calibration date "
                    f"{record.date}",
                )
            )
            continue
        instrument = instruments.get(record.instrument_id)
        if instrument is None:
            continue
        expected = add_months(record.date, instrument.interval_months)
        delta = (record.due_date - expected).days
        if delta > config.interval_tolerance_days:
            findings.append(
                _finding(
                    MAJOR,
                    "CG003",
                    record,
                    f"due date {record.due_date} is {delta} day(s) later than the "
                    f"approved interval of {instrument.interval_months} month(s) "
                    f"allows (expected {expected})",
                )
            )
        elif delta < -config.interval_tolerance_days:
            findings.append(
                _finding(
                    MINOR,
                    "CG003",
                    record,
                    f"due date {record.due_date} is {-delta} day(s) earlier than "
                    f"the approved interval of {instrument.interval_months} "
                    f"month(s) gives (expected {expected}); confirm the shorter "
                    f"interval is intended",
                )
            )
    return findings


def check_duplicates(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG004 and CG005: record ids and certificate numbers are unique.

    One finding is raised for each occurrence after the first.
    """
    findings = []
    first_by_id: dict[str, CalibrationRecord] = {}
    first_by_certificate: dict[str, CalibrationRecord] = {}
    for record in dataset.records:
        first = first_by_id.setdefault(record.record_id, record)
        if first is not record:
            findings.append(
                _finding(
                    MAJOR,
                    "CG004",
                    record,
                    f"record id {record.record_id!r} is already used by an earlier "
                    f"record for instrument {first.instrument_id} dated {first.date}",
                )
            )
        if record.certificate_number is None:
            continue
        first = first_by_certificate.setdefault(record.certificate_number, record)
        if first is not record:
            findings.append(
                _finding(
                    MAJOR,
                    "CG005",
                    record,
                    f"certificate number {record.certificate_number!r} is already "
                    f"used by record {first.record_id} "
                    f"(instrument {first.instrument_id})",
                )
            )
    return findings


def check_uncertainty(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG006: expanded uncertainty and coverage factor are present and positive."""
    findings = []
    for record in dataset.records:
        problems = []
        if record.expanded_uncertainty is None:
            problems.append("expanded uncertainty is missing")
        elif record.expanded_uncertainty <= 0:
            problems.append(
                f"expanded uncertainty {_fmt(record.expanded_uncertainty)} is not positive"
            )
        if record.coverage_factor is None:
            problems.append("coverage factor is missing")
        elif record.coverage_factor <= 0:
            problems.append(
                f"coverage factor {_fmt(record.coverage_factor)} is not positive"
            )
        if problems:
            findings.append(_finding(MAJOR, "CG006", record, "; ".join(problems)))
    return findings


def check_as_found(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG007: as-found error outside the tolerance.

    Critical when the instrument is listed as a reference standard by any
    record in the dataset, because earlier work done with it then needs an
    impact review (see :meth:`calgov.traceability.TraceabilityGraph.impact`).
    Major otherwise.
    """
    used_as_standard = {
        standard for record in dataset.records for standard in record.reference_standard_ids
    }
    findings = []
    for record in dataset.records:
        if not record.as_found_out_of_tolerance:
            continue
        is_standard = record.instrument_id in used_as_standard
        message = (
            f"as-found error {_fmt(record.as_found_error)} exceeds tolerance "
            f"+/-{_fmt(record.tolerance)}"
        )
        if is_standard:
            message += (
                "; the instrument is used as a reference standard, so "
                "calibrations performed with it need an impact review"
            )
        findings.append(
            _finding(CRITICAL if is_standard else MAJOR, "CG007", record, message)
        )
    return findings


def check_as_left(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG008: as-left error outside the tolerance.

    Critical unless the record's decision is ``fail`` or ``conditional_fail``.
    With a fail decision the nonconformity is at least recorded, so the
    finding is major and asks for the disposition to be confirmed.
    """
    findings = []
    for record in dataset.records:
        if not record.as_left_out_of_tolerance:
            continue
        base = (
            f"as-left error {_fmt(record.as_left_error)} exceeds tolerance "
            f"+/-{_fmt(record.tolerance)}"
        )
        if record.decision in ("fail", "conditional_fail"):
            findings.append(
                _finding(
                    MAJOR,
                    "CG008",
                    record,
                    f"{base}; decision is '{record.decision}', confirm the "
                    f"instrument was removed from service or restricted",
                )
            )
        else:
            stated = f"'{record.decision}'" if record.decision else "not stated"
            findings.append(
                _finding(
                    CRITICAL,
                    "CG008",
                    record,
                    f"{base} while the decision is {stated}",
                )
            )
    return findings


def check_tur(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG009: test uncertainty ratio below ``config.min_tur``.

    The ratio is tolerance divided by expanded uncertainty. Records without a
    usable uncertainty are skipped here; CG006 reports those.
    """
    config = config or GateConfig()
    findings = []
    for record in dataset.records:
        ratio = record.tur
        if ratio is None or ratio >= config.min_tur:
            continue
        findings.append(
            _finding(
                MINOR,
                "CG009",
                record,
                f"test uncertainty ratio {ratio:.2f}:1 (tolerance "
                f"{_fmt(record.tolerance)} / expanded uncertainty "
                f"{_fmt(record.expanded_uncertainty)}) is below the configured "
                f"minimum of {_fmt(config.min_tur)}:1",
            )
        )
    return findings


def check_references(dataset: Dataset, config: GateConfig | None = None) -> list[Finding]:
    """CG011 and CG012: instrument and standard ids exist in the register."""
    known = set(dataset.instrument_map())
    findings = []
    for record in dataset.records:
        if record.instrument_id not in known:
            findings.append(
                _finding(
                    MAJOR,
                    "CG011",
                    record,
                    f"instrument id {record.instrument_id!r} is not in the "
                    f"instrument register",
                )
            )
        unknown = [s for s in dict.fromkeys(record.reference_standard_ids) if s not in known]
        if unknown:
            findings.append(
                _finding(
                    MAJOR,
                    "CG012",
                    record,
                    f"reference standard id(s) not in the instrument register: "
                    f"{', '.join(unknown)}",
                )
            )
    return findings


# --------------------------------------------------------------------------
# Instrument-level gate
# --------------------------------------------------------------------------


def overdue_items(dataset: Dataset, as_of: date) -> list[OverdueItem]:
    """Instruments that are not in calibration on ``as_of``.

    For each instrument in the register the most recent record dated on or
    before ``as_of`` is taken. The instrument is listed when that record's
    due date is before ``as_of``, when the record has no due date, or when
    there is no dated record at all.
    """
    latest: dict[str, tuple[date, int, CalibrationRecord]] = {}
    for position, record in enumerate(dataset.records):
        if record.date is None or record.date > as_of:
            continue
        key = (record.date, position, record)
        current = latest.get(record.instrument_id)
        if current is None or key[:2] > current[:2]:
            latest[record.instrument_id] = key

    items = []
    for instrument in dataset.instruments:
        entry = latest.get(instrument.id)
        if entry is None:
            items.append(
                OverdueItem(
                    instrument.id,
                    instrument.criticality,
                    None,
                    None,
                    None,
                    None,
                    f"no calibration record dated on or before {as_of}",
                )
            )
            continue
        record = entry[2]
        if record.due_date is None:
            items.append(
                OverdueItem(
                    instrument.id,
                    instrument.criticality,
                    record.record_id,
                    record.date,
                    None,
                    None,
                    "latest calibration has no due date, so its status cannot "
                    "be established",
                )
            )
        elif record.due_date < as_of:
            days = (as_of - record.due_date).days
            items.append(
                OverdueItem(
                    instrument.id,
                    instrument.criticality,
                    record.record_id,
                    record.date,
                    record.due_date,
                    days,
                    f"calibration was due {record.due_date}, {days} day(s) before "
                    f"{as_of}",
                )
            )
    return items


def check_overdue(
    dataset: Dataset, as_of: date, config: GateConfig | None = None
) -> list[Finding]:
    """CG010: instruments overdue on ``as_of``.

    Critical for instruments of high criticality, major otherwise.
    """
    return [
        Finding(
            CRITICAL if item.criticality == "high" else MAJOR,
            "CG010",
            item.last_record_id,
            f"{item.reason} (criticality: {item.criticality})",
            item.instrument_id,
        )
        for item in overdue_items(dataset, as_of)
    ]


# --------------------------------------------------------------------------
# All gates
# --------------------------------------------------------------------------


def run_gates(
    dataset: Dataset, as_of: date, config: GateConfig | None = None
) -> list[Finding]:
    """Run every data-quality gate and return the combined findings.

    Traceability checks are separate; see
    :func:`calgov.traceability.traceability_findings` and
    :func:`calgov.audit.run_audit`.
    """
    config = config or GateConfig()
    findings: list[Finding] = []
    for gate in (
        check_completeness,
        check_dates,
        check_duplicates,
        check_uncertainty,
        check_as_found,
        check_as_left,
        check_tur,
        check_references,
    ):
        findings.extend(gate(dataset, config))
    findings.extend(check_overdue(dataset, as_of, config))
    return apply_severity_overrides(findings, config)
