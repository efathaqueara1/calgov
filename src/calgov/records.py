"""Data model and file I/O for instruments and calibration records.

Loading is deliberately strict about *structure* (unknown fields, wrong
types, unparseable dates, invalid vocabulary) and deliberately permissive
about *completeness*: a record with an empty technician or a missing
uncertainty still loads, because reporting such gaps is the job of the
data-quality gates in :mod:`calgov.gates`.
"""

from __future__ import annotations

import calendar
import csv
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

__all__ = [
    "SCHEMA_VERSION",
    "CRITICALITY_LEVELS",
    "DECISIONS",
    "RecordValidationError",
    "Instrument",
    "CalibrationRecord",
    "Dataset",
    "add_months",
    "load_json",
    "save_json",
    "load_csv",
    "save_csv",
    "load_instruments_csv",
    "save_instruments_csv",
    "load_records_csv",
    "save_records_csv",
]

SCHEMA_VERSION = 1
CRITICALITY_LEVELS = ("low", "medium", "high")
DECISIONS = ("pass", "fail", "conditional_pass", "conditional_fail")

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LIST_SEPARATOR = ";"


class RecordValidationError(ValueError):
    """Raised when a file or mapping does not match the calgov schema."""


def add_months(start: date, months: int) -> date:
    """Return ``start`` shifted by ``months`` calendar months.

    The day of month is kept when it exists in the target month and is
    otherwise clamped to the last day of that month (31 Jan + 1 month is
    28 or 29 Feb).
    """
    index = start.year * 12 + (start.month - 1) + months
    year, month0 = divmod(index, 12)
    month = month0 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


# --------------------------------------------------------------------------
# Field parsers
# --------------------------------------------------------------------------


def _check_keys(raw: Any, allowed: tuple[str, ...], where: str) -> None:
    if not isinstance(raw, dict):
        raise RecordValidationError(
            f"{where}: expected an object, got {type(raw).__name__}"
        )
    unknown = sorted(str(key) for key in raw if key not in allowed)
    if unknown:
        raise RecordValidationError(
            f"{where}: unknown field(s) {', '.join(repr(k) for k in unknown)}; "
            f"allowed fields are {', '.join(allowed)}"
        )


def _text(raw: dict, key: str, where: str, required: bool = False) -> str | None:
    value = raw.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise RecordValidationError(
                f"{where}: field '{key}' is required and must be a non-empty string"
            )
        return None
    if not isinstance(value, str):
        raise RecordValidationError(
            f"{where}: field '{key}' must be a string, got {value!r}"
        )
    return value.strip()


def _number(
    raw: dict,
    key: str,
    where: str,
    required: bool = False,
    positive: bool = False,
) -> float | None:
    value = raw.get(key)
    if value is None:
        if required:
            raise RecordValidationError(f"{where}: field '{key}' is required")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RecordValidationError(
            f"{where}: field '{key}' must be a number, got {value!r}"
        )
    number = float(value)
    if not math.isfinite(number):
        raise RecordValidationError(
            f"{where}: field '{key}' must be a finite number, got {value!r}"
        )
    if positive and number <= 0:
        raise RecordValidationError(
            f"{where}: field '{key}' must be greater than zero, got {value!r}"
        )
    return number


def _date(raw: dict, key: str, where: str) -> date | None:
    value = raw.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str) or not _ISO_DATE.match(value.strip()):
        raise RecordValidationError(
            f"{where}: field '{key}' must be an ISO date YYYY-MM-DD, got {value!r}"
        )
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise RecordValidationError(
            f"{where}: field '{key}' is not a valid calendar date, got {value!r}"
        ) from None


# --------------------------------------------------------------------------
# Data classes
# --------------------------------------------------------------------------

INSTRUMENT_FIELDS = (
    "id",
    "description",
    "parameter",
    "unit",
    "range_min",
    "range_max",
    "tolerance",
    "interval_months",
    "criticality",
    "is_national_reference",
)

