"""Extract synthetic claim records from one PDF and save reports to SQLite."""

import argparse
import json
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path
from uuid import uuid4

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .storage import ReportStore

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT_DIR = PROJECT_ROOT / "Synthetic_data"

CASE_HEADER = re.compile(
    r"^([A-Z0-9][A-Z0-9_-]*)\s*\|\s*(Clinical finding recorded|No clinical finding)$",
    re.IGNORECASE,
)
FIELD_NAMES = {
    "Claimant name": "claimant_name",
    "Age (years)": "age_years",
    "Claimant address": "claimant_address",
    "Date of accident": "date_of_accident",
    "Clinical finding": "clinical_finding",
    "Treating doctor": "treating_doctor",
    "Doctor specialty": "doctor_specialty",
    "Hospital": "hospital",
    "Claim amount": "claim_amount_inr",
    "Approved amount": "approved_amount_inr",
    "Expected outcome": "provided_expected_outcome",
    "Mock decision reason": "provided_decision_reason",
}
REQUIRED_FIELDS = tuple(FIELD_NAMES.values())


def list_pdfs(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise FileNotFoundError(f"PDF input directory does not exist: {directory}")
    files = sorted(
        (path for path in directory.iterdir() if path.is_file() and path.suffix.casefold() == ".pdf"),
        key=lambda path: path.name.casefold(),
    )
    if not files:
        raise FileNotFoundError(f"No PDF files found in: {directory}")
    return files


def select_pdf(files: list[Path], input_fn=input) -> Path | None:
    for index, path in enumerate(files, start=1):
        print(f"{index}. {path.name}")
    while True:
        selection = input_fn("Select one PDF number (or q to cancel): ").strip()
        if selection.casefold() == "q":
            return None
        try:
            index = int(selection)
        except ValueError:
            print("Enter a listed number or q.")
            continue
        if 1 <= index <= len(files):
            return files[index - 1]
        print(f"Choose a number from 1 to {len(files)}.")


def extract_pdf_text(path: Path) -> str:
    with path.open("rb") as pdf_file:
        reader = PdfReader(pdf_file)
        return "\n".join(page.extract_text() or "" for page in reader.pages)


def _amount_in_rupees(value: str, *, case_id: str, field: str) -> int:
    match = re.fullmatch(r"(?:INR|Rs\.?|₹)\s*([\d,]+)", value.strip(), re.IGNORECASE)
    if match is None:
        raise ValueError(f"{case_id}: invalid {field}: {value!r}")
    return int(match.group(1).replace(",", ""))


def parse_claim_records(text: str) -> list[dict]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    records = []
    current = None
    index = 0
    while index < len(lines):
        header = CASE_HEADER.fullmatch(lines[index])
        if header is not None:
            current = {
                "case_id": header.group(1),
                "clinical_finding_status": header.group(2),
            }
            records.append(current)
            index += 1
            continue

        field = FIELD_NAMES.get(lines[index])
        if (
            current is not None
            and field is not None
            and index + 1 < len(lines)
            and CASE_HEADER.fullmatch(lines[index + 1]) is None
            and lines[index + 1] not in FIELD_NAMES
        ):
            current[field] = lines[index + 1]
            index += 2
            continue
        index += 1

    if not records:
        raise ValueError("No synthetic claim records were found in the PDF text")

    for record in records:
        case_id = record["case_id"]
        missing = [field for field in REQUIRED_FIELDS if field not in record]
        if missing:
            raise ValueError(f"{case_id}: missing PDF fields: {', '.join(missing)}")
        try:
            record["age_years"] = int(record["age_years"])
            record["date_of_accident"] = date.fromisoformat(record["date_of_accident"]).isoformat()
        except ValueError as error:
            raise ValueError(f"{case_id}: invalid age or accident date") from error
        if record["age_years"] <= 0:
            raise ValueError(f"{case_id}: age must be positive")
        record["claim_amount_inr"] = _amount_in_rupees(
            record["claim_amount_inr"], case_id=case_id, field="claim amount"
        )
        record["approved_amount_inr"] = _amount_in_rupees(
            record["approved_amount_inr"], case_id=case_id, field="approved amount"
        )
    return records


def process_pdf(pdf_path: Path, db_path: Path) -> list[dict]:
    text = extract_pdf_text(pdf_path)
    records = parse_claim_records(text)
    reports = [
        {
            "report_id": uuid4().hex,
            "source_file": pdf_path.name,
            "case_id": record["case_id"],
            "claim": record,
            "outcome_basis": "Copied from the synthetic PDF; not independently validated against policy rules.",
            "independently_validated": False,
        }
        for record in records
    ]

    store = ReportStore(db_path)
    try:
        store.save_many(reports)
    finally:
        store.close()
    return reports


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path, help="Process this one PDF instead of showing the selection menu")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--db", type=Path, default=PROJECT_ROOT / "claims.db")
    args = parser.parse_args()

    try:
        pdf_path = args.pdf
        if pdf_path is None:
            pdf_path = select_pdf(list_pdfs(args.input_dir))
            if pdf_path is None:
                print("Cancelled.")
                return 0
        if pdf_path.suffix.casefold() != ".pdf":
            raise ValueError(f"Expected a PDF file: {pdf_path}")
        reports = process_pdf(pdf_path, args.db)
    except (OSError, ValueError, PdfReadError, sqlite3.Error) as error:
        print(f"PDF review failed: {error}", file=sys.stderr)
        return 2

    print(json.dumps({"reports_saved": len(reports), "reports": reports}, indent=2, ensure_ascii=False))
    print(f"Database: {args.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
