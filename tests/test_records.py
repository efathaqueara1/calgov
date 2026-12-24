import json
from datetime import date

import pytest

from calgov.records import (
    CalibrationRecord,
    Dataset,
    Instrument,
    RecordValidationError,
    add_months,
    load_csv,
    load_json,
    load_records_csv,
    save_csv,
    save_json,
)
from calgov.sample import make_sample
from factories import clean_lab


def test_add_months_keeps_day_and_clamps_month_end():
    assert add_months(date(2024, 1, 15), 12) == date(2025, 1, 15)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2024, 11, 30), 3) == date(2025, 2, 28)
    assert add_months(date(2024, 3, 10), -3) == date(2023, 12, 10)


def test_json_round_trip(tmp_path):
    dataset = make_sample()
    path = tmp_path / "lab.json"
    save_json(dataset, path)
    loaded = load_json(path)
    assert loaded.instruments == dataset.instruments
    assert loaded.records == dataset.records
    assert loaded.metadata == dataset.metadata


def test_json_round_trip_keeps_missing_values(tmp_path):
    dataset = clean_lab()
    record = dataset.records[2]
    record.technician = None
    record.expanded_uncertainty = None
    record.due_date = None
    record.reference_standard_ids = []
    path = tmp_path / "lab.json"
    save_json(dataset, path)
    assert load_json(path).records == dataset.records


def test_csv_round_trip(tmp_path):
    dataset = make_sample()
    instruments_path = tmp_path / "instruments.csv"
    records_path = tmp_path / "records.csv"
    save_csv(dataset, instruments_path, records_path)
    loaded = load_csv(instruments_path, records_path)
    assert loaded.instruments == dataset.instruments
    assert loaded.records == dataset.records


def test_csv_round_trip_with_several_standards(tmp_path):
    dataset = clean_lab()
    dataset.records[2].reference_standard_ids = ["WS-1", "RS-1"]
    save_csv(dataset, tmp_path / "i.csv", tmp_path / "r.csv")
    loaded = load_csv(tmp_path / "i.csv", tmp_path / "r.csv")
    assert loaded.records[2].reference_standard_ids == ["WS-1", "RS-1"]
    assert loaded.records == dataset.records


def _write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _minimal():
    return {
        "instruments": [{"id": "PG-1", "tolerance": 0.5, "interval_months": 12}],
        "records": [{"record_id": "R1", "instrument_id": "PG-1", "date": "2025-01-10"}],
    }


def test_minimal_file_loads_with_defaults(tmp_path):
    dataset = load_json(_write(tmp_path / "m.json", _minimal()))
    assert dataset.instruments[0] == Instrument(id="PG-1", tolerance=0.5, interval_months=12)
    record = dataset.records[0]
    assert record.date == date(2025, 1, 10)
    assert record.technician is None
    assert record.reference_standard_ids == []


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda d: d["records"][0].update(date="10/01/2025"), "ISO date YYYY-MM-DD"),
        (lambda d: d["records"][0].update(date="2025-02-30"), "not a valid calendar date"),
        (lambda d: d["records"][0].update(tolerance="0.5"), "'tolerance' must be a number"),
        (lambda d: d["records"][0].update(tolerance=0), "greater than zero"),
        (lambda d: d["records"][0].update(as_found_error=True), "must be a number"),
        (lambda d: d["records"][0].update(operator="x"), "unknown field(s) 'operator'"),
        (lambda d: d["records"][0].update(decision="ok"), "'decision' must be one of"),
        (lambda d: d["records"][0].update(reference_standard_ids="WS-1"), "must be a list"),
        (lambda d: d["records"][0].update(reference_standard_ids=[1]), "non-empty strings"),
        (lambda d: d["records"][0].pop("record_id"), "'record_id' is required"),
        (lambda d: d["records"][0].update(instrument_id=""), "'instrument_id' is required"),
        (lambda d: d["instruments"][0].pop("tolerance"), "'tolerance' is required"),
        (lambda d: d["instruments"][0].update(interval_months=0), "positive whole number"),
        (lambda d: d["instruments"][0].update(interval_months=6.5), "positive whole number"),
        (lambda d: d["instruments"][0].update(criticality="urgent"), "'criticality' must be one of"),
        (lambda d: d["instruments"][0].update(is_national_reference="yes"), "true or false"),
        (lambda d: d["instruments"][0].update(range_min=5, range_max=1), "greater than"),
        (lambda d: d["instruments"].append(dict(d["instruments"][0])), "more than once"),
        (lambda d: d.pop("records"), "missing required list 'records'"),
        (lambda d: d.update(schema_version=99), "unsupported schema_version"),
        (lambda d: d.update(extra=1), "unknown field(s) 'extra'"),
    ],
)
def test_invalid_json_is_rejected_with_a_clear_message(tmp_path, mutate, expected):
    payload = _minimal()
    mutate(payload)
    with pytest.raises(RecordValidationError) as error:
        load_json(_write(tmp_path / "bad.json", payload))
    assert expected in str(error.value)
    assert "bad.json" in str(error.value)


