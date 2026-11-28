"""Create a small, entirely synthetic workbook using the collector schema."""

import argparse
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from .config import DEFAULT_EXCEL_PATH
from .excel_store import REQUIRED_HEADERS


def create_example_workbook(destination: Path) -> None:
    """Write three fictional records and one empty row to a new workbook."""
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Synthetic example"
        sheet.append(REQUIRED_HEADERS)
        sheet.append(["Example Store A", "synthetic_fixture_a", 12, 120, 2021])
        sheet.append([])
        sheet.append(["Example Store B", "synthetic_fixture_b", 3, 41])
        sheet.append(["Example Store C", "synthetic_fixture_c"])
        sheet.freeze_panes = "A2"
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = max(
                15, max(len(str(cell.value or "")) for cell in column) + 3
            )
        content = BytesIO()
        workbook.save(content)
    finally:
        workbook.close()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as file:
        file.write(content.getbuffer())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_EXCEL_PATH)
    args = parser.parse_args()
    try:
        create_example_workbook(args.output)
    except FileExistsError:
        parser.error(f"The destination already exists: {args.output}")
    print(f"Created synthetic workbook: {args.output}")


if __name__ == "__main__":
    main()