RECORD_FIELDS = (
    "record_id",
    "instrument_id",
    "date",
    "due_date",
    "technician",
    "procedure_id",
    "temperature_c",
    "humidity_pct",
    "as_found_error",
    "as_left_error",
    "tolerance",
    "expanded_uncertainty",
    "coverage_factor",
    "reference_standard_ids",
    "decision",
    "certificate_number",
)


@dataclass
class Instrument:
    """An item of measuring equipment in the laboratory register.

    ``tolerance`` is the symmetric acceptance limit (plus or minus) for the
    instrument error, in ``unit``. ``interval_months`` is the approved
    calibration interval. ``is_national_reference`` marks a chain root: a
    standard whose own calibration is obtained outside the laboratory, for
    example from a national metrology institute. calgov does not check the
    external certificate; it only treats the flagged item as the point at
    which an internal traceability chain is allowed to end.
    """

    id: str
    tolerance: float
    interval_months: int
    description: str = ""
    parameter: str = ""
    unit: str = ""
    range_min: float | None = None
    range_max: float | None = None
    criticality: str = "medium"
    is_national_reference: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in INSTRUMENT_FIELDS}

    @classmethod
    def from_dict(cls, raw: Any, where: str = "instrument") -> "Instrument":
        _check_keys(raw, INSTRUMENT_FIELDS, where)
        instrument_id = _text(raw, "id", where, required=True)
        where = f"{where} (id={instrument_id!r})"

        interval = raw.get("interval_months")
        if isinstance(interval, bool) or not isinstance(interval, int) or interval <= 0:
            raise RecordValidationError(
                f"{where}: field 'interval_months' is required and must be a "
                f"positive whole number of months, got {interval!r}"
            )

        criticality = (_text(raw, "criticality", where) or "medium").lower()
        if criticality not in CRITICALITY_LEVELS:
            raise RecordValidationError(
                f"{where}: field 'criticality' must be one of "
                f"{', '.join(CRITICALITY_LEVELS)}, got {raw.get('criticality')!r}"
            )

        flag = raw.get("is_national_reference")
        if flag is None:
            flag = False
        if not isinstance(flag, bool):
            raise RecordValidationError(
                f"{where}: field 'is_national_reference' must be true or false, "
                f"got {flag!r}"
            )

        range_min = _number(raw, "range_min", where)
        range_max = _number(raw, "range_max", where)
        if range_min is not None and range_max is not None and range_min > range_max:
            raise RecordValidationError(
                f"{where}: 'range_min' ({range_min}) is greater than "
                f"'range_max' ({range_max})"
            )

        return cls(
            id=instrument_id,
            description=_text(raw, "description", where) or "",
            parameter=_text(raw, "parameter", where) or "",
            unit=_text(raw, "unit", where) or "",
            range_min=range_min,
            range_max=range_max,
            tolerance=_number(raw, "tolerance", where, required=True, positive=True),
            interval_months=interval,
            criticality=criticality,
            is_national_reference=flag,
        )


