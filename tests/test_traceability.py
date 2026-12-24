from datetime import date, timedelta

import pytest

from calgov.records import Dataset
from calgov.traceability import (
    BROKEN_CHAIN,
    CYCLE,
    STANDARD_EXPIRED,
    UPSTREAM_DEFECT,
    TraceabilityGraph,
    traceability_findings,
)
from factories import by_id, clean_lab, inst, rec


def finding_set(dataset):
    return {(f.code, f.record_id) for f in traceability_findings(dataset)}


# -- forward: valid chains -------------------------------------------------


def test_valid_chain_reaches_the_national_reference():
    graph = TraceabilityGraph(clean_lab())
    result = graph.verify("PG-1/2")
    assert result.ok
    assert result.roots == ("RS-1",)
    assert result.depth == 2
    assert not result.is_root


def test_root_record_is_its_own_chain_end():
    result = TraceabilityGraph(clean_lab()).verify("RS-1/1")
    assert result.ok and result.is_root
    assert result.roots == ("RS-1",)
    assert result.depth == 0


def test_every_record_of_a_clean_dataset_passes():
    dataset = clean_lab()
    assert all(result.ok for result in TraceabilityGraph(dataset).verify_all())
    assert traceability_findings(dataset) == []


def test_graph_views():
    graph = TraceabilityGraph(clean_lab())
    assert graph.standards_of("PG-1") == ["WS-1"]
    assert graph.users_of("RS-1") == ["WS-1"]
    assert graph.edges()["PG-1"] == {"WS-1": ["PG-1/1", "PG-1/2"]}
    assert graph.governing_calibration("WS-1", date(2025, 1, 19)).record_id == "WS-1/1"
    assert graph.governing_calibration("WS-1", date(2025, 1, 20)).record_id == "WS-1/2"
    assert graph.governing_calibration("WS-1", date(2024, 1, 31)) is None


def test_standard_calibrated_and_used_on_the_same_day_is_valid():
    dataset = clean_lab()
    dataset.records.append(rec("PG-1/3", "PG-1", date(2025, 1, 20), ["WS-1"]))
    assert TraceabilityGraph(dataset).verify("PG-1/3").ok


def test_standard_used_on_its_due_date_is_valid():
    dataset = clean_lab()
    dataset.records.remove(by_id(dataset, "WS-1/2"))
    dataset.records.remove(by_id(dataset, "PG-1/2"))
    dataset.records.append(rec("PG-1/2", "PG-1", date(2025, 2, 1), ["WS-1"]))  # WS-1/1 due 2025-02-01
    assert TraceabilityGraph(dataset).verify("PG-1/2").ok
    dataset.records.append(rec("PG-1/3", "PG-1", date(2025, 2, 2), ["WS-1"]))
    assert not TraceabilityGraph(dataset).verify("PG-1/3").ok


# -- forward: missing links ------------------------------------------------


def test_unknown_standard_breaks_the_chain():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").reference_standard_ids = ["WS-404"]
    result = TraceabilityGraph(dataset).verify("PG-1/2")
    assert not result.ok
    assert [(i.code, i.standard_id, i.depth) for i in result.issues] == [(BROKEN_CHAIN, "WS-404", 0)]
    assert finding_set(dataset) == {(BROKEN_CHAIN, "PG-1/2")}


def test_record_without_standards_breaks_the_chain():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").reference_standard_ids = []
    assert finding_set(dataset) == {(BROKEN_CHAIN, "PG-1/2")}


def test_standard_never_calibrated_before_use_breaks_the_chain():
    dataset = clean_lab()
    dataset.records.append(rec("PG-1/0", "PG-1", date(2024, 1, 20), ["WS-1"]))  # WS-1 first calibrated 2024-02-01
    result = TraceabilityGraph(dataset).verify("PG-1/0")
    assert [i.code for i in result.issues] == [BROKEN_CHAIN]
    assert "no calibration on or before 2024-01-20" in result.issues[0].message


def test_chain_that_ends_at_an_unflagged_instrument_is_broken():
    dataset = clean_lab()
    dataset.instruments[0].is_national_reference = False
    # RS-1/1 lists no standard and RS-1 is no longer a national reference.
    assert (BROKEN_CHAIN, "RS-1/1") in finding_set(dataset)
    assert not TraceabilityGraph(dataset).verify("PG-1/2").ok


def test_one_good_and_one_missing_standard_is_still_broken():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").reference_standard_ids = ["WS-1", "WS-404"]
    result = TraceabilityGraph(dataset).verify("PG-1/2")
    assert [i.code for i in result.issues] == [BROKEN_CHAIN]
    assert result.roots == ("RS-1",)


# -- forward: expired standards ---------------------------------------------


