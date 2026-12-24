from datetime import date, timedelta

import pytest

from calgov import gates
from calgov.gates import CRITICAL, MAJOR, MINOR, Finding, GateConfig, run_gates
from calgov.records import add_months
from factories import AS_OF, by_id, clean_lab, inst, rec


def codes(findings):
    return sorted(f.code for f in findings)


def only(findings, code):
    matching = [f for f in findings if f.code == code]
    assert len(matching) == 1, f"expected one {code}, got {findings}"
    return matching[0]


def test_clean_dataset_has_no_findings():
    assert run_gates(clean_lab(), AS_OF) == []


def test_finding_shape():
    finding = Finding(MAJOR, "CG001", "R1", "message")
    assert (finding.severity, finding.code, finding.record_id, finding.message) == (
        "major",
        "CG001",
        "R1",
        "message",
    )
    assert finding.instrument_id is None


# -- CG001 -----------------------------------------------------------------


@pytest.mark.parametrize("field", gates.REQUIRED_FIELDS)
def test_missing_required_field(field):
    dataset = clean_lab()
    # PG-1/1 is not the latest record of PG-1, so a missing date or due date
    # cannot also make the instrument look overdue.
    setattr(by_id(dataset, "PG-1/1"), field, None)
    assert gates.check_completeness(clean_lab()) == []
    finding = only(gates.check_completeness(dataset), "CG001")
    assert finding.severity == MAJOR
    assert finding.record_id == "PG-1/1"
    assert finding.instrument_id == "PG-1"
    assert field in finding.message


def test_several_missing_fields_give_one_finding_per_record():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/1")
    record.technician = None
    record.procedure_id = None
    finding = only(gates.check_completeness(dataset), "CG001")
    assert "technician" in finding.message and "procedure_id" in finding.message


# -- CG002 / CG003 ---------------------------------------------------------


def test_due_date_before_calibration_date():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/1")
    record.due_date = record.date - timedelta(days=1)
    assert codes(gates.check_dates(dataset)) == ["CG002"]
    assert only(gates.check_dates(dataset), "CG002").record_id == "PG-1/1"


def test_due_date_equal_to_calibration_date():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/1")
    record.due_date = record.date
    assert codes(gates.check_dates(dataset)) == ["CG002"]


def test_due_date_beyond_approved_interval_is_major():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/1")
    record.due_date = add_months(record.date, 18)
    finding = only(gates.check_dates(dataset), "CG003")
    assert finding.severity == MAJOR
    assert "later" in finding.message


def test_due_date_short_of_approved_interval_is_minor():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/1")
    record.due_date = add_months(record.date, 6)
    finding = only(gates.check_dates(dataset), "CG003")
    assert finding.severity == MINOR
    assert "earlier" in finding.message


def test_interval_tolerance_in_days_is_configurable():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/1")
    record.due_date = add_months(record.date, 12) + timedelta(days=5)
    assert gates.check_dates(dataset) == []
    assert codes(gates.check_dates(dataset, GateConfig(interval_tolerance_days=0))) == ["CG003"]


def test_dates_gate_is_silent_on_clean_data():
    assert gates.check_dates(clean_lab()) == []


# -- CG004 / CG005 ---------------------------------------------------------


def test_duplicate_record_id():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").record_id = "PG-1/1"
    finding = only(gates.check_duplicates(dataset), "CG004")
    assert finding.record_id == "PG-1/1"
    assert finding.severity == MAJOR


def test_duplicate_certificate_number():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").certificate_number = by_id(dataset, "WS-1/1").certificate_number
    finding = only(gates.check_duplicates(dataset), "CG005")
    assert finding.record_id == "PG-1/2"
    assert "WS-1/1" in finding.message


def test_three_records_sharing_a_certificate_give_two_findings():
    dataset = clean_lab()
    for record in dataset.records[:3]:
        record.certificate_number = "SAME"
    assert codes(gates.check_duplicates(dataset)) == ["CG005", "CG005"]


def test_missing_certificates_are_not_duplicates_of_each_other():
    dataset = clean_lab()
    for record in dataset.records:
        record.certificate_number = None
    assert gates.check_duplicates(dataset) == []


def test_duplicates_gate_is_silent_on_clean_data():
    assert gates.check_duplicates(clean_lab()) == []


