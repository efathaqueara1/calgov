import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from calgov.__main__ import main
from calgov.records import load_json
from calgov.sample import make_sample

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def sample(tmp_path):
    path = tmp_path / "lab.json"
    assert main(["make-sample", str(path)]) == 0
    return path


@pytest.fixture()
def clean(tmp_path):
    path = tmp_path / "clean.json"
    assert main(["make-sample", str(path), "--clean"]) == 0
    return path


def test_make_sample_writes_the_default_dataset(tmp_path, capsys):
    path = tmp_path / "lab.json"
    assert main(["make-sample", str(path)]) == 0
    assert load_json(path).to_dict() == make_sample().to_dict()
    assert "synthetic" in capsys.readouterr().out


def test_make_sample_seed_and_clean(tmp_path):
    path = tmp_path / "seeded.json"
    assert main(["make-sample", str(path), "--seed", "7", "--clean"]) == 0
    assert load_json(path).to_dict() == make_sample(seed=7, with_defects=False).to_dict()


def test_audit_exits_one_on_critical_findings_and_writes_the_report(sample, tmp_path, capsys):
    report = tmp_path / "report.md"
    assert main(["audit", str(sample), "--as-of", "2026-06-30", "-o", str(report)]) == 1
    text = report.read_text(encoding="utf-8")
    assert text.startswith("# Calibration audit-readiness report")
    assert "**As-of date:** 2026-06-30" in text
    out = capsys.readouterr().out
    assert "Report written to" in out and "critical" in out


def test_audit_exits_zero_on_a_clean_dataset_and_prints_the_report(clean, capsys):
    assert main(["audit", str(clean), "--as-of", "2026-06-30"]) == 0
    out = capsys.readouterr().out
    assert "# Calibration audit-readiness report" in out
    assert "no findings" in out


def test_audit_as_of_changes_the_overdue_result(clean):
    # Two years on, every instrument has fallen due; high-criticality ones are critical.
    assert main(["audit", str(clean), "--as-of", "2028-06-30"]) == 1


def test_audit_min_tur_option(clean, capsys):
    assert main(["audit", str(clean), "--as-of", "2026-06-30", "--min-tur", "10"]) == 0
    assert "| minor | 168 |" in capsys.readouterr().out


def test_audit_with_log(sample, tmp_path, capsys):
    log = tmp_path / "log.json"
    assert main(["seal", str(sample), "-o", str(log)]) == 0
    assert main(["audit", str(sample), "--as-of", "2026-06-30", "--log", str(log)]) == 1
    assert "Sealed log, hash chain: PASS" in capsys.readouterr().out


def test_audit_reports_bad_input_with_exit_code_two(tmp_path, capsys):
    missing = tmp_path / "nope.json"
    assert main(["audit", str(missing), "--as-of", "2026-06-30"]) == 2
    assert "error:" in capsys.readouterr().err

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"instruments": [], "records": [{"record_id": "R1"}]}), encoding="utf-8")
    assert main(["audit", str(bad), "--as-of", "2026-06-30"]) == 2
    assert "'instrument_id' is required" in capsys.readouterr().err


def test_audit_rejects_a_malformed_date(sample):
    with pytest.raises(SystemExit) as exit_info:
        main(["audit", str(sample), "--as-of", "30/06/2026"])
    assert exit_info.value.code == 2


def test_impact_lists_downstream_calibrations(sample, capsys):
    assert main(["impact", str(sample), "--standard", "RS-Q-01"]) == 0
    out = capsys.readouterr().out
    assert "Standard RS-Q-01, found out of tolerance at record" in out
    assert "Calibrations to review:" in out
    assert "WS-Q-01" in out and "TW-" in out


def test_impact_without_an_out_of_tolerance_event(sample, capsys):
    assert main(["impact", str(sample), "--standard", "WS-P-02"]) == 0
    assert "nothing to review" in capsys.readouterr().out


