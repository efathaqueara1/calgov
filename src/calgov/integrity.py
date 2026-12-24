"""Tamper-evident audit log built on a SHA-256 hash chain.

Sealing a dataset produces one log entry per instrument and per calibration
record, in dataset order. Each entry stores the item's canonical JSON form
and a hash computed over that form together with the hash of the previous
entry. Changing, removing, inserting or reordering an entry breaks the chain
at a position that :func:`verify` reports.

Limits of the scheme
    A hash chain makes changes *evident*; it does not prevent them. Someone
    who can rewrite the whole log can also recompute every hash. Detection of
    such a rewrite, or of a log cut short at the end with its header adjusted,
    needs the head hash to be kept somewhere the log's editor cannot reach and
    supplied to :func:`verify` as ``expect_head``.

Canonical form
    ``json.dumps`` with sorted keys, compact separators, ASCII output and no
    NaN/Infinity. This is stable across runs and platforms for the Python
    versions this package supports. It is not RFC 8785 (JCS).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .records import Dataset

__all__ = [
    "GENESIS_HASH",
    "LOG_FORMAT",
    "IntegrityError",
    "VerificationResult",
    "canonical_json",
    "entry_hash",
    "seal",
    "verify",
    "compare_to_dataset",
    "save_log",
    "load_log",
]

GENESIS_HASH = "0" * 64
LOG_FORMAT = "calgov-audit-log"
LOG_VERSION = 1
_ENTRY_KEYS = ("index", "kind", "id", "payload", "prev_hash", "hash")


class IntegrityError(ValueError):
    """Raised when a log file cannot be read as a calgov audit log."""


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of a verification.

    ``first_bad_index`` is the zero-based position of the first entry that
    fails, or ``None`` when everything verifies.
    """

    ok: bool
    entries: int
    head: str | None
    first_bad_index: int | None
    reason: str


def canonical_json(value: Any) -> str:
    """Deterministic JSON text for hashing."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def entry_hash(index: int, kind: str, item_id: str, payload: Any, prev_hash: str) -> str:
    """SHA-256 over the entry content and the previous entry's hash."""
    material = canonical_json(
        {
            "index": index,
            "kind": kind,
            "id": item_id,
            "payload": payload,
            "prev_hash": prev_hash,
        }
    )
    return hashlib.sha256(material.encode("ascii")).hexdigest()


def _items(dataset: Dataset) -> list[tuple[str, str, dict]]:
    items = [("instrument", i.id, i.to_dict()) for i in dataset.instruments]
    items += [("record", r.record_id, r.to_dict()) for r in dataset.records]
    return items


def seal(dataset: Dataset) -> dict[str, Any]:
    """Build the hash-chained audit log of a dataset."""
    entries = []
    prev = GENESIS_HASH
    for index, (kind, item_id, payload) in enumerate(_items(dataset)):
        digest = entry_hash(index, kind, item_id, payload, prev)
        entries.append(
            {
                "index": index,
                "kind": kind,
                "id": item_id,
                "payload": payload,
                "prev_hash": prev,
                "hash": digest,
            }
        )
        prev = digest
    return {
        "format": LOG_FORMAT,
        "version": LOG_VERSION,
        "algorithm": "sha256",
        "count": len(entries),
        "head": prev,
        "entries": entries,
    }


def _fail(entries: int, index: int | None, reason: str) -> VerificationResult:
    return VerificationResult(False, entries, None, index, reason)


