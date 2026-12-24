"""calgov quick start.

Run from the repository root:

    python examples/quickstart.py

The script reads the bundled synthetic dataset (examples/sample_lab.json),
runs the audit, follows one traceability chain, performs an impact analysis
and demonstrates the tamper-evident log. It writes nothing to disk.
"""

from __future__ import annotations

import copy
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent

try:
    import calgov
except ImportError:  # running from a checkout without installing the package
    sys.path.insert(0, str(HERE.parent / "src"))
    import calgov

from calgov import TraceabilityGraph, load_json, run_audit, seal, verify


def main() -> None:
    dataset = load_json(HERE / "sample_lab.json")
    as_of = date.fromisoformat(dataset.metadata["as_of"])
    print(f"calgov {calgov.__version__}")
    print(
        f"Loaded {len(dataset.instruments)} instruments and "
        f"{len(dataset.records)} records (synthetic data)."
    )

    # 1. Run every check.
    result = run_audit(dataset, as_of)
    print(f"\nAudit as of {as_of}: {result.counts}")
    for finding in result.findings[:5]:
        print(f"  [{finding.severity}] {finding.code} {finding.record_id}: {finding.message}")
    print(f"  ... {len(result.findings)} findings in total")

    # 2. Follow one calibration up to the national reference.
    graph = TraceabilityGraph(dataset)
    latest = dataset.records_for("PG-001")[-1]
    chain = graph.verify(latest)
    print(
        f"\nRecord {latest.record_id} of PG-001: chain ok = {chain.ok}, "
        f"{chain.depth} level(s) to {', '.join(chain.roots)}"
    )

    # 3. A working standard was found out of tolerance: what must be reviewed?
    impact = graph.impact("WS-P-01")
    print(
        f"\nWS-P-01 was found out of tolerance at {impact.trigger_record_id} "
        f"({impact.trigger_date}). Calibrations performed with it since "
        f"{impact.window_start}:"
    )
    for item in impact.affected:
        print(f"  level {item.depth}: {item.record_id} {item.instrument_id} {item.date}")

    # 4. Seal the records, then show that a silent edit is detected.
    log = seal(dataset)
    print(f"\nSealed {log['count']} entries, head hash {log['head'][:16]}...")
    print(f"Untouched log verifies: {verify(log).ok}")
    tampered = copy.deepcopy(log)
    tampered["entries"][50]["payload"]["as_found_error"] = 0.0
    check = verify(tampered)
    print(f"Edited log verifies: {check.ok} (first failing entry: {check.first_bad_index})")


if __name__ == "__main__":
    main()
