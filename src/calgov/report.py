"""Markdown audit-readiness report."""

from __future__ import annotations

from datetime import date
from typing import Any

from . import __version__
from .audit import AuditResult, run_audit
from .gates import CODES, SEVERITIES, GateConfig
from .records import Dataset

__all__ = ["render_report", "build_report"]

DISCLAIMER = (
    "This report lists the results of automated engineering checks on the "
    "records supplied. It is not a certificate, an assessment or a statement "
    "of conformity with ISO/IEC 17025 or any other standard, and it is not "
    "endorsed by any accreditation body. A report without findings does not "
    "mean that a laboratory conforms to a standard."
)


def _cell(value: Any) -> str:
    if value is None or value == "":
        return "-"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return lines


def render_report(result: AuditResult) -> str:
    """Render an :class:`~calgov.audit.AuditResult` as Markdown.

    The output depends only on the audit result, so the same dataset and
    as-of date always give the same report.
    """
    counts = result.counts
    total = len(result.findings)
    status = result.instrument_status
    traceable = sum(1 for s in status if s.status in ("root", "traceable"))
    impacts_with_work = [i for i in result.impacts if i.affected]
    to_review = sum(len(i.affected) for i in impacts_with_work)
    integrity = result.integrity

    out: list[str] = ["# Calibration audit-readiness report", ""]
    out.append(f"- **As-of date:** {result.as_of}")
    out.append(
        f"- **Dataset:** {result.instrument_count} instruments, "
        f"{result.record_count} calibration records"
    )
    out.append(f"- **Produced by:** calgov {__version__}")
    if result.metadata.get("synthetic"):
        out.append(
            "- **Data notice:** the dataset declares itself synthetic; it does "
            "not describe a real laboratory"
        )
    out += ["", f"> {DISCLAIMER}", ""]

    # -- summary -----------------------------------------------------------
    out += ["## Summary", ""]
    out += _table(
        ["Severity", "Findings"],
        [[severity, counts[severity]] for severity in SEVERITIES] + [["**total**", total]],
    )
    out.append("")
    if result.has_critical:
        out.append(
            f"**Result: {counts['critical']} critical finding(s).** These need "
            f"to be resolved or explained before the records are presented for audit."
        )
    elif total:
        out.append(
            "**Result: no critical findings.** The major and minor findings "
            "below still need review."
        )
    else:
        out.append("**Result: no findings from the checks this tool performs.**")
    out.append("")
    out.append(
        f"- Instruments whose latest calibration has an unbroken chain to a "
        f"national reference: {traceable} of {len(status)}"
    )
    out.append(f"- Instruments overdue on the as-of date: {len(result.overdue)}")
    out.append(
        f"- As-found out-of-tolerance events: {len(result.impacts)}, of which "
        f"{len(impacts_with_work)} have downstream calibrations to review "
        f"({to_review} calibration(s) in total)"
    )
    if integrity.ok is None:
        out.append("- Hash chain: no sealed log supplied, nothing verified")
    elif integrity.ok:
        out.append("- Hash chain: sealed log verified and dataset matches it")
    else:
        out.append("- Hash chain: **verification failed**")
    out.append("")

    by_code: dict[str, int] = {}
    for finding in result.findings:
        by_code[finding.code] = by_code.get(finding.code, 0) + 1
    if by_code:
        out += ["### Findings by check", ""]
        out += _table(
            ["Code", "Check", "Description", "Count"],
            [
                [code, CODES[code][0], CODES[code][1], by_code[code]]
                for code in sorted(by_code)
            ],
        )
        out.append("")

    # -- findings ----------------------------------------------------------
    out += ["## Findings", ""]
    if result.findings:
        out += _table(
            ["Severity", "Code", "Record", "Instrument", "Message"],
            [
                [f.severity, f.code, f.record_id, f.instrument_id, f.message]
                for f in result.findings
            ],
        )
    else:
        out.append("None.")
    out.append("")

    # -- traceability ------------------------------------------------------
    out += ["## Traceability status", ""]
    out.append(
        "Status of each instrument's most recent calibration on or before the "
        "as-of date. `traceable` means every standard in the chain had a "
        "calibration that was performed and not yet due on the date it was "
        "used, up to an instrument flagged as national reference."
    )
    out.append("")
    if status:
        out += _table(
            ["Instrument", "Role", "Latest record", "Date", "Status", "Detail"],
            [
                [
                    s.instrument_id,
                    s.role,
                    s.latest_record_id,
                    s.latest_date,
                    s.status.replace("_", " "),
                    s.detail,
                ]
                for s in status
            ],
        )
    else:
        out.append("The instrument register is empty.")
    out.append("")

    # -- overdue -----------------------------------------------------------
    out += ["## Overdue instruments", ""]
    if result.overdue:
        out += _table(
            ["Instrument", "Criticality", "Last record", "Last calibration", "Due date", "Days overdue", "Note"],
            [
                [
                    item.instrument_id,
                    item.criticality,
                    item.last_record_id,
                    item.last_calibration,
                    item.due_date,
                    item.days_overdue,
                    "" if item.days_overdue is not None else item.reason,
                ]
                for item in result.overdue
            ],
        )
    else:
        out.append(f"None on {result.as_of}.")
    out.append("")

    # -- impact ------------------------------------------------------------
    out += ["## Impact analysis", ""]
    out.append(
        "For each calibration with an as-found out-of-tolerance result: the "
        "calibrations performed with that instrument since its last good "
        "calibration, followed through every level that depends on them."
    )
    out.append("")
    if not result.impacts:
        out += ["No as-found out-of-tolerance events.", ""]
    for impact in result.impacts:
        out.append(
            f"### {impact.standard_id}, record {impact.trigger_record_id} "
            f"({impact.trigger_date})"
        )
        out.append("")
        if impact.last_good_record_id:
            out.append(
                f"- Last good calibration: {impact.last_good_record_id} "
                f"({impact.window_start})"
            )
        else:
            out.append("- Last good calibration: none on record")
        start = str(impact.window_start) if impact.window_start else "the earliest record"
        end = str(impact.window_end) if impact.window_end else "open (no later calibration)"
        out.append(f"- Review window: {start} to {end}, boundary dates included")
        if impact.window_end != impact.trigger_date:
            out.append(
                "- The window runs past the date of the finding because the "
                "instrument was not left within tolerance at that calibration"
            )
        out.append(f"- Calibrations to review: {len(impact.affected)}")
        out.append("")
        if impact.affected:
            out += _table(
                ["Level", "Record", "Instrument", "Date", "Standard used"],
                [
                    [
                        item.depth,
                        item.record_id,
                        item.instrument_id,
                        item.date,
                        f"{item.via_standard_id} (under its calibration "
                        f"{item.via_record_id or 'not on record'})",
                    ]
                    for item in impact.affected
                ],
            )
            out.append("")

    # -- integrity ---------------------------------------------------------
    out += ["## Record integrity (hash chain)", ""]
    if integrity.log_supplied:
        chain = integrity.log_verification
        match = integrity.dataset_match
        out.append(
            f"- Sealed log, hash chain: {'PASS' if chain.ok else 'FAIL'} - {chain.reason}"
        )
        if not chain.ok and chain.first_bad_index is not None:
            out.append(f"- First failing entry: {chain.first_bad_index}")
        out.append(
            f"- Dataset against sealed log: {'PASS' if match.ok else 'FAIL'} - {match.reason}"
        )
    else:
        out.append(
            "- No sealed log was supplied, so no verification was performed."
        )
    out.append(
        f"- Head hash of the dataset as audited ({integrity.current_entries} "
        f"entries): `{integrity.current_head}`"
    )
    out.append("")
    out.append(
        "A hash chain shows that records were changed; it does not prevent "
        "the change. Keep the head hash somewhere separate from the log."
    )
    out.append("")

    # -- scope -------------------------------------------------------------
    out += ["## Scope of this report", ""]
    out.append(
        "The checks are engineering checks defined by the calgov project. "
        "They are informed by ISO/IEC 17025:2017 and ILAC P10 but do not "
        "reproduce or replace either document. Severities and the test "
        "uncertainty ratio threshold are configurable defaults, not "
        "requirements of a standard. The tool reads what the records say; it "
        "cannot tell whether the records are true."
    )
    out.append("")
    return "\n".join(out)


def build_report(
    dataset: Dataset,
    as_of: date,
    config: GateConfig | None = None,
    log: dict[str, Any] | None = None,
) -> str:
    """Audit ``dataset`` and return the Markdown report."""
    return render_report(run_audit(dataset, as_of, config, log))
