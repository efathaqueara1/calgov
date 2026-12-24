"""Traceability-chain validation and reverse impact analysis.

Forward direction
    Every calibration record lists the reference standards that were used.
    Starting from a record, :meth:`TraceabilityGraph.verify` walks upward:
    for each standard it finds the calibration that governed the standard on
    the date of use (its most recent calibration on or before that date),
    checks that this calibration was still within its due date, and repeats
    from there until it reaches an instrument flagged as national reference.

Reverse direction
    When a standard is found out of tolerance, the calibrations that were
    performed with it since it was last known to be good are suspect, and so
    is everything calibrated with *those* instruments while the suspect
    calibration was in force. :meth:`TraceabilityGraph.impact` returns that
    set.

Definitions used throughout
    * Dates have day resolution. A standard calibrated and used on the same
      day counts as calibrated before use.
    * A calibration is *valid* on a date when it was performed on or before
      that date and its due date is on or after that date.
    * A *cycle* is reported when the upward walk reaches an instrument that
      is already on the path, i.e. an instrument's calibration depends on an
      earlier calibration of the same instrument.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date

from .gates import CRITICAL, MAJOR, Finding, GateConfig, apply_severity_overrides
from .records import CalibrationRecord, Dataset

__all__ = [
    "BROKEN_CHAIN",
    "STANDARD_EXPIRED",
    "CYCLE",
    "UPSTREAM_DEFECT",
    "ChainIssue",
    "ChainResult",
    "InstrumentStatus",
    "ImpactedCalibration",
    "ImpactResult",
    "TraceabilityGraph",
    "traceability_findings",
]

BROKEN_CHAIN = "TR001"
STANDARD_EXPIRED = "TR002"
CYCLE = "TR003"
UPSTREAM_DEFECT = "TR004"

_SEVERITY = {
    BROKEN_CHAIN: CRITICAL,
    STANDARD_EXPIRED: CRITICAL,
    CYCLE: CRITICAL,
    UPSTREAM_DEFECT: MAJOR,
}


@dataclass(frozen=True)
class ChainIssue:
    """A defective link found while walking a chain upward.

    ``record_id`` and ``instrument_id`` identify the calibration at which the
    defective link sits, which is the starting record when ``depth`` is 0 and
    an upstream calibration otherwise. ``standard_id`` is the standard the
    link points to, when there is one.
    """

    code: str
    record_id: str
    instrument_id: str
    standard_id: str | None
    depth: int
    message: str


@dataclass(frozen=True)
class ChainResult:
    """Outcome of verifying the chain of one calibration record."""

    record_id: str
    instrument_id: str
    is_root: bool
    issues: tuple[ChainIssue, ...]
    roots: tuple[str, ...]
    depth: int

    @property
    def ok(self) -> bool:
        """True when an unbroken, valid chain to a national reference exists."""
        return not self.issues

    def _is_direct(self, issue: ChainIssue) -> bool:
        if issue.depth == 0:
            return True
        # A loop that closes on the starting instrument runs through this record.
        return issue.code == CYCLE and issue.standard_id == self.instrument_id

    @property
    def direct_issues(self) -> tuple[ChainIssue, ...]:
        """Defects of this record's own links, and cycles it is part of."""
        return tuple(i for i in self.issues if self._is_direct(i))

    @property
    def upstream_issues(self) -> tuple[ChainIssue, ...]:
        """Defects inherited from calibrations further up the chain."""
        return tuple(i for i in self.issues if not self._is_direct(i))


@dataclass(frozen=True)
class InstrumentStatus:
    """Traceability status of an instrument, judged on its latest calibration."""

    instrument_id: str
    role: str
    status: str
    latest_record_id: str | None
    latest_date: date | None
    roots: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class ImpactedCalibration:
    """A calibration that needs review after a standard was found out of tolerance.

    ``depth`` is 1 for calibrations performed directly with the standard and
    increases by one for each further level. ``via_standard_id`` names the
    suspect standard this calibration was performed with and ``via_record_id``
    the calibration of that standard that was in force on the day (``None``
    when the standard had no calibration on record by then).
    """

    record_id: str
    instrument_id: str
    date: date
    depth: int
    via_standard_id: str
    via_record_id: str | None


