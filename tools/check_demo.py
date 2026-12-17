"""Check the InvoiceFlow acceptance batch before and after confirming five scans.

Run python tools/check_demo.py before.json after.json
Each file must be a JSON array of 30 real API rows for one batch, one per file.
Each row must have a stable unique id and a status, e.g.
[{"id":"doc-1","status":"Approved"}, ...]. Extra fields are ignored.
Use uploaded document IDs, never invoice numbers. This checks status transitions
only. Review values, extraction accuracy and exported files separately.
"""
import argparse
import json
from collections import Counter
from pathlib import Path


def snapshot(path):
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or len(rows) != 30:
        raise ValueError(f"{path} must contain exactly 30 records")
    states = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"{path} row {i} must be an object")
        key, status = row.get("id"), row.get("status")
        if type(key) not in (int, str) or not str(key).strip() or not isinstance(status, str):
            raise ValueError(f"{path} row {i} needs a nonempty id and status string")
        key = str(key).strip()
        if key in states:
            raise ValueError(f"{path} row {i} repeats a document id")
        states[key] = status.strip().lower()
    return states


def verify(before, after):
    for path, target in [(before, 20), (after, 25)]:
        counts = Counter(path.values())
        expected = Counter(approved=target, review=27-target, duplicate=2, failed=1)
        if counts != expected:
            raise ValueError(f"Expected {dict(expected)}, got {dict(counts)}")
    if before.keys() != after.keys():
        raise ValueError("Document IDs changed between snapshots")
    changes = [(old, after[key]) for key, old in before.items() if old != after[key]]
    if changes != [("review", "approved")] * 5:
        raise ValueError("Expected only five changes from Review to Approved")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    args = cli.parse_args()
    try:
        verify(snapshot(args.before), snapshot(args.after))
    except (OSError, ValueError) as error:
        cli.error(str(error))
    print("PASS. Same 30 documents, expected counts and five Review to Approved transitions.")