def verify(log: Any, expect_head: str | None = None) -> VerificationResult:
    """Verify a log and report the first altered, removed or reordered entry.

    ``expect_head`` is an independently kept head hash. When given, the log
    must end on exactly that hash.
    """
    if not isinstance(log, dict) or not isinstance(log.get("entries"), list):
        return _fail(0, None, "not a calgov audit log: no 'entries' list")
    if log.get("format") != LOG_FORMAT:
        return _fail(0, None, f"not a calgov audit log: 'format' is {log.get('format')!r}")
    entries = log["entries"]
    total = len(entries)

    prev = GENESIS_HASH
    for position, entry in enumerate(entries):
        if not isinstance(entry, dict) or any(key not in entry for key in _ENTRY_KEYS):
            return _fail(total, position, f"entry {position} is malformed")
        if entry["index"] != position:
            return _fail(
                total,
                position,
                f"entry at position {position} carries index {entry['index']!r}: "
                f"an entry was removed, inserted or reordered here",
            )
        if entry["prev_hash"] != prev:
            return _fail(
                total,
                position,
                f"entry {position} ({entry['kind']} {entry['id']}) does not link "
                f"to the hash of the entry before it: the preceding entry was "
                f"replaced, removed or reordered",
            )
        try:
            digest = entry_hash(
                position, entry["kind"], entry["id"], entry["payload"], prev
            )
        except (TypeError, ValueError):
            return _fail(total, position, f"entry {position} cannot be serialised")
        if digest != entry["hash"]:
            return _fail(
                total,
                position,
                f"entry {position} ({entry['kind']} {entry['id']}) does not match "
                f"its hash: its content was modified",
            )
        prev = digest

    if "count" in log and log["count"] != total:
        return _fail(
            total,
            min(total, log["count"]) if isinstance(log["count"], int) else total,
            f"log header declares {log['count']!r} entries but {total} are "
            f"present: entries were removed from or added to the end",
        )
    if "head" in log and log["head"] != prev:
        return _fail(
            total,
            total,
            "log header 'head' does not equal the hash of the last entry: "
            "the end of the log was altered",
        )
    if expect_head is not None and expect_head.strip().lower() != prev:
        return _fail(
            total,
            None,
            "the chain is internally consistent but its head hash differs from "
            "the expected head: the log was truncated, extended or rewritten",
        )
    return VerificationResult(True, total, prev, None, f"all {total} entries verify")


def compare_to_dataset(log: Any, dataset: Dataset) -> VerificationResult:
    """Check that ``dataset`` is exactly what was sealed in ``log``.

    This compares content only; run :func:`verify` to check the chain itself.
    """
    if not isinstance(log, dict) or not isinstance(log.get("entries"), list):
        return _fail(0, None, "not a calgov audit log: no 'entries' list")
    entries = log["entries"]
    current = _items(dataset)
    for position, (kind, item_id, payload) in enumerate(current):
        if position >= len(entries):
            return _fail(
                len(entries),
                position,
                f"dataset has {len(current)} items but the log seals only "
                f"{len(entries)}; first item not in the log: {kind} {item_id}",
            )
        entry = entries[position]
        if not isinstance(entry, dict):
            return _fail(len(entries), position, f"entry {position} is malformed")
        sealed = (entry.get("kind"), entry.get("id"), entry.get("payload"))
        if sealed[:2] != (kind, item_id):
            return _fail(
                len(entries),
                position,
                f"position {position}: dataset has {kind} {item_id} where the "
                f"log sealed {sealed[0]} {sealed[1]}",
            )
        if canonical_json(sealed[2]) != canonical_json(payload):
            sealed_payload = sealed[2] if isinstance(sealed[2], dict) else {}
            missing = object()
            changed = sorted(
                key
                for key in set(payload) | set(sealed_payload)
                if sealed_payload.get(key, missing) != payload.get(key, missing)
            )
            return _fail(
                len(entries),
                position,
                f"position {position}: {kind} {item_id} differs from the sealed "
                f"version in field(s): {', '.join(changed)}",
            )
    if len(entries) > len(current):
        extra = entries[len(current)]
        label = (
            f"{extra.get('kind')} {extra.get('id')}" if isinstance(extra, dict) else "?"
        )
        return _fail(
            len(entries),
            len(current),
            f"the log seals {len(entries)} items but the dataset has only "
            f"{len(current)}; first sealed item missing from the dataset: {label}",
        )
    return VerificationResult(
        True,
        len(entries),
        entries[-1].get("hash") if entries else GENESIS_HASH,
        None,
        f"dataset matches all {len(entries)} sealed entries",
    )


def save_log(log: dict[str, Any], path: str | Path) -> None:
    """Write a log as JSON, one entry per line so that diffs stay readable."""
    lines = ["{"]
    for key, value in log.items():
        if key != "entries":
            lines.append(f"  {json.dumps(key)}: {json.dumps(value)},")
    lines.append('  "entries": [')
    entries = log["entries"]
    for position, entry in enumerate(entries):
        comma = "," if position < len(entries) - 1 else ""
        lines.append("    " + canonical_json(entry) + comma)
    lines.append("  ]")
    lines.append("}")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def load_log(path: str | Path) -> dict[str, Any]:
    """Read a log file. Raises :class:`IntegrityError` if it is not JSON object."""
    path = Path(path)
    try:
        log = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise IntegrityError(f"{path}: not valid JSON ({exc})") from None
    if not isinstance(log, dict):
        raise IntegrityError(f"{path}: not a calgov audit log")
    return log