@dataclass(frozen=True)
class ImpactResult:
    """Result of a reverse traceability (impact) analysis."""

    standard_id: str
    trigger_record_id: str
    trigger_date: date
    last_good_record_id: str | None
    window_start: date | None
    window_end: date | None
    affected: tuple[ImpactedCalibration, ...]

    @property
    def record_ids(self) -> list[str]:
        return [item.record_id for item in self.affected]


@dataclass(frozen=True)
class _Issue:
    code: str
    at: int
    standard_id: str | None
    depth: int
    message: str


@dataclass(frozen=True)
class _Walk:
    issues: tuple[_Issue, ...]
    roots: frozenset[str]
    closure: frozenset[str]
    depth: int
    cyclic: bool


class TraceabilityGraph:
    """Directed graph from each instrument to the standards used to calibrate it."""

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset
        self._records: list[CalibrationRecord] = list(dataset.records)
        self._instruments = dataset.instrument_map()
        self._by_instrument: dict[str, list[tuple[date, int]]] = {}
        self._users: dict[str, list[int]] = {}
        for index, record in enumerate(self._records):
            if record.date is not None:
                self._by_instrument.setdefault(record.instrument_id, []).append(
                    (record.date, index)
                )
            for standard in dict.fromkeys(record.reference_standard_ids):
                self._users.setdefault(standard, []).append(index)
        for history in self._by_instrument.values():
            history.sort()
        self._memo: dict[int, _Walk] = {}

    # -- graph views -------------------------------------------------------

    def edges(self) -> dict[str, dict[str, list[str]]]:
        """Instrument id -> standard id -> ids of the records that used it."""
        graph: dict[str, dict[str, list[str]]] = {}
        for record in self._records:
            node = graph.setdefault(record.instrument_id, {})
            for standard in dict.fromkeys(record.reference_standard_ids):
                node.setdefault(standard, []).append(record.record_id)
        return graph

    def standards_of(self, instrument_id: str) -> list[str]:
        """Ids of all standards ever used to calibrate ``instrument_id``."""
        return sorted(self.edges().get(instrument_id, {}))

    def users_of(self, standard_id: str) -> list[str]:
        """Ids of all instruments ever calibrated with ``standard_id``."""
        return sorted(
            {self._records[i].instrument_id for i in self._users.get(standard_id, [])}
        )

    def governing_calibration(
        self, instrument_id: str, on: date
    ) -> CalibrationRecord | None:
        """Most recent calibration of ``instrument_id`` dated on or before ``on``."""
        index = self._governing(instrument_id, on)
        return None if index is None else self._records[index]

    def _governing(self, instrument_id: str, on: date) -> int | None:
        history = self._by_instrument.get(instrument_id)
        if not history:
            return None
        position = bisect_right(history, (on, len(self._records)))
        if position == 0:
            return None
        return history[position - 1][1]

    def _index_of(self, record: CalibrationRecord | str) -> int:
        if isinstance(record, str):
            matches = [i for i, r in enumerate(self._records) if r.record_id == record]
            if not matches:
                raise LookupError(f"no record with id {record!r}")
            if len(matches) > 1:
                raise LookupError(
                    f"record id {record!r} is used by {len(matches)} records; "
                    f"pass the record object instead"
                )
            return matches[0]
        for index, candidate in enumerate(self._records):
            if candidate is record:
                return index
        raise LookupError("record does not belong to this dataset")

    # -- forward traceability ---------------------------------------------

    def verify(self, record: CalibrationRecord | str) -> ChainResult:
        """Verify the chain of one record (a record object or a unique record id)."""
        return self._verify_index(self._index_of(record))

    def verify_all(self) -> list[ChainResult]:
        """Verify every record, in dataset order."""
        return [self._verify_index(index) for index in range(len(self._records))]

    def _verify_index(self, index: int) -> ChainResult:
        record = self._records[index]
        walk = self._walk(index, ())
        instrument = self._instruments.get(record.instrument_id)
        issues = tuple(
            ChainIssue(
                issue.code,
                self._records[issue.at].record_id,
                self._records[issue.at].instrument_id,
                issue.standard_id,
                issue.depth,
                issue.message,
            )
            for issue in sorted(walk.issues, key=lambda i: (i.depth, i.at, i.code))
        )
        return ChainResult(
            record_id=record.record_id,
            instrument_id=record.instrument_id,
            is_root=bool(instrument and instrument.is_national_reference),
            issues=issues,
            roots=tuple(sorted(walk.roots)),
            depth=walk.depth,
        )

    def _walk(self, index: int, below: tuple[str, ...]) -> _Walk:
        """Walk upward from record ``index``.

        ``below`` holds the instruments already on the path beneath this
        record. A stored result is reused only when none of the instruments
        it touched is on that path, because only then is the outcome
        independent of how the record was reached.
        """
        cached = self._memo.get(index)
        if cached is not None and cached.closure.isdisjoint(below):
            return cached

        record = self._records[index]
        instrument = self._instruments.get(record.instrument_id)
        if instrument is not None and instrument.is_national_reference:
            result = _Walk((), frozenset({instrument.id}), frozenset({instrument.id}), 0, False)
            self._memo[index] = result
            return result

        path = below + (record.instrument_id,)
        issues: dict[tuple[str, int, str | None], _Issue] = {}
        roots: set[str] = set()
        closure: set[str] = {record.instrument_id}
        depth = 0
        cyclic = False

        def add(issue: _Issue) -> None:
            key = (issue.code, issue.at, issue.standard_id)
            known = issues.get(key)
            if known is None or issue.depth < known.depth:
                issues[key] = issue

        if record.date is None:
            add(
                _Issue(
                    BROKEN_CHAIN,
                    index,
                    None,
                    0,
                    "record has no calibration date, so the validity of its "
                    "reference standards cannot be evaluated",
                )
            )
        elif not record.reference_standard_ids:
            add(
                _Issue(
                    BROKEN_CHAIN,
                    index,
                    None,
                    0,
                    f"no reference standard is recorded and {record.instrument_id} "
                    f"is not flagged as a national reference",
                )
            )
        else:
            for standard in dict.fromkeys(record.reference_standard_ids):
                closure.add(standard)
                if standard in path:
                    loop = path[path.index(standard):] + (standard,)
                    add(
                        _Issue(
                            CYCLE,
                            index,
                            standard,
                            0,
                            "circular traceability: " + " <- ".join(loop),
                        )
                    )
                    cyclic = True
                    continue
                if standard not in self._instruments:
                    add(
                        _Issue(
                            BROKEN_CHAIN,
                            index,
                            standard,
                            0,
                            f"reference standard {standard} is not in the "
                            f"instrument register",
                        )
                    )
                    continue
                governing = self._governing(standard, record.date)
                if governing is None:
                    add(
                        _Issue(
                            BROKEN_CHAIN,
                            index,
                            standard,
                            0,
                            f"reference standard {standard} has no calibration "
                            f"on or before {record.date}, the date it was used",
                        )
                    )
                    continue
                upstream = self._records[governing]
                if upstream.due_date is None:
                    add(
                        _Issue(
                            STANDARD_EXPIRED,
                            index,
                            standard,
                            0,
                            f"calibration {upstream.record_id} of reference "
                            f"standard {standard} has no due date, so its "
                            f"validity on {record.date} cannot be established",
                        )
                    )
                elif upstream.due_date < record.date:
                    add(
                        _Issue(
                            STANDARD_EXPIRED,
                            index,
                            standard,
                            0,
                            f"reference standard {standard} was used on "
                            f"{record.date}, after its calibration "
                            f"{upstream.record_id} of {upstream.date} fell due "
                            f"on {upstream.due_date}",
                        )
                    )
                sub = self._walk(governing, path)
                for issue in sub.issues:
                    add(
                        _Issue(
                            issue.code,
                            issue.at,
                            issue.standard_id,
                            issue.depth + 1,
                            issue.message,
                        )
                    )
                roots |= sub.roots
                closure |= sub.closure
                depth = max(depth, sub.depth + 1)
                cyclic = cyclic or sub.cyclic

        result = _Walk(
            tuple(issues.values()), frozenset(roots), frozenset(closure), depth, cyclic
        )
        if not cyclic:
            self._memo[index] = result
        return result

    def instrument_status(self, as_of: date | None = None) -> list[InstrumentStatus]:
        """Traceability status of every registered instrument.

        The status is that of the instrument's most recent dated calibration
        (on or before ``as_of`` when given). It says nothing about whether
        that calibration is still current; see the overdue gate for that.
        """
        used_as_standard = set(self._users)
        statuses = []
        for instrument in self.dataset.instruments:
            if instrument.is_national_reference:
                role = "national reference"
            elif instrument.id in used_as_standard:
                role = "reference standard"
            else:
                role = "instrument"
            history = self._by_instrument.get(instrument.id, [])
            if as_of is not None:
                history = [entry for entry in history if entry[0] <= as_of]
            if not history:
                statuses.append(
                    InstrumentStatus(
                        instrument.id,
                        role,
                        "no_records",
                        None,
                        None,
                        (),
                        "no dated calibration record",
                    )
                )
                continue
            latest_date, index = history[-1]
            result = self._verify_index(index)
            if result.is_root:
                status, detail = "root", "chain ends here (flagged as national reference)"
            elif result.ok:
                status = "traceable"
                detail = f"{result.depth} level(s) to {', '.join(result.roots)}"
            else:
                status = "not_traceable"
                first = result.issues[0]
                detail = f"[{first.code}] at record {first.record_id}: {first.message}"
                if len(result.issues) > 1:
                    detail += f" (+{len(result.issues) - 1} more)"
            statuses.append(
                InstrumentStatus(
                    instrument.id,
                    role,
                    status,
                    result.record_id,
                    latest_date,
                    result.roots,
                    detail,
                )
            )
        return statuses

    # -- reverse traceability ---------------------------------------------

    def out_of_tolerance_events(self) -> list[CalibrationRecord]:
        """Dated records whose as-found error is out of tolerance, oldest first."""
        events = [
            (record.date, index, record)
            for index, record in enumerate(self._records)
            if record.date is not None and record.as_found_out_of_tolerance
        ]
        events.sort(key=lambda item: (item[0], item[1]))
        return [record for _, _, record in events]

    def impact(
        self, standard_id: str, trigger: CalibrationRecord | str | None = None
    ) -> ImpactResult:
        """Calibrations to review after ``standard_id`` was found out of tolerance.

        ``trigger`` is the calibration of the standard at which the problem
        was found. When omitted, the standard's most recent record with an
        as-found out-of-tolerance result is used.

        The review window starts at the standard's last good calibration
        before the trigger (the most recent one whose as-left error was
        within tolerance), or is unbounded at the start when there is none.
        It ends on the trigger date when the standard was left within
        tolerance at the trigger; otherwise it runs to the standard's next
        calibration, or stays open when there is none. Both boundary dates
        are included, which is the cautious reading of day-resolution dates.

        Directly affected are the calibrations that used the standard inside
        the window. Transitively affected are calibrations that used an
        affected instrument while its affected calibration was the governing
        one, repeated to any depth.
        """
        history = self._by_instrument.get(standard_id, [])
        if trigger is None:
            candidates = [
                index
                for _, index in history
                if self._records[index].as_found_out_of_tolerance
            ]
            if not candidates:
                raise LookupError(
                    f"instrument {standard_id!r} has no dated calibration record "
                    f"with an as-found out-of-tolerance result"
                )
            trigger_index = candidates[-1]
        else:
            trigger_index = self._index_of(trigger)
        trigger_record = self._records[trigger_index]
        if trigger_record.instrument_id != standard_id:
            raise ValueError(
                f"record {trigger_record.record_id} belongs to instrument "
                f"{trigger_record.instrument_id}, not to {standard_id}"
            )
        if trigger_record.date is None:
            raise ValueError(
                f"record {trigger_record.record_id} has no calibration date"
            )

        trigger_key = (trigger_record.date, trigger_index)
        last_good: CalibrationRecord | None = None
        for key in reversed(history):
            if key < trigger_key and self._records[key[1]].as_left_out_of_tolerance is False:
                last_good = self._records[key[1]]
                break
        window_start = last_good.date if last_good else None

        if trigger_record.as_left_out_of_tolerance is False:
            window_end: date | None = trigger_record.date
        else:
            later = [key for key in history if key > trigger_key]
            window_end = later[0][0] if later else None

        affected: dict[int, ImpactedCalibration] = {}
        queue: list[int] = []
        for index in self._users.get(standard_id, []):
            record = self._records[index]
            if index == trigger_index or record.date is None:
                continue
            if window_start is not None and record.date < window_start:
                continue
            if window_end is not None and record.date > window_end:
                continue
            in_force = self._governing(standard_id, record.date)
            affected[index] = ImpactedCalibration(
                record.record_id,
                record.instrument_id,
                record.date,
                1,
                standard_id,
                None if in_force is None else self._records[in_force].record_id,
            )
            queue.append(index)

        while queue:
            current_index = queue.pop(0)
            current = self._records[current_index]
            depth = affected[current_index].depth
            for index in self._users.get(current.instrument_id, []):
                if index in affected or index == trigger_index:
                    continue
                record = self._records[index]
                if record.date is None:
                    continue
                if self._governing(current.instrument_id, record.date) != current_index:
                    continue
                affected[index] = ImpactedCalibration(
                    record.record_id,
                    record.instrument_id,
                    record.date,
                    depth + 1,
                    current.instrument_id,
                    current.record_id,
                )
                queue.append(index)

        ordered = sorted(
            affected.items(), key=lambda item: (item[1].depth, item[1].date, item[0])
        )
        return ImpactResult(
            standard_id=standard_id,
            trigger_record_id=trigger_record.record_id,
            trigger_date=trigger_record.date,
            last_good_record_id=last_good.record_id if last_good else None,
            window_start=window_start,
            window_end=window_end,
            affected=tuple(item for _, item in ordered),
        )

    def impact_all(self) -> list[ImpactResult]:
        """One impact analysis for every as-found out-of-tolerance event."""
        return [
            self.impact(record.instrument_id, record)
            for record in self.out_of_tolerance_events()
        ]


