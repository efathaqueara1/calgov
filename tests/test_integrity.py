import copy

import pytest

from calgov.integrity import (
    GENESIS_HASH,
    IntegrityError,
    canonical_json,
    compare_to_dataset,
    entry_hash,
    load_log,
    save_log,
    seal,
    verify,
)
from calgov.sample import make_sample
from factories import by_id, clean_lab


@pytest.fixture()
def log():
    return seal(clean_lab())


def test_canonical_json_is_independent_of_key_order():
    assert canonical_json({"b": 1, "a": [1.5, None, "x"]}) == '{"a":[1.5,null,"x"],"b":1}'
    assert canonical_json({"a": 1, "b": 2}) == canonical_json({"b": 2, "a": 1})


def test_canonical_json_rejects_nan():
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_seal_structure(log):
    dataset = clean_lab()
    assert log["count"] == len(dataset.instruments) + len(dataset.records) == 8
    assert [e["kind"] for e in log["entries"]] == ["instrument"] * 3 + ["record"] * 5
    assert log["entries"][0]["prev_hash"] == GENESIS_HASH
    for previous, entry in zip(log["entries"], log["entries"][1:]):
        assert entry["prev_hash"] == previous["hash"]
    assert log["head"] == log["entries"][-1]["hash"]
    first = log["entries"][0]
    assert first["hash"] == entry_hash(0, first["kind"], first["id"], first["payload"], GENESIS_HASH)


def test_sealing_is_deterministic():
    assert seal(clean_lab()) == seal(clean_lab())
    assert seal(make_sample())["head"] == seal(make_sample())["head"]


def test_untouched_log_verifies(log):
    result = verify(log)
    assert result.ok
    assert result.first_bad_index is None
    assert result.entries == 8
    assert result.head == log["head"]


def test_empty_dataset_seals_and_verifies():
    from calgov.records import Dataset

    empty = seal(Dataset())
    assert empty["count"] == 0 and empty["head"] == GENESIS_HASH
    assert verify(empty).ok


@pytest.mark.parametrize("index", [0, 3, 7])
def test_modified_entry_is_pinpointed(log, index):
    log["entries"][index]["payload"]["tolerance"] = 99.0
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == index
    assert "modified" in result.reason


def test_modified_entry_with_recomputed_hash_breaks_the_next_link(log):
    entry = log["entries"][4]
    entry["payload"]["as_left_error"] = 0.0
    entry["hash"] = entry_hash(4, entry["kind"], entry["id"], entry["payload"], entry["prev_hash"])
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == 5
    assert "does not link" in result.reason


@pytest.mark.parametrize("index", [0, 4, 6])
def test_deleted_entry_is_pinpointed(log, index):
    del log["entries"][index]
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == index
    assert f"carries index {index + 1}" in result.reason


def test_deleted_last_entry_is_detected(log):
    del log["entries"][-1]
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == 7
    assert "removed from or added to the end" in result.reason


def test_truncation_with_rewritten_header_needs_the_external_head(log):
    original_head = log["head"]
    del log["entries"][-1]
    log["count"] = 7
    log["head"] = log["entries"][-1]["hash"]
    assert verify(log).ok  # self-consistent: the limit of an unanchored chain
    result = verify(log, expect_head=original_head)
    assert not result.ok
    assert "expected head" in result.reason


def test_expected_head_accepts_the_right_hash(log):
    assert verify(log, expect_head=log["head"].upper() + "  ").ok


@pytest.mark.parametrize("first, second", [(1, 2), (3, 6), (0, 7)])
def test_reordered_entries_are_pinpointed(log, first, second):
    entries = log["entries"]
    entries[first], entries[second] = entries[second], entries[first]
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == first
    assert "reordered" in result.reason


def test_inserted_entry_is_detected(log):
    forged = copy.deepcopy(log["entries"][3])
    log["entries"].insert(3, forged)
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == 4


def test_renumbered_reordering_is_still_detected(log):
    entries = log["entries"]
    entries[3], entries[4] = entries[4], entries[3]
    entries[3]["index"], entries[4]["index"] = 3, 4
    result = verify(log)
    assert not result.ok
    assert result.first_bad_index == 3


def test_garbage_is_not_a_log():
    assert not verify([]).ok
    assert not verify({"entries": "x"}).ok
    assert not verify({"format": "other", "entries": []}).ok
    result = verify({"format": "calgov-audit-log", "entries": [{"index": 0}]})
    assert not result.ok and result.first_bad_index == 0


def test_log_file_round_trip(tmp_path, log):
    path = tmp_path / "log.json"
    save_log(log, path)
    loaded = load_log(path)
    assert loaded == log
    assert verify(loaded).ok
    # One entry per line keeps the file diff-friendly.
    assert len(path.read_text(encoding="utf-8").splitlines()) == 8 + 9


def test_load_log_rejects_non_logs(tmp_path):
    path = tmp_path / "log.json"
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(IntegrityError):
        load_log(path)
    path.write_text("{oops", encoding="utf-8")
    with pytest.raises(IntegrityError, match="not valid JSON"):
        load_log(path)


def test_dataset_matches_its_own_log(log):
    result = compare_to_dataset(log, clean_lab())
    assert result.ok
    assert result.head == log["head"]


def test_changed_record_is_located_against_the_log(log):
    dataset = clean_lab()
    by_id(dataset, "WS-1/2").as_found_error = 0.049
    result = compare_to_dataset(log, dataset)
    assert not result.ok
    assert result.first_bad_index == 3 + 3  # three instruments, then the fourth record
    assert "WS-1/2" in result.reason and "as_found_error" in result.reason


def test_removed_and_added_records_are_located_against_the_log(log):
    dataset = clean_lab()
    removed = dataset.records.pop()
    result = compare_to_dataset(log, dataset)
    assert not result.ok and result.first_bad_index == 7
    assert removed.record_id in result.reason

    dataset = clean_lab()
    dataset.records.append(copy.deepcopy(dataset.records[-1]))
    result = compare_to_dataset(log, dataset)
    assert not result.ok and result.first_bad_index == 8


def test_changed_instrument_register_is_detected(log):
    dataset = clean_lab()
    dataset.instruments[2].tolerance = 5.0
    result = compare_to_dataset(log, dataset)
    assert not result.ok
    assert result.first_bad_index == 2
    assert "tolerance" in result.reason