# -- CG006 -----------------------------------------------------------------


@pytest.mark.parametrize(
    "field, value, text",
    [
        ("expanded_uncertainty", None, "expanded uncertainty is missing"),
        ("expanded_uncertainty", 0.0, "not positive"),
        ("expanded_uncertainty", -0.1, "not positive"),
        ("coverage_factor", None, "coverage factor is missing"),
        ("coverage_factor", 0.0, "not positive"),
    ],
)
def test_uncertainty_gate(field, value, text):
    dataset = clean_lab()
    setattr(by_id(dataset, "PG-1/2"), field, value)
    finding = only(gates.check_uncertainty(dataset), "CG006")
    assert finding.record_id == "PG-1/2"
    assert text in finding.message


def test_uncertainty_gate_is_silent_on_clean_data():
    assert gates.check_uncertainty(clean_lab()) == []


# -- CG007 / CG008 ---------------------------------------------------------


def test_as_found_out_of_tolerance_on_an_instrument_is_major():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").as_found_error = -0.51
    finding = only(gates.check_as_found(dataset), "CG007")
    assert finding.severity == MAJOR
    assert finding.record_id == "PG-1/2"


def test_as_found_out_of_tolerance_on_a_standard_is_critical():
    dataset = clean_lab()
    by_id(dataset, "WS-1/2").as_found_error = 0.08
    finding = only(gates.check_as_found(dataset), "CG007")
    assert finding.severity == CRITICAL
    assert "impact review" in finding.message


def test_error_exactly_at_the_tolerance_is_within_tolerance():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/2")
    record.as_found_error = 0.5
    record.as_left_error = -0.5
    assert gates.check_as_found(dataset) == []
    assert gates.check_as_left(dataset) == []


def test_as_left_out_of_tolerance_with_pass_decision_is_critical():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").as_left_error = 0.7
    finding = only(gates.check_as_left(dataset), "CG008")
    assert finding.severity == CRITICAL
    assert gates.check_as_found(dataset) == []


def test_as_left_out_of_tolerance_with_fail_decision_is_major():
    dataset = clean_lab()
    record = by_id(dataset, "PG-1/2")
    record.as_left_error = 0.7
    record.decision = "fail"
    finding = only(gates.check_as_left(dataset), "CG008")
    assert finding.severity == MAJOR
    assert "removed from service" in finding.message


def test_tolerance_gates_are_silent_on_clean_data():
    assert gates.check_as_found(clean_lab()) == []
    assert gates.check_as_left(clean_lab()) == []


# -- CG009 -----------------------------------------------------------------


def test_low_test_uncertainty_ratio():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").expanded_uncertainty = 0.2  # 0.5 / 0.2 = 2.5
    finding = only(gates.check_tur(dataset), "CG009")
    assert finding.severity == MINOR
    assert "2.50:1" in finding.message


def test_ratio_exactly_at_the_minimum_passes():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").expanded_uncertainty = 0.125  # exactly 4:1
    assert gates.check_tur(dataset) == []


def test_minimum_ratio_is_configurable():
    dataset = clean_lab()  # every record is 5:1
    assert gates.check_tur(dataset, GateConfig(min_tur=3.0)) == []
    assert len(gates.check_tur(dataset, GateConfig(min_tur=10.0))) == len(dataset.records)


def test_tur_gate_skips_records_without_usable_uncertainty():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").expanded_uncertainty = None
    by_id(dataset, "PG-1/1").expanded_uncertainty = 0.0
    assert gates.check_tur(dataset) == []


# -- CG010 -----------------------------------------------------------------


def test_overdue_instrument():
    dataset = clean_lab()
    late = date(2026, 3, 1)  # PG-1 was due 2026-02-20
    findings = [f for f in gates.check_overdue(dataset, late) if f.instrument_id == "PG-1"]
    finding = only(findings, "CG010")
    assert finding.severity == MAJOR
    assert finding.record_id == "PG-1/2"
    item = [i for i in gates.overdue_items(dataset, late) if i.instrument_id == "PG-1"][0]
    assert item.days_overdue == 9
    assert item.due_date == date(2026, 2, 20)


