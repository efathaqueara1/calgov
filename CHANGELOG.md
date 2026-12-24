# Changelog

All notable changes to this project are recorded in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-23

First release.

### Added

- `calgov.records`: `Instrument`, `CalibrationRecord` and `Dataset` data
  classes; JSON and CSV loading and saving with strict structural validation.
- `calgov.gates`: data-quality gates CG001 to CG012 (completeness, date order,
  approved interval, duplicate record ids and certificate numbers,
  uncertainty, as-found and as-left tolerance, test uncertainty ratio,
  overdue instruments, unknown ids), with configurable thresholds and
  severities.
- `calgov.traceability`: chain validation to a national reference (TR001
  broken chain, TR002 standard expired at time of use, TR003 cycle, TR004
  upstream defect) and reverse impact analysis.
- `calgov.integrity`: SHA-256 hash-chained audit log with verification that
  locates the first modified, removed, inserted or reordered entry.
- `calgov.audit` and `calgov.report`: one-call audit and Markdown
  audit-readiness report.
- `calgov.sample`: seeded generator of a synthetic laboratory dataset, clean
  or with planted defects.
- Command line: `make-sample`, `audit`, `impact`, `seal`, `verify`.
- Example dataset, sealed log, report and quick-start script under
  `examples/`.
