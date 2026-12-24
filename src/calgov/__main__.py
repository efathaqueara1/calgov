"""Command-line interface: ``python -m calgov <command>``.

Exit codes
    0  success (for ``audit``: no critical findings; for ``verify``: log verifies)
    1  ``audit`` found critical findings, or ``verify`` failed
    2  the command could not run (unreadable or invalid input, bad arguments)
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from . import __version__
from .audit import run_audit
from .gates import SEVERITIES, GateConfig
from .integrity import IntegrityError, compare_to_dataset, load_log, save_log, seal, verify
from .records import RecordValidationError, load_json, save_json
from .report import render_report
from .sample import DEFAULT_SEED, make_sample
from .traceability import ImpactResult, TraceabilityGraph


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected a date in the form YYYY-MM-DD, got {text!r}"
        ) from None


def _emit(text: str = "") -> None:
    """Print, replacing characters the console encoding cannot show."""
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = sys.stdout.encoding or "ascii"
        print(text.encode(encoding, "replace").decode(encoding))


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


def _cmd_make_sample(args: argparse.Namespace) -> int:
    dataset = make_sample(seed=args.seed, with_defects=not args.clean)
    save_json(dataset, args.out)
    planted = len(dataset.metadata["planted_defects"])
    _emit(
        f"Wrote synthetic dataset to {args.out}: {len(dataset.instruments)} "
        f"instruments, {len(dataset.records)} records, {planted} planted "
        f"finding(s), seed {args.seed}."
    )
    _emit(f"Audit it with: python -m calgov audit {args.out} --as-of {dataset.metadata['as_of']}")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    dataset = load_json(args.file)
    log = load_log(args.log) if args.log else None
    config = GateConfig(min_tur=args.min_tur)
    result = run_audit(dataset, args.as_of, config, log)
    report = render_report(result)
    if args.output:
        _write_text(args.output, report)
        counts = result.counts
        _emit(f"Report written to {args.output}")
        _emit(
            "Findings: "
            + ", ".join(f"{counts[severity]} {severity}" for severity in SEVERITIES)
        )
    else:
        _emit(report)
    return 1 if result.has_critical else 0


def _format_impact(impact: ImpactResult) -> list[str]:
    lines = [
        f"Standard {impact.standard_id}, found out of tolerance at record "
        f"{impact.trigger_record_id} on {impact.trigger_date}"
    ]
    if impact.last_good_record_id:
        lines.append(
            f"  Last good calibration: {impact.last_good_record_id} on {impact.window_start}"
        )
    else:
        lines.append("  Last good calibration: none on record")
    start = str(impact.window_start) if impact.window_start else "earliest record"
    end = str(impact.window_end) if impact.window_end else "open (no later calibration)"
    lines.append(f"  Review window: {start} to {end}, boundary dates included")
    if impact.window_end != impact.trigger_date:
        lines.append(
            "  The window runs past the date of the finding because the instrument "
            "was not left within tolerance at that calibration"
        )
    lines.append(f"  Calibrations to review: {len(impact.affected)}")
    if impact.affected:
        rows = [("level", "record", "instrument", "date", "standard (its calibration in force)")]
        rows += [
            (
                str(item.depth),
                item.record_id,
                item.instrument_id,
                str(item.date),
                f"{item.via_standard_id} ({item.via_record_id or 'no calibration on record'})",
            )
            for item in impact.affected
        ]
        widths = [max(len(row[column]) for row in rows) for column in range(5)]
        for row in rows:
            lines.append(
                "    " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()
            )
    return lines


def _cmd_impact(args: argparse.Namespace) -> int:
    dataset = load_json(args.file)
    graph = TraceabilityGraph(dataset)
    known = {i.id for i in dataset.instruments} | {r.instrument_id for r in dataset.records}
    if args.standard not in known:
        raise LookupError(f"no instrument with id {args.standard!r} in {args.file}")

    if args.record:
        impacts = [graph.impact(args.standard, args.record)]
    else:
        impacts = [
            graph.impact(args.standard, record)
            for record in graph.out_of_tolerance_events()
            if record.instrument_id == args.standard
        ]
    if not impacts:
        _emit(
            f"{args.standard} has no calibration with an as-found out-of-tolerance "
            f"result; nothing to review. Use --record to analyse a specific "
            f"calibration anyway."
        )
        return 0
    for position, impact in enumerate(impacts):
        if position:
            _emit()
        for line in _format_impact(impact):
            _emit(line)
    return 0


def _cmd_seal(args: argparse.Namespace) -> int:
    dataset = load_json(args.file)
    log = seal(dataset)
    save_log(log, args.output)
    _emit(f"Sealed {log['count']} entries to {args.output}")
    _emit(f"Head hash: {log['head']}")
    _emit("Keep the head hash separately from the log; verify with --expect-head.")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    log = load_log(args.log)
    result = verify(log, expect_head=args.expect_head)
    if not result.ok:
        _emit(f"FAIL: {result.reason}")
        if result.first_bad_index is not None:
            _emit(f"First failing entry: {result.first_bad_index}")
        return 1
    _emit(f"OK: {result.reason}")
    _emit(f"Head hash: {result.head}")
    if args.data:
        match = compare_to_dataset(log, load_json(args.data))
        if not match.ok:
            _emit(f"FAIL: {match.reason}")
            return 1
        _emit(f"OK: {match.reason}")
    return 0


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calgov",
        description=(
            "Measurement-governance checks for calibration records. The checks "
            "are engineering checks; they do not certify conformity with any standard."
        ),
    )
    parser.add_argument("--version", action="version", version=f"calgov {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = commands.add_parser("make-sample", help="write a synthetic laboratory dataset")
    p.add_argument("out", metavar="OUT.json")
    p.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"random seed (default {DEFAULT_SEED})")
    p.add_argument("--clean", action="store_true", help="do not plant defects")
    p.set_defaults(func=_cmd_make_sample)

    p = commands.add_parser("audit", help="run all checks and produce a Markdown report")
    p.add_argument("file", metavar="FILE.json")
    p.add_argument("--as-of", type=_iso_date, required=True, metavar="YYYY-MM-DD", help="date on which calibration status is judged")
    p.add_argument("-o", "--output", metavar="REPORT.md", help="write the report here instead of printing it")
    p.add_argument("--log", metavar="LOG.json", help="sealed audit log to verify the dataset against")
    p.add_argument("--min-tur", type=float, default=4.0, metavar="RATIO", help="minimum test uncertainty ratio (default 4, a common rule of thumb)")
    p.set_defaults(func=_cmd_audit)

    p = commands.add_parser("impact", help="list calibrations to review after a standard was found out of tolerance")
    p.add_argument("file", metavar="FILE.json")
    p.add_argument("--standard", required=True, metavar="ID", help="instrument id of the standard")
    p.add_argument("--record", metavar="RECORD_ID", help="calibration of the standard to analyse (default: every as-found out-of-tolerance one)")
    p.set_defaults(func=_cmd_impact)

    p = commands.add_parser("seal", help="write a hash-chained audit log of a dataset")
    p.add_argument("file", metavar="FILE.json")
    p.add_argument("-o", "--output", required=True, metavar="LOG.json")
    p.set_defaults(func=_cmd_seal)

    p = commands.add_parser("verify", help="verify a hash-chained audit log")
    p.add_argument("log", metavar="LOG.json")
    p.add_argument("--data", metavar="FILE.json", help="also check that this dataset matches the log")
    p.add_argument("--expect-head", metavar="HASH", help="head hash kept separately from the log")
    p.set_defaults(func=_cmd_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (RecordValidationError, IntegrityError, LookupError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