def test_error_message_names_the_record(tmp_path):
    payload = _minimal()
    payload["records"].append({"record_id": "R2", "instrument_id": "PG-1", "date": "soon"})
    with pytest.raises(RecordValidationError) as error:
        load_json(_write(tmp_path / "bad.json", payload))
    assert "records[1] (record_id='R2')" in str(error.value)


def test_malformed_json_is_reported(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(RecordValidationError, match="not valid JSON"):
        load_json(path)


def test_duplicate_record_ids_load_so_that_the_gate_can_report_them(tmp_path):
    payload = _minimal()
    payload["records"].append(dict(payload["records"][0]))
    dataset = load_json(_write(tmp_path / "dup.json", payload))
    assert [r.record_id for r in dataset.records] == ["R1", "R1"]


def test_csv_errors_name_file_line_and_column(tmp_path):
    path = tmp_path / "records.csv"
    path.write_text(
        "record_id,instrument_id,date,tolerance\nR1,PG-1,2025-01-10,abc\n",
        encoding="utf-8",
    )
    with pytest.raises(RecordValidationError) as error:
        load_records_csv(path)
    message = str(error.value)
    assert "records.csv" in message and "line 2" in message
    assert "column 'tolerance' must be a number" in message


def test_csv_rejects_unknown_and_missing_columns(tmp_path):
    path = tmp_path / "records.csv"
    path.write_text("record_id,instrument_id,operator\nR1,PG-1,x\n", encoding="utf-8")
    with pytest.raises(RecordValidationError, match="unknown column"):
        load_records_csv(path)
    path.write_text("record_id,date\nR1,2025-01-10\n", encoding="utf-8")
    with pytest.raises(RecordValidationError, match="missing required column"):
        load_records_csv(path)


def test_csv_empty_cells_become_missing_values(tmp_path):
    path = tmp_path / "records.csv"
    path.write_text(
        "record_id,instrument_id,date,technician,expanded_uncertainty,reference_standard_ids\n"
        "R1,PG-1,2025-01-10,,,WS-1; WS-2\n",
        encoding="utf-8",
    )
    record = load_records_csv(path)[0]
    assert record == CalibrationRecord(
        record_id="R1",
        instrument_id="PG-1",
        date=date(2025, 1, 10),
        reference_standard_ids=["WS-1", "WS-2"],
    )


def test_derived_values():
    record = CalibrationRecord("R1", "PG-1", as_found_error=-0.6, as_left_error=0.5, tolerance=0.5, expanded_uncertainty=0.1)
    assert record.as_found_out_of_tolerance is True
    assert record.as_left_out_of_tolerance is False
    assert record.tur == pytest.approx(5.0)
    empty = CalibrationRecord("R2", "PG-1")
    assert empty.as_found_out_of_tolerance is None
    assert empty.tur is None


def test_records_for_is_chronological():
    dataset = clean_lab()
    dataset.records.reverse()
    assert [r.record_id for r in dataset.records_for("WS-1")] == ["WS-1/1", "WS-1/2"]
    assert isinstance(dataset, Dataset)