def test_standard_expired_at_time_of_use():
    dataset = clean_lab()
    # WS-1/1 was due 2025-02-01. Pretend the recalibration never happened.
    dataset.records.remove(by_id(dataset, "WS-1/2"))
    result = TraceabilityGraph(dataset).verify("PG-1/2")  # used 2025-02-20
    assert [(i.code, i.standard_id, i.depth) for i in result.issues] == [(STANDARD_EXPIRED, "WS-1", 0)]
    assert "2025-02-01" in result.issues[0].message
    assert finding_set(dataset) == {(STANDARD_EXPIRED, "PG-1/2")}


def test_expired_standard_higher_up_is_reported_where_it_was_used():
    dataset = clean_lab()
    # The national reference is recorded with a one-year validity, so it had
    # expired when WS-1 was recalibrated on 2025-01-20.
    by_id(dataset, "RS-1/1").due_date = date(2025, 1, 10)
    assert finding_set(dataset) == {
        (STANDARD_EXPIRED, "WS-1/2"),
        (UPSTREAM_DEFECT, "PG-1/2"),
    }
    result = TraceabilityGraph(dataset).verify("PG-1/2")
    assert [(i.code, i.record_id, i.depth) for i in result.issues] == [(STANDARD_EXPIRED, "WS-1/2", 1)]
    assert result.direct_issues == ()
    assert len(result.upstream_issues) == 1


def test_standard_without_due_date_cannot_be_shown_valid():
    dataset = clean_lab()
    by_id(dataset, "WS-1/2").due_date = None
    result = TraceabilityGraph(dataset).verify("PG-1/2")
    assert [i.code for i in result.issues] == [STANDARD_EXPIRED]
    assert "no due date" in result.issues[0].message


# -- forward: cycles ---------------------------------------------------------


def test_self_reference_is_a_cycle():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").reference_standard_ids = ["PG-1"]
    result = TraceabilityGraph(dataset).verify("PG-1/2")
    assert [i.code for i in result.issues] == [CYCLE]
    assert "PG-1 <- PG-1" in result.issues[0].message
    assert finding_set(dataset) == {(CYCLE, "PG-1/2")}


def test_two_instruments_calibrated_against_each_other():
    instruments = [inst("A"), inst("B")]
    records = [
        rec("A/1", "A", date(2024, 1, 10), ["B"]),
        rec("B/1", "B", date(2024, 1, 5), ["A"]),
        rec("A/0", "A", date(2023, 6, 1), ["B"]),
        rec("B/0", "B", date(2023, 5, 1), ["A"]),
    ]
    dataset = Dataset(instruments=instruments, records=records)
    result = TraceabilityGraph(dataset).verify("A/1")
    assert CYCLE in {i.code for i in result.issues}
    assert result.roots == ()
    findings = finding_set(dataset)
    assert (CYCLE, "A/1") in findings and (CYCLE, "B/1") in findings and (CYCLE, "A/0") in findings
    # B/0 used A before A had any calibration: a broken chain, not a cycle.
    assert (BROKEN_CHAIN, "B/0") in findings


def test_three_instrument_cycle_terminates_and_is_reported():
    instruments = [inst("A"), inst("B"), inst("C")]
    records = [
        rec("C/1", "C", date(2024, 1, 1), ["A"]),
        rec("B/1", "B", date(2024, 2, 1), ["C"]),
        rec("A/1", "A", date(2024, 3, 1), ["B"]),
        rec("C/2", "C", date(2024, 4, 1), ["A"]),
    ]
    dataset = Dataset(instruments=instruments, records=records)
    result = TraceabilityGraph(dataset).verify("C/2")
    cycle = [i for i in result.issues if i.code == CYCLE]
    assert len(cycle) == 1
    assert cycle[0].message.endswith("C <- A <- B <- C")
    assert (CYCLE, "C/2") in finding_set(dataset)


def test_cycle_upstream_is_inherited_not_repeated():
    dataset = clean_lab()
    # WS-1 is recorded as calibrated against itself; PG-1 merely depends on it.
    by_id(dataset, "WS-1/2").reference_standard_ids = ["WS-1"]
    assert finding_set(dataset) == {(CYCLE, "WS-1/2"), (UPSTREAM_DEFECT, "PG-1/2")}


def test_an_instrument_that_later_calibrates_its_own_standard_is_a_cycle():
    dataset = clean_lab()
    # WS-1 recalibrated in 2025 against PG-1, which was itself calibrated with WS-1.
    by_id(dataset, "WS-1/2").reference_standard_ids = ["PG-1"]
    result = TraceabilityGraph(dataset).verify("WS-1/2")
    assert [i.code for i in result.issues] == [CYCLE]
    assert (CYCLE, "WS-1/2") in finding_set(dataset)


