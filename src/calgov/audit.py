"""Run every check on a dataset and collect the results in one object."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from .gates import (
    CRITICAL,
    SEVERITIES,
    Finding,
    GateConfig,
    OverdueItem,
    apply_severity_overrides,
    overdue_items,
    run_gates,
    severity_rank,
)
from .integrity import VerificationResult, compare_to_dataset, seal, verify
from .records import Dataset
from .traceability import (
    ImpactResult,
    InstrumentStatus,
    TraceabilityGraph,
    traceability_findings,
)

__all__ = ["AuditResult", "IntegrityStatus", "run_audit"]


@dataclass(frozen=True)
class IntegrityStatus:
    """Hash-chain information gathered during an audit.

    ``current_head`` is the head hash of a chain built over the dataset as it
    was audited. ``log_verification`` and ``dataset_match`` are ``None`` when
    no sealed log was supplied.
    """

    current_head: str
    current_entries: int
    log_supplied: bool
    log_verification: VerificationResult | None
    dataset_match: VerificationResult | None

    @property
    def ok(self) -> bool | None:
        """True/False when a log was supplied, ``None`` when it was not."""
        if not self.log_supplied:
            return None
        return bool(self.log_verification.ok and self.dataset_match.ok)


@dataclass(frozen=True)
class AuditResult:
    """Everything the audit-readiness report is built from."""

    as_of: date
    instrument_count: int
    record_count: int
    metadata: dict[str, Any]
    findings: tuple[Finding, ...]
    instrument_status: tuple[InstrumentStatus, ...]
    overdue: tuple[OverdueItem, ...]
    impacts: tuple[ImpactResult, ...]
    integrity: IntegrityStatus

    def count(self, severity: str) -> int:
        return sum(1 for finding in self.findings if finding.severity == severity)

    @property
    def counts(self) -> dict[str, int]:
        return {severity: self.count(severity) for severity in SEVERITIES}

    @property
    def has_critical(self) -> bool:
        return self.count(CRITICAL) > 0


def run_audit(
    dataset: Dataset,
    as_of: date,
    config: GateConfig | None = None,
    log: dict[str, Any] | None = None,
) -> AuditResult:
    """Run the data-quality gates, traceability checks and integrity checks.

    ``log`` is an optional sealed audit log (see :func:`calgov.integrity.seal`).
    When given, the log is verified and compared with the dataset, and a
    failure of either is reported as a critical finding.
    """
    config = config or GateConfig()
    graph = TraceabilityGraph(dataset)

    findings = run_gates(dataset, as_of, config)
    findings += traceability_findings(dataset, config, graph)

    current = seal(dataset)
    log_verification = dataset_match = None
    if log is not None:
        log_verification = verify(log)
        dataset_match = compare_to_dataset(log, dataset)
        integrity_findings = []
        if not log_verification.ok:
            integrity_findings.append(
                Finding(CRITICAL, "IN001", None, log_verification.reason)
            )
        if not dataset_match.ok:
            integrity_findings.append(
                Finding(CRITICAL, "IN002", None, dataset_match.reason)
            )
        findings += apply_severity_overrides(integrity_findings, config)

    findings.sort(
        key=lambda f: (
            severity_rank(f.severity),
            f.code,
            f.instrument_id or "",
            f.record_id or "",
        )
    )

    return AuditResult(
        as_of=as_of,
        instrument_count=len(dataset.instruments),
        record_count=len(dataset.records),
        metadata=dict(dataset.metadata),
        findings=tuple(findings),
        instrument_status=tuple(graph.instrument_status(as_of)),
        overdue=tuple(overdue_items(dataset, as_of)),
        impacts=tuple(graph.impact_all()),
        integrity=IntegrityStatus(
            current_head=current["head"],
            current_entries=current["count"],
            log_supplied=log is not None,
            log_verification=log_verification,
            dataset_match=dataset_match,
        ),
    )