def traceability_findings(
    dataset: Dataset,
    config: GateConfig | None = None,
    graph: TraceabilityGraph | None = None,
) -> list[Finding]:
    """Traceability findings for every record in the dataset.

    A defect is reported with its own code (TR001 to TR003) at the record
    where the defective link sits. Records further down the hierarchy whose
    own links are sound but which depend on such a record receive a single
    TR004 finding instead of a repeat of the original defect.
    """
    graph = graph or TraceabilityGraph(dataset)
    findings: list[Finding] = []
    for result in graph.verify_all():
        for issue in result.direct_issues:
            findings.append(
                Finding(
                    _SEVERITY[issue.code],
                    issue.code,
                    result.record_id,
                    issue.message,
                    result.instrument_id,
                )
            )
        upstream = result.upstream_issues
        if upstream:
            first = upstream[0]
            message = (
                f"chain depends on {len(upstream)} upstream defect(s); nearest: "
                f"[{first.code}] at record {first.record_id} "
                f"({first.instrument_id}): {first.message}"
            )
            findings.append(
                Finding(
                    _SEVERITY[UPSTREAM_DEFECT],
                    UPSTREAM_DEFECT,
                    result.record_id,
                    message,
                    result.instrument_id,
                )
            )
    return apply_severity_overrides(findings, config)