def test_results_do_not_depend_on_the_order_of_verification():
    def build():
        dataset = clean_lab()
        by_id(dataset, "WS-1/2").reference_standard_ids = ["PG-1"]
        return dataset

    forward = TraceabilityGraph(build())
    forward_results = [forward.verify(r.record_id) for r in forward.dataset.records]
    backward = TraceabilityGraph(build())
    backward_results = [backward.verify(r.record_id) for r in reversed(backward.dataset.records)]
    assert forward_results == list(reversed(backward_results))


def test_deep_diamond_hierarchy_is_verified_quickly():
    """Two standards per level, each calibrated with both standards below it.

    There are 2**40 distinct paths to the root; the walk must not follow each.
    """
    levels = 40
    instruments = [inst("ROOT", is_national_reference=True, interval_months=120)]
    records = [rec("ROOT/1", "ROOT", date(2020, 1, 1), [], months=120)]
    previous = ["ROOT"]
    for level in range(1, levels + 1):
        current = [f"L{level}a", f"L{level}b"]
        # Each level is calibrated one day after the level below it.
        on = date(2020, 1, 1) + timedelta(days=level)
        for name in current:
            instruments.append(inst(name, interval_months=120))
            records.append(rec(f"{name}/1", name, on, previous, months=120))
        previous = current
    dataset = Dataset(instruments=instruments, records=records)
    result = TraceabilityGraph(dataset).verify(f"L{levels}a/1")
    assert result.ok
    assert result.roots == ("ROOT",)
    assert result.depth == levels


def test_verify_rejects_unknown_and_ambiguous_ids():
    dataset = clean_lab()
    by_id(dataset, "PG-1/2").record_id = "PG-1/1"
    graph = TraceabilityGraph(dataset)
    with pytest.raises(LookupError, match="no record"):
        graph.verify("nope")
    with pytest.raises(LookupError, match="used by 2 records"):
        graph.verify("PG-1/1")
    assert graph.verify(dataset.records[2]).ok  # record objects are unambiguous


def test_instrument_status():
    dataset = clean_lab()
    dataset.instruments.append(inst("PG-2"))
    by_id(dataset, "PG-1/2").reference_standard_ids = []
    status = {s.instrument_id: s for s in TraceabilityGraph(dataset).instrument_status()}
    assert (status["RS-1"].role, status["RS-1"].status) == ("national reference", "root")
    assert (status["WS-1"].role, status["WS-1"].status) == ("reference standard", "traceable")
    assert status["WS-1"].latest_record_id == "WS-1/2"
    assert (status["PG-1"].role, status["PG-1"].status) == ("instrument", "not_traceable")
    assert "TR001" in status["PG-1"].detail
    assert status["PG-2"].status == "no_records"


# -- reverse: impact analysis ------------------------------------------------


def impact_lab() -> Dataset:
    """A four-level hierarchy with a known answer.

    ROOT <- S <- {A, D} ; A <- B ; B <- C

    S is calibrated yearly: S/1 2023 good, S/2 2024 good, S/3 2025 found out
    of tolerance and adjusted. The review window is therefore S/2 .. S/3.
    """
    instruments = [
        inst("ROOT", is_national_reference=True, interval_months=60),
        inst("S"),
        inst("A"),
        inst("B"),
        inst("C"),
        inst("D"),
    ]
    records = [
        rec("ROOT/1", "ROOT", date(2022, 12, 1), [], months=60),
        rec("S/1", "S", date(2023, 1, 1), ["ROOT"]),
        rec("S/2", "S", date(2024, 1, 1), ["ROOT"]),
        rec("S/3", "S", date(2025, 1, 1), ["ROOT"], as_found_error=0.9, as_left_error=0.05),
        # A, calibrated with S
        rec("A/1", "A", date(2023, 6, 1), ["S"]),   # before the last good calibration
        rec("A/2", "A", date(2024, 6, 1), ["S"]),   # inside the window
        rec("A/3", "A", date(2025, 3, 1), ["S"]),   # after S was adjusted
        # D, calibrated with S
        rec("D/1", "D", date(2024, 2, 1), ["S"]),   # inside the window
        rec("D/2", "D", date(2025, 2, 1), ["S"]),   # after S was adjusted
        # B, calibrated with A
        rec("B/1", "B", date(2024, 3, 1), ["A"]),   # governed by A/1: not affected
        rec("B/2", "B", date(2024, 9, 1), ["A"]),   # governed by A/2: affected
        rec("B/3", "B", date(2025, 4, 1), ["A"]),   # governed by A/3: not affected
        # C, calibrated with B
        rec("C/0", "C", date(2024, 5, 1), ["B"]),   # governed by B/1: not affected
        rec("C/1", "C", date(2024, 10, 1), ["B"]),  # governed by B/2: affected
        rec("C/2", "C", date(2025, 5, 1), ["B"]),   # governed by B/3: not affected
    ]
    return Dataset(instruments=instruments, records=records)


