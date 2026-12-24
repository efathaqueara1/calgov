"""calgov: measurement-governance checks for calibration records.

Data-quality gates, traceability-chain validation, reverse impact analysis,
a tamper-evident audit log and a Markdown audit-readiness report, using only
the Python standard library.

The checks are engineering checks. They do not certify anything and passing
them does not mean a laboratory conforms to ISO/IEC 17025.
"""

__version__ = "0.1.0"

from .audit import AuditResult, IntegrityStatus, run_audit
from .gates import (
    CODES,
    CRITICAL,
    MAJOR,
    MINOR,
    Finding,
    GateConfig,
    OverdueItem,
    overdue_items,
    run_gates,
)
from .integrity import (
    IntegrityError,
    VerificationResult,
    canonical_json,
    compare_to_dataset,
    load_log,
    save_log,
    seal,
    verify,
)
from .records import (
    CalibrationRecord,
    Dataset,
    Instrument,
    RecordValidationError,
    add_months,
    load_csv,
    load_json,
    save_csv,
    save_json,
)
from .report import build_report, render_report
from .sample import DEFAULT_SEED, SAMPLE_AS_OF, make_sample
from .traceability import (
    ChainIssue,
    ChainResult,
    ImpactedCalibration,
    ImpactResult,
    InstrumentStatus,
    TraceabilityGraph,
    traceability_findings,
)

__all__ = [
    "__version__",
    "AuditResult",
    "CODES",
    "CRITICAL",
    "CalibrationRecord",
    "ChainIssue",
    "ChainResult",
    "DEFAULT_SEED",
    "Dataset",
    "Finding",
    "GateConfig",
    "ImpactResult",
    "ImpactedCalibration",
    "Instrument",
    "InstrumentStatus",
    "IntegrityError",
    "IntegrityStatus",
    "MAJOR",
    "MINOR",
    "OverdueItem",
    "RecordValidationError",
    "SAMPLE_AS_OF",
    "TraceabilityGraph",
    "VerificationResult",
    "add_months",
    "build_report",
    "canonical_json",
    "compare_to_dataset",
    "load_csv",
    "load_json",
    "load_log",
    "make_sample",
    "overdue_items",
    "render_report",
    "run_audit",
    "run_gates",
    "save_csv",
    "save_json",
    "save_log",
    "seal",
    "traceability_findings",
    "verify",
]