@dataclass
class CalibrationRecord:
    """One calibration event for one instrument.

    Errors, tolerance and expanded uncertainty share the unit of the
    instrument. ``tolerance`` is the symmetric limit applied at this
    calibration. ``reference_standard_ids`` lists the instrument ids of the
    standards used. Every field except the two identifiers may be ``None``
    after loading; the gates report what is missing.
    """

    record_id: str
    instrument_id: str
    date: date | None = None
    due_date: date | None = None
    technician: str | None = None
    procedure_id: str | None = None
    temperature_c: float | None = None
    humidity_pct: float | None = None
    as_found_error: float | None = None
    as_left_error: float | None = None
    tolerance: float | None = None
    expanded_uncertainty: float | None = None
    coverage_factor: float | None = None
    reference_standard_ids: list[str] = field(default_factory=list)
    decision: str | None = None
    certificate_number: str | None = None

    # -- derived values ----------------------------------------------------

    def _out_of_tolerance(self, error: float | None) -> bool | None:
        if error is None or self.tolerance is None:
            return None
        return abs(error) > self.tolerance

    @property
    def as_found_out_of_tolerance(self) -> bool | None:
        """True/False, or None when the error or tolerance is not recorded."""
        return self._out_of_tolerance(self.as_found_error)

    @property
    def as_left_out_of_tolerance(self) -> bool | None:
        """True/False, or None when the error or tolerance is not recorded."""
        return self._out_of_tolerance(self.as_left_error)

    @property
    def tur(self) -> float | None:
        """Test uncertainty ratio: tolerance / expanded uncertainty."""
        if (
            self.tolerance is None
            or self.expanded_uncertainty is None
            or self.expanded_uncertainty <= 0
        ):
            return None
        return self.tolerance / self.expanded_uncertainty

    # -- serialisation -----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name in RECORD_FIELDS:
            value = getattr(self, name)
            if isinstance(value, date):
                value = value.isoformat()
            elif isinstance(value, list):
                value = list(value)
            out[name] = value
        return out

    @classmethod
    def from_dict(cls, raw: Any, where: str = "record") -> "CalibrationRecord":
        _check_keys(raw, RECORD_FIELDS, where)
        record_id = _text(raw, "record_id", where, required=True)
        where = f"{where} (record_id={record_id!r})"
        instrument_id = _text(raw, "instrument_id", where, required=True)

        standards_raw = raw.get("reference_standard_ids")
        if standards_raw is None:
            standards_raw = []
        if not isinstance(standards_raw, list):
            raise RecordValidationError(
                f"{where}: field 'reference_standard_ids' must be a list of "
                f"instrument ids, got {standards_raw!r}"
            )
        standards: list[str] = []
        for item in standards_raw:
            if not isinstance(item, str) or not item.strip():
                raise RecordValidationError(
                    f"{where}: field 'reference_standard_ids' must contain only "
                    f"non-empty strings, got {item!r}"
                )
            standards.append(item.strip())

        decision = _text(raw, "decision", where)
        if decision is not None:
            decision = decision.lower()
            if decision not in DECISIONS:
                raise RecordValidationError(
                    f"{where}: field 'decision' must be one of "
                    f"{', '.join(DECISIONS)} (or empty), got {raw.get('decision')!r}"
                )

        return cls(
            record_id=record_id,
            instrument_id=instrument_id,
            date=_date(raw, "date", where),
            due_date=_date(raw, "due_date", where),
            technician=_text(raw, "technician", where),
            procedure_id=_text(raw, "procedure_id", where),
            temperature_c=_number(raw, "temperature_c", where),
            humidity_pct=_number(raw, "humidity_pct", where),
            as_found_error=_number(raw, "as_found_error", where),
            as_left_error=_number(raw, "as_left_error", where),
            tolerance=_number(raw, "tolerance", where, positive=True),
            expanded_uncertainty=_number(raw, "expanded_uncertainty", where),
            coverage_factor=_number(raw, "coverage_factor", where),
            reference_standard_ids=standards,
            decision=decision,
            certificate_number=_text(raw, "certificate_number", where),
        )


