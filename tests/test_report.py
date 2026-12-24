from datetime import date

from calgov.audit import run_audit
from calgov.integrity import seal
from calgov.report import DISCLAIMER, build_report, render_report
from calgov.sample import SAMPLE_AS_OF, make_sample
from factories import AS_OF, by_id, clean_lab

SECTIONS = [
    "# Calibration audit-readiness report",
    "## Summary",
    "## Findings",
    "## Traceability status",
    "## Overdue instruments",
    "## Impact analysis",
    "## Record integrity (hash chain)",
    "## Scope of this report",
]


def test_report_has_all_sections_in_order():
    report = build_report(make_sample(), SAMPLE_AS_OF)
    positions = [report.index(section) for section in SECTIONS]
    assert positions == sorted(positions)
    assert "**As-of date:** 2026-06-30" in report
    assert DISCLAIMER in report
    assert "synthetic" in report


def test_summary_counts_match_the_audit():
    dataset = make_sample()
    result = run_audit(dataset, SAMPLE_AS_OF)
    report = render_report(result)
    for severity, count in result.counts.items():
        assert f"| {severity} | {count} |" in report
    assert f"| **total** | {len(result.findings)} |" in report
    assert f"**Result: {result.counts['critical']} critical finding(s).**" in report


def test_every_finding_appears_in_the_findings_table():
    result = run_audit(make_sample(), SAMPLE_AS_OF)
    report = render_report(result)
    for finding in result.findings:
        assert f"| {finding.severity} | {finding.code} | {finding.record_id} | {finding.instrument_id} |" in report


def test_clean_report():
    report = build_report(clean_lab(), AS_OF)
    assert "**Result: no findings from the checks this tool performs.**" in report
    assert "## Findings\n\nNone." in report
    assert f"None on {AS_OF}." in report
    assert "No as-found out-of-tolerance events." in report
    assert "No sealed log was supplied" in report
    assert "3 of 3" in report


def test_report_sections_reflect_the_data():
    dataset = clean_lab()
    by_id(dataset, "WS-1/2").as_found_error = 0.09
    report = build_report(dataset, date(2026, 3, 1))
    # Overdue table: all three instruments have fallen due by March 2026.
    assert "| PG-1 | medium | PG-1/2 | 2025-02-20 | 2026-02-20 | 9 |" in report
    # Impact section: PG-1/1 was calibrated with WS-1 between WS-1/1 and WS-1/2.
    assert "### WS-1, record WS-1/2 (2025-01-20)" in report
    assert "- Last good calibration: WS-1/1 (2024-02-01)" in report
    assert "| 1 | PG-1/1 | PG-1 | 2024-03-01 | WS-1 (under its calibration WS-1/1) |" in report
    # Traceability table.
    assert "| RS-1 | national reference | RS-1/1 | 2024-01-10 | root |" in report
    assert "| PG-1 | instrument | PG-1/2 | 2025-02-20 | traceable | 2 level(s) to RS-1 |" in report


def test_report_with_a_valid_log():
    dataset = clean_lab()
    report = build_report(dataset, AS_OF, log=seal(dataset))
    assert "Sealed log, hash chain: PASS" in report
    assert "Dataset against sealed log: PASS" in report
    assert "Hash chain: sealed log verified and dataset matches it" in report


def test_report_with_a_dataset_changed_after_sealing():
    dataset = clean_lab()
    log = seal(dataset)
    by_id(dataset, "PG-1/2").as_left_error = 0.0
    result = run_audit(dataset, AS_OF, log=log)
    assert [f.code for f in result.findings] == ["IN002"]
    assert result.has_critical
    report = render_report(result)
    assert "Dataset against sealed log: FAIL" in report
    assert "Hash chain: **verification failed**" in report


def test_report_with_a_tampered_log():
    dataset = clean_lab()
    log = seal(dataset)
    log["entries"][5]["payload"]["technician"] = "Somebody else"
    result = run_audit(dataset, AS_OF, log=log)
    assert sorted(f.code for f in result.findings) == ["IN001", "IN002"]
    report = render_report(result)
    assert "Sealed log, hash chain: FAIL" in report
    assert "- First failing entry: 5" in report


def test_report_is_deterministic_and_escapes_table_cells():
    dataset = clean_lab()
    dataset.records[2].record_id = "PG|1"
    dataset.records[2].technician = None
    first = build_report(dataset, AS_OF)
    assert first == build_report(dataset, AS_OF)
    assert "PG\\|1" in first
