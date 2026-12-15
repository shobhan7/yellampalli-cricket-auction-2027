"""Create docs/sample-players-import.xlsx from the CSV sample."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "docs" / "sample-players-import.csv"
XLSX_PATH = ROOT / "docs" / "sample-players-import.xlsx"


def main() -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Players"
    ws.append(["name", "phone", "group"])
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ws.append([row["name"], row["phone"], row.get("group", "")])
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 12
    XLSX_PATH.parent.mkdir(parents=True, exist_ok=True)
    wb.save(XLSX_PATH)
    print("Wrote", XLSX_PATH)


if __name__ == "__main__":
    main()