@dataclass
class Dataset:
    """An instrument register together with its calibration records."""

    instruments: list[Instrument] = field(default_factory=list)
    records: list[CalibrationRecord] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def instrument_map(self) -> dict[str, Instrument]:
        return {instrument.id: instrument for instrument in self.instruments}

    def records_for(self, instrument_id: str) -> list[CalibrationRecord]:
        """Records of one instrument, oldest first; undated records come first."""
        indexed = [
            (record.date or date.min, position, record)
            for position, record in enumerate(self.records)
            if record.instrument_id == instrument_id
        ]
        indexed.sort(key=lambda item: (item[0], item[1]))
        return [record for _, _, record in indexed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "metadata": self.metadata,
            "instruments": [instrument.to_dict() for instrument in self.instruments],
            "records": [record.to_dict() for record in self.records],
        }

    @classmethod
    def from_dict(cls, raw: Any, where: str = "dataset") -> "Dataset":
        _check_keys(raw, ("schema_version", "metadata", "instruments", "records"), where)
        version = raw.get("schema_version", SCHEMA_VERSION)
        if version != SCHEMA_VERSION:
            raise RecordValidationError(
                f"{where}: unsupported schema_version {version!r}; "
                f"this version of calgov reads schema_version {SCHEMA_VERSION}"
            )
        metadata = raw.get("metadata")
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            raise RecordValidationError(f"{where}: 'metadata' must be an object")
        for key in ("instruments", "records"):
            if key not in raw:
                raise RecordValidationError(f"{where}: missing required list '{key}'")
            if not isinstance(raw[key], list):
                raise RecordValidationError(f"{where}: '{key}' must be a list")

        instruments = [
            Instrument.from_dict(item, f"instruments[{position}]")
            for position, item in enumerate(raw["instruments"])
        ]
        _reject_duplicate_instruments(instruments)
        records = [
            CalibrationRecord.from_dict(item, f"records[{position}]")
            for position, item in enumerate(raw["records"])
        ]
        return cls(instruments=instruments, records=records, metadata=metadata)


def _reject_duplicate_instruments(instruments: list[Instrument]) -> None:
    seen: set[str] = set()
    for instrument in instruments:
        if instrument.id in seen:
            raise RecordValidationError(
                f"instrument id {instrument.id!r} appears more than once in the "
                f"instrument register; instrument ids must be unique"
            )
        seen.add(instrument.id)


# --------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------


def load_json(path: str | Path) -> Dataset:
    """Load a dataset from a calgov JSON file."""
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RecordValidationError(f"{path}: not valid JSON ({exc})") from None
    try:
        return Dataset.from_dict(raw)
    except RecordValidationError as exc:
        raise RecordValidationError(f"{path}: {exc}") from None


def save_json(dataset: Dataset, path: str | Path) -> None:
    """Write a dataset as UTF-8 JSON with LF line endings."""
    text = json.dumps(dataset.to_dict(), indent=2, ensure_ascii=False, allow_nan=False)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text + "\n")


# --------------------------------------------------------------------------
# CSV
# --------------------------------------------------------------------------

_INSTRUMENT_KINDS = {
    "id": "str",
    "description": "str",
    "parameter": "str",
    "unit": "str",
    "range_min": "float",
    "range_max": "float",
    "tolerance": "float",
    "interval_months": "int",
    "criticality": "str",
    "is_national_reference": "bool",
}

_RECORD_KINDS = {
    "record_id": "str",
    "instrument_id": "str",
    "date": "str",
    "due_date": "str",
    "technician": "str",
    "procedure_id": "str",
    "temperature_c": "float",
    "humidity_pct": "float",
    "as_found_error": "float",
    "as_left_error": "float",
    "tolerance": "float",
    "expanded_uncertainty": "float",
    "coverage_factor": "float",
    "reference_standard_ids": "list",
    "decision": "str",
    "certificate_number": "str",
}

_TRUE = ("true", "1", "yes")
_FALSE = ("false", "0", "no")


def _parse_cell(text: str, kind: str, where: str, column: str) -> Any:
    text = text.strip()
    if kind == "list":
        return [part.strip() for part in text.split(_LIST_SEPARATOR) if part.strip()]
    if text == "":
        return None
    if kind == "str":
        return text
    if kind == "float":
        try:
            return float(text)
        except ValueError:
            raise RecordValidationError(
                f"{where}: column '{column}' must be a number, got {text!r}"
            ) from None
    if kind == "int":
        try:
            return int(text)
        except ValueError:
            raise RecordValidationError(
                f"{where}: column '{column}' must be a whole number, got {text!r}"
            ) from None
    if kind == "bool":
        lowered = text.lower()
        if lowered in _TRUE:
            return True
        if lowered in _FALSE:
            return False
        raise RecordValidationError(
            f"{where}: column '{column}' must be true or false, got {text!r}"
        )
    raise AssertionError(f"unhandled column kind {kind!r}")


