from collections import Counter
from pathlib import Path

import pytest

from calgov.audit import run_audit
from calgov.gates import CODES
from calgov.integrity import load_log, seal
from calgov.records import load_json, save_json
from calgov.report import build_report
from calgov.sample import DEFAULT_SEED, SAMPLE_AS_OF, make_sample
from calgov.traceability import TraceabilityGraph

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def triples(findings):
    return Counter((f.code, f.record_id, f.instrument_id) for f in findings)


def planted(dataset):
    return Counter(
        (d["code"], d["record_id"], d["instrument_id"])
        for d in dataset.metadata["planted_defects"]
    )


def test_sample_shape():
    dataset = make_sample()
    assert len(dataset.instruments) == 33
    roots = [i for i in dataset.instruments if i.is_national_reference]
    assert len(roots) == 3
    assert len(dataset.records) > 100
    years = {r.date.year for r in dataset.records}
    assert {2023, 2024, 2025, 2026} <= years
    assert dataset.metadata["synthetic"] is True
    # Three levels: reference <- working standard <- process instrument.
    graph = TraceabilityGraph(make_sample(with_defects=False))
    assert {s.status for s in graph.instrument_status()} == {"root", "traceable"}
    assert max(result.depth for result in graph.verify_all()) == 2


def test_sample_is_deterministic():
    assert make_sample().to_dict() == make_sample().to_dict()
    assert make_sample(seed=1).to_dict() != make_sample(seed=2).to_dict()


def test_clean_sample_has_zero_findings():
    dataset = make_sample(with_defects=False)
    result = run_audit(dataset, SAMPLE_AS_OF)
    assert result.findings == ()
    assert result.overdue == ()
    assert result.impacts == ()
    assert dataset.metadata["planted_defects"] == []


@pytest.mark.parametrize("seed", [1, 2, 3, 99, 2024])
def test_clean_sample_is_clean_for_other_seeds(seed):
    dataset = make_sample(seed=seed, with_defects=False)
    assert run_audit(dataset, SAMPLE_AS_OF).findings == ()


def test_defect_sample_yields_exactly_the_planted_findings():
    dataset = make_sample()
    result = run_audit(dataset, SAMPLE_AS_OF)
    assert triples(result.findings) == planted(dataset)
    assert result.has_critical


@pytest.mark.parametrize("seed", [1, 2, 3, 99, 2024])
def test_planted_findings_match_for_other_seeds(seed):
    dataset = make_sample(seed=seed)
    assert triples(run_audit(dataset, SAMPLE_AS_OF).findings) == planted(dataset)


def test_every_record_level_check_is_represented_in_the_sample():
    dataset = make_sample()
    codes = {d["code"] for d in dataset.metadata["planted_defects"]}
    expected = {code for code in CODES if code[:2] in ("CG", "TR")}
    assert codes == expected


def test_both_severities_of_planted_variants_appear():
    result = run_audit(make_sample(), SAMPLE_AS_OF)
    severities = {}
    for finding in result.findings:
        severities.setdefault(finding.code, set()).add(finding.severity)
    assert severities["CG003"] == {"major", "minor"}   # too long and too short
    assert severities["CG007"] == {"critical", "major"}  # on a standard and on an instrument
    assert severities["CG010"] == {"critical", "major"}  # high and low criticality
    assert result.counts["critical"] > 0 and result.counts["minor"] > 0


def test_sample_impact_analyses():
    dataset = make_sample()
    graph = TraceabilityGraph(dataset)
    working = graph.impact("WS-P-01")
    assert working.affected and {item.depth for item in working.affected} == {1}
    assert {item.instrument_id[:2] for item in working.affected} == {"PG"}
    reference = graph.impact("RS-Q-01")
    assert {item.depth for item in reference.affected} == {1, 2}
    assert {i.instrument_id for i in reference.affected if i.depth == 1} <= {"WS-Q-01", "WS-Q-02"}
    assert all(i.instrument_id.startswith("TW") for i in reference.affected if i.depth == 2)
    # Every affected calibration lies inside or after the start of the window.
    for impact in (working, reference):
        assert all(item.date >= impact.window_start for item in impact.affected)


# -- committed example files stay in step with the generator -----------------


def test_committed_sample_dataset_matches_the_generator(tmp_path):
    fresh = tmp_path / "sample_lab.json"
    save_json(make_sample(DEFAULT_SEED), fresh)
    committed = (EXAMPLES / "sample_lab.json").read_text(encoding="utf-8")
    assert committed == fresh.read_text(encoding="utf-8")


def test_committed_sample_log_matches_the_dataset():
    dataset = load_json(EXAMPLES / "sample_lab.json")
    assert load_log(EXAMPLES / "sample_audit_log.json") == seal(dataset)


def test_committed_sample_report_matches_the_generator():
    dataset = load_json(EXAMPLES / "sample_lab.json")
    log = load_log(EXAMPLES / "sample_audit_log.json")
    report = build_report(dataset, SAMPLE_AS_OF, log=log)
    committed = (EXAMPLES / "sample_report.md").read_text(encoding="utf-8")
    assert committed == report
