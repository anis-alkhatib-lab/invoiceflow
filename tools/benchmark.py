"""Run an independent fixture benchmark against a fresh InvoiceFlow API."""
import argparse
import csv
import io
import json
import platform
import random
import subprocess
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import httpx
from openpyxl import load_workbook

FIELDS = ("supplier", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total")
AMOUNTS = ("subtotal", "tax", "total")


def checked(response):
    response.raise_for_status()
    return response.json()


def run(api, fixtures, output, shuffled):
    answers = json.loads((fixtures / "answer-key.json").read_text(encoding="utf-8"))
    counts = Counter(answer["initial_status"] for answer in answers.values())
    output.mkdir(parents=True, exist_ok=True)
    with ZipFile(fixtures / "demo.zip") as archive, httpx.Client(base_url=api, timeout=60) as client:
        names = archive.namelist()
        renamed = dict.fromkeys(names)
        for name in names:
            renamed[name] = name
        if shuffled:
            random.Random(72).shuffle(names)
            renamed = {name: f"document-{index:02}{Path(name).suffix}" for index, name in enumerate(names, 1)}
        expected_by_name = {renamed[name]: answer for name, answer in answers.items()}
        started = time.monotonic()
        if shuffled:
            response = client.post("/api/batches", data={
                "name": "Renamed layout benchmark", "request_key": uuid4().hex,
            }, files=[("files", (renamed[name], archive.read(name))) for name in names])
        else:
            assert not checked(client.get("/api/batches")), "Use a fresh API or reset the demo"
            response = client.post("/api/demo")
        batch_id = checked(response)["id"]
        batch_url = f"/api/batches/{batch_id}"
        while True:
            batch = checked(client.get(batch_url))
            if batch["counts"]["Pending"] == 0:
                break
            if time.monotonic() - started > 120:
                raise TimeoutError("Batch did not finish")
            time.sleep(0.1)
        elapsed = round(time.monotonic() - started, 3)
        rows = [checked(client.get(f"/api/documents/{row['id']}")) for row in batch["documents"]]
        (output / "before.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        assert {k: v for k, v in batch["counts"].items() if v} == counts, batch["counts"]

        # In a shuffled run either byte-for-byte copy can claim the source record.
        by_digest = {}
        for name in names:
            if "fields" in answers[name]:
                by_digest[archive.read(name)] = answers[name]
        grouped = {kind: {"documents": 0, "matches_by_field": dict.fromkeys(FIELDS, 0), "exact_documents": 0}
                   for kind in ("text", "ocr")}
        mismatches = []
        corrections = []
        for row in rows:
            expected = expected_by_name[row["name"]]
            if shuffled:
                original = next(name for name, target in renamed.items() if target == row["name"])
                expected = by_digest.get(archive.read(original), expected)
            if not shuffled or row["status"] != "Duplicate":
                assert row["status"] == expected["initial_status"], (row["name"], row["status"], expected)
            if row["status"] in {"Duplicate", "Failed"}:
                continue
            assert row["method"] == expected["method"]
            expected_fields = expected["fields"]
            group = grouped[row["method"]]
            group["documents"] += 1
            misses = {}
            for field in FIELDS:
                if row["fields"][field] == expected_fields[field]:
                    group["matches_by_field"][field] += 1
                else:
                    misses[field] = {
                        "expected": expected_fields[field], "observed": row["fields"][field],
                        "raw": row["raw_values"].get(field),
                    }
            if not misses:
                group["exact_documents"] += 1
            else:
                mismatches.append({"name": row["name"], "fields": misses})
            if row["method"] == "ocr":
                row_path = f"/api/documents/{row['id']}"
                if misses:
                    revision = checked(client.patch(row_path, json={
                        "version": row["version"], "fields": expected_fields,
                    }))
                    assert revision["original"] == row["original"]
                    assert revision["raw_values"] == row["raw_values"] and revision["history"]
                    row = revision
                    corrections.append(row["name"])
                approved = checked(client.patch(row_path, json={"version": row["version"], "approve": True}))
                assert approved["status"] == "Approved"
        final = checked(client.get(batch_url))
        (output / "after.json").write_text(json.dumps(final["documents"], ensure_ascii=False, indent=2), encoding="utf-8")
        subprocess.run(["python", str(Path(__file__).with_name("check_demo.py")),
                        str(output / "before.json"), str(output / "after.json")], check=True)

        approved = [row["fields"] for row in final["documents"] if row["status"] == "Approved"]
        plain = client.get(f"{batch_url}/export/csv")
        workbook = client.get(f"{batch_url}/export/xlsx")
        plain.raise_for_status()
        workbook.raise_for_status()
        csv_rows = list(csv.DictReader(io.StringIO(plain.content.decode("utf-8-sig"))))
        xlsx_rows = list(load_workbook(io.BytesIO(workbook.content)).active.rows)[1:]
        assert len(approved) == len(csv_rows) == len(xlsx_rows) == 25
        assert csv_rows == approved
        assert any(row["invoice_number"] == "0007" for row in approved)
        assert any(any("\u0600" <= char <= "\u06ff" for char in row["supplier"]) for row in approved)
        for expected, sheet in zip(approved, xlsx_rows, strict=True):
            for field, cell in zip(FIELDS, sheet, strict=True):
                if field in AMOUNTS:
                    assert cell.data_type == "n" and Decimal(str(cell.value)) == Decimal(expected[field])
                else:
                    assert cell.data_type == "s" and cell.value == expected[field]
        for currency in ("SAR", "AED"):
            amount = sum(Decimal(row["total"]) for row in approved if row["currency"] == currency)
            assert amount == Decimal(final["totals"][currency])
        (output / "approved.csv").write_bytes(plain.content)
        (output / "approved.xlsx").write_bytes(workbook.content)

    for values in grouped.values():
        values["matched_fields"] = sum(values["matches_by_field"].values())
        values["expected_fields"] = values["documents"] * len(FIELDS)
    result = {
        "elapsed_seconds": elapsed,
        "worker_seconds": sum(row["processing_ms"] or 0 for row in rows) / 1000,
        "environment": platform.platform(),
        "initial_counts": batch["counts"], "final_counts": final["counts"],
        "accuracy": grouped, "mismatches": mismatches, "corrected_scans": corrections,
        "export_totals": final["totals"],
    }
    (output / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--api", default="http://127.0.0.1:8000")
    cli.add_argument("--fixtures", type=Path, default=Path("fixtures"))
    cli.add_argument("--output", type=Path, default=Path("qa-results/benchmark"))
    cli.add_argument("--shuffled", action="store_true")
    args = cli.parse_args()
    run(args.api, args.fixtures, args.output, args.shuffled)