def test_impact_with_explicit_record(sample, capsys):
    dataset = load_json(sample)
    record = dataset.records_for("WS-P-02")[1]
    assert main(["impact", str(sample), "--standard", "WS-P-02", "--record", record.record_id]) == 0
    assert f"at record {record.record_id}" in capsys.readouterr().out


def test_impact_unknown_standard_is_an_error(sample, capsys):
    assert main(["impact", str(sample), "--standard", "NOPE"]) == 2
    assert "no instrument with id 'NOPE'" in capsys.readouterr().err


def test_seal_and_verify(sample, tmp_path, capsys):
    log = tmp_path / "log.json"
    assert main(["seal", str(sample), "-o", str(log)]) == 0
    out = capsys.readouterr().out
    head = [line for line in out.splitlines() if line.startswith("Head hash:")][0].split()[-1]
    assert len(head) == 64

    assert main(["verify", str(log)]) == 0
    assert "OK:" in capsys.readouterr().out
    assert main(["verify", str(log), "--data", str(sample), "--expect-head", head]) == 0
    assert main(["verify", str(log), "--expect-head", "0" * 64]) == 1


def test_verify_exits_one_on_a_tampered_log(sample, tmp_path, capsys):
    log = tmp_path / "log.json"
    assert main(["seal", str(sample), "-o", str(log)]) == 0
    data = json.loads(log.read_text(encoding="utf-8"))
    data["entries"][40]["payload"]["as_left_error"] = 0.0
    log.write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    assert main(["verify", str(log)]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out and "First failing entry: 40" in out


def test_verify_exits_one_when_the_dataset_was_changed(sample, tmp_path, capsys):
    log = tmp_path / "log.json"
    assert main(["seal", str(sample), "-o", str(log)]) == 0
    data = json.loads(sample.read_text(encoding="utf-8"))
    data["records"][10]["as_found_error"] = 0.0
    sample.write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    assert main(["verify", str(log), "--data", str(sample)]) == 1
    assert "differs from the sealed version" in capsys.readouterr().out


def test_verify_of_a_non_log_is_an_error(tmp_path, capsys):
    path = tmp_path / "x.json"
    path.write_text("[]", encoding="utf-8")
    assert main(["verify", str(path)]) == 2


def test_a_command_is_required():
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2


def run_module(*args, cwd):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "calgov", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_python_dash_m_end_to_end(tmp_path):
    """The documented command lines, run as real processes."""
    made = run_module("make-sample", "lab.json", cwd=tmp_path)
    assert made.returncode == 0, made.stderr

    audit = run_module("audit", "lab.json", "--as-of", "2026-06-30", "-o", "report.md", cwd=tmp_path)
    assert audit.returncode == 1, audit.stderr
    assert (tmp_path / "report.md").read_text(encoding="utf-8").startswith("# Calibration")

    impact = run_module("impact", "lab.json", "--standard", "WS-P-01", cwd=tmp_path)
    assert impact.returncode == 0, impact.stderr
    assert "Calibrations to review" in impact.stdout

    sealed = run_module("seal", "lab.json", "-o", "log.json", cwd=tmp_path)
    assert sealed.returncode == 0, sealed.stderr

    verified = run_module("verify", "log.json", cwd=tmp_path)
    assert verified.returncode == 0, verified.stderr
    assert verified.stdout.startswith("OK")

    clean = run_module("make-sample", "clean.json", "--clean", cwd=tmp_path)
    assert clean.returncode == 0
    clean_audit = run_module("audit", "clean.json", "--as-of", "2026-06-30", cwd=tmp_path)
    assert clean_audit.returncode == 0, clean_audit.stderr

    missing = run_module("audit", "missing.json", "--as-of", "2026-06-30", cwd=tmp_path)
    assert missing.returncode == 2
    assert "error:" in missing.stderr

    version = run_module("--version", cwd=tmp_path)
    assert version.returncode == 0 and version.stdout.strip() == "calgov 0.1.0"