def _format_cell(value: Any, where: str) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        for item in value:
            if _LIST_SEPARATOR in item:
                raise RecordValidationError(
                    f"{where}: id {item!r} contains '{_LIST_SEPARATOR}', which is "
                    f"the list separator of the CSV format"
                )
        return _LIST_SEPARATOR.join(value)
    return str(value)


def _read_rows(
    path: Path, kinds: dict[str, str], required: tuple[str, ...]
) -> list[tuple[int, dict[str, Any]]]:
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames
        if not header:
            raise RecordValidationError(f"{path}: file is empty; a header row is required")
        unknown = [name for name in header if name not in kinds]
        if unknown:
            raise RecordValidationError(
                f"{path}: unknown column(s) {', '.join(repr(n) for n in unknown)}; "
                f"allowed columns are {', '.join(kinds)}"
            )
        duplicated = sorted({name for name in header if header.count(name) > 1})
        if duplicated:
            raise RecordValidationError(
                f"{path}: column(s) {', '.join(duplicated)} appear more than once"
            )
        missing = [name for name in required if name not in header]
        if missing:
            raise RecordValidationError(
                f"{path}: missing required column(s) {', '.join(missing)}"
            )
        rows: list[tuple[int, dict[str, Any]]] = []
        for row in reader:
            line = reader.line_num
            where = f"{path}: line {line}"
            if None in row:
                raise RecordValidationError(
                    f"{where}: row has more cells than the header has columns"
                )
            if all((cell or "").strip() == "" for cell in row.values()):
                continue
            parsed = {
                column: _parse_cell(cell or "", kinds[column], where, column)
                for column, cell in row.items()
            }
            rows.append((line, parsed))
        return rows


def load_instruments_csv(path: str | Path) -> list[Instrument]:
    """Load the instrument register from a CSV file."""
    path = Path(path)
    rows = _read_rows(path, _INSTRUMENT_KINDS, ("id", "tolerance", "interval_months"))
    instruments = [
        Instrument.from_dict(raw, f"{path}: line {line}") for line, raw in rows
    ]
    try:
        _reject_duplicate_instruments(instruments)
    except RecordValidationError as exc:
        raise RecordValidationError(f"{path}: {exc}") from None
    return instruments


def load_records_csv(path: str | Path) -> list[CalibrationRecord]:
    """Load calibration records from a CSV file."""
    path = Path(path)
    rows = _read_rows(path, _RECORD_KINDS, ("record_id", "instrument_id"))
    return [
        CalibrationRecord.from_dict(raw, f"{path}: line {line}") for line, raw in rows
    ]


def _write_rows(path: str | Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for position, row in enumerate(rows):
            writer.writerow(
                [_format_cell(row[name], f"row {position + 1}") for name in columns]
            )


def save_instruments_csv(instruments: list[Instrument], path: str | Path) -> None:
    """Write the instrument register as CSV."""
    rows = [{name: getattr(i, name) for name in INSTRUMENT_FIELDS} for i in instruments]
    _write_rows(path, INSTRUMENT_FIELDS, rows)


def save_records_csv(records: list[CalibrationRecord], path: str | Path) -> None:
    """Write calibration records as CSV.

    ``reference_standard_ids`` is stored in one cell, ids separated by ``;``.
    """
    rows = [{name: getattr(r, name) for name in RECORD_FIELDS} for r in records]
    _write_rows(path, RECORD_FIELDS, rows)


def load_csv(instruments_path: str | Path, records_path: str | Path) -> Dataset:
    """Load a dataset from an instrument CSV and a record CSV."""
    return Dataset(
        instruments=load_instruments_csv(instruments_path),
        records=load_records_csv(records_path),
    )


def save_csv(
    dataset: Dataset, instruments_path: str | Path, records_path: str | Path
) -> None:
    """Write a dataset as two CSV files. Dataset metadata is not stored in CSV."""
    save_instruments_csv(dataset.instruments, instruments_path)
    save_records_csv(dataset.records, records_path)