def test_overdue_high_criticality_instrument_is_critical():
    dataset = clean_lab()
    dataset.instruments[2].criticality = "high"
    findings = [f for f in gates.check_overdue(dataset, date(2026, 3, 1)) if f.instrument_id == "PG-1"]
    assert only(findings, "CG010").severity == CRITICAL


def test_instrument_due_on_the_as_of_date_is_not_overdue():
    dataset = clean_lab()
    assert [i.instrument_id for i in gates.overdue_items(dataset, date(2026, 1, 10))] == []
    assert [i.instrument_id for i in gates.overdue_items(dataset, date(2026, 1, 11))] == ["RS-1"]


def test_instrument_without_any_record_is_reported():
    dataset = clean_lab()
    dataset.instruments.append(inst("PG-2"))
    finding = only(gates.check_overdue(dataset, AS_OF), "CG010")
    assert finding.instrument_id == "PG-2"
    assert finding.record_id is None
    assert "no calibration record" in finding.message


def test_overdue_uses_the_latest_record_on_or_before_the_as_of_date():
    dataset = clean_lab()
    # Seen from mid-2024 the 2025 records do not exist yet and nothing is overdue.
    assert gates.check_overdue(dataset, date(2024, 6, 1)) == []
    # Without the 2025 recalibration PG-1 would be overdue on AS_OF.
    dataset.records.remove(by_id(dataset, "PG-1/2"))
    assert [f.instrument_id for f in gates.check_overdue(dataset, AS_OF)] == ["PG-1"]


def test_a_calibration_after_the_as_of_date_does_not_hide_an_overdue_state():
    dataset = clean_lab()
    late = by_id(dataset, "PG-1/2")
    late.date = date(2025, 4, 1)  # PG-1/1 fell due on 2025-03-01
    late.due_date = date(2026, 4, 1)
    assert [i.instrument_id for i in gates.overdue_items(dataset, date(2025, 3, 15))] == ["PG-1"]
    assert gates.overdue_items(dataset, date(2025, 4, 1)) == []


def test_overdue_gate_is_silent_on_clean_data():
    assert gates.check_overdue(clean_lab(), AS_OF) == []


# -- CG011 / CG012 ---------------------------------------------------------


def test_unknown_instrument_id():
    dataset = clean_lab()
    dataset.records.append(rec("X/1", "PG-404", date(2025, 3, 1), ["WS-1"]))
    finding = only(gates.check_references(dataset), "CG011")
    assert finding.record_id == "X/1"
    assert finding.instrument_id == "PG-404"


def test_unknown_standard_id():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").reference_standard_ids = ["WS-1", "WS-404"]
    finding = only(gates.check_references(dataset), "CG012")
    assert finding.record_id == "PG-1/2"
    assert "WS-404" in finding.message and "WS-1," not in finding.message


def test_references_gate_is_silent_on_clean_data():
    assert gates.check_references(clean_lab()) == []


# -- configuration ---------------------------------------------------------


def test_severity_overrides_apply_to_run_gates():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").expanded_uncertainty = 0.2
    config = GateConfig(severity_overrides={"CG009": CRITICAL})
    assert only(run_gates(dataset, AS_OF, config), "CG009").severity == CRITICAL


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_tur": 0},
        {"interval_tolerance_days": -1},
        {"severity_overrides": {"CG999": "major"}},
        {"severity_overrides": {"CG009": "severe"}},
    ],
)
def test_invalid_configuration_is_rejected(kwargs):
    with pytest.raises(ValueError):
        GateConfig(**kwargs)


def test_each_defect_gives_exactly_its_own_code_in_a_full_run():
    """One defect at a time, run through all gates: no collateral findings."""
    cases = {
        "CG001": lambda r: setattr(r, "technician", None),
        "CG002": lambda r: setattr(r, "due_date", r.date - timedelta(days=3)),
        "CG003": lambda r: setattr(r, "due_date", add_months(r.date, 24)),
        "CG006": lambda r: setattr(r, "coverage_factor", None),
        "CG007": lambda r: setattr(r, "as_found_error", 0.9),
        "CG009": lambda r: setattr(r, "expanded_uncertainty", 0.3),
    }
    for code, mutate in cases.items():
        dataset = clean_lab()
        mutate(by_id(dataset, "PG-1/1"))
        assert codes(run_gates(dataset, AS_OF)) == [code]