def test_impact_returns_exactly_the_transitive_set():
    graph = TraceabilityGraph(impact_lab())
    impact = graph.impact("S")
    assert impact.trigger_record_id == "S/3"
    assert impact.last_good_record_id == "S/2"
    assert (impact.window_start, impact.window_end) == (date(2024, 1, 1), date(2025, 1, 1))
    assert set(impact.record_ids) == {"D/1", "A/2", "B/2", "C/1"}
    assert len(impact.record_ids) == 4
    depth = {item.record_id: item.depth for item in impact.affected}
    assert depth == {"D/1": 1, "A/2": 1, "B/2": 2, "C/1": 3}
    via = {item.record_id: (item.via_standard_id, item.via_record_id) for item in impact.affected}
    assert via == {
        "D/1": ("S", "S/2"),
        "A/2": ("S", "S/2"),
        "B/2": ("A", "A/2"),
        "C/1": ("B", "B/2"),
    }
    # Ordered by level, then date.
    assert impact.record_ids == ["D/1", "A/2", "B/2", "C/1"]


def test_impact_stops_at_the_last_good_calibration():
    impact = TraceabilityGraph(impact_lab()).impact("S")
    # A/1 used S too, but before S/2 showed S to be good; B/1 and C/0 hang off A/1.
    assert not {"A/1", "B/1", "C/0"} & set(impact.record_ids)
    # Work done after the standard was adjusted is not in the set either.
    assert not {"A/3", "D/2", "B/3", "C/2"} & set(impact.record_ids)


def test_impact_goes_back_past_a_calibration_that_was_not_good():
    dataset = impact_lab()
    by_id(dataset, "S/2").as_left_error = 0.8  # S/2 left S out of tolerance
    impact = TraceabilityGraph(dataset).impact("S", "S/3")
    assert impact.last_good_record_id == "S/1"
    assert impact.window_start == date(2023, 1, 1)
    assert set(impact.record_ids) == {"A/1", "B/1", "C/0", "D/1", "A/2", "B/2", "C/1"}


def test_impact_window_is_unbounded_without_a_good_calibration():
    dataset = impact_lab()
    by_id(dataset, "S/1").as_left_error = None
    by_id(dataset, "S/2").as_left_error = None
    impact = TraceabilityGraph(dataset).impact("S")
    assert impact.last_good_record_id is None and impact.window_start is None
    assert set(impact.record_ids) == {"A/1", "B/1", "C/0", "D/1", "A/2", "B/2", "C/1"}


def test_impact_stays_open_when_the_standard_was_left_out_of_tolerance():
    dataset = impact_lab()
    by_id(dataset, "S/3").as_left_error = 0.9  # found bad and not corrected
    impact = TraceabilityGraph(dataset).impact("S")
    assert impact.window_end is None
    assert set(impact.record_ids) == {
        "D/1", "A/2", "B/2", "C/1",          # inside S/2 .. S/3
        "A/3", "D/2", "B/3", "C/2",          # after S/3, still using the bad standard
    }


def test_impact_window_boundaries_are_inclusive():
    dataset = impact_lab()
    dataset.records.append(rec("D/a", "D", date(2024, 1, 1), ["S"]))    # day of last good calibration
    dataset.records.append(rec("D/b", "D", date(2025, 1, 1), ["S"]))    # day of the finding
    dataset.records.append(rec("D/c", "D", date(2023, 12, 31), ["S"]))  # one day before the window
    dataset.records.append(rec("D/d", "D", date(2025, 1, 2), ["S"]))    # one day after the window
    ids = set(TraceabilityGraph(dataset).impact("S").record_ids)
    assert {"D/a", "D/b"} <= ids
    assert not {"D/c", "D/d"} & ids


def test_impact_of_an_instrument_nobody_uses_is_empty():
    dataset = impact_lab()
    by_id(dataset, "C/2").as_found_error = 0.9
    impact = TraceabilityGraph(dataset).impact("C")
    assert impact.trigger_record_id == "C/2"
    assert impact.affected == ()


def test_impact_all_lists_every_out_of_tolerance_event():
    dataset = impact_lab()
    by_id(dataset, "C/2").as_found_error = 0.9
    impacts = TraceabilityGraph(dataset).impact_all()
    assert [(i.standard_id, i.trigger_record_id) for i in impacts] == [("S", "S/3"), ("C", "C/2")]


def test_impact_argument_errors():
    graph = TraceabilityGraph(impact_lab())
    with pytest.raises(LookupError, match="no dated calibration record"):
        graph.impact("A")  # A was never found out of tolerance
    with pytest.raises(ValueError, match="belongs to instrument"):
        graph.impact("A", "S/3")
    # An explicit trigger allows a what-if analysis: had A been found out of
    # tolerance at A/2, the work done with it since A/1 would be suspect.
    assert graph.impact("A", "A/2").record_ids == ["B/1", "C/0"]
