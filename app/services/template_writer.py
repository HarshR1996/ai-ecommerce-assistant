"""
Writes listing data dicts into a copy of the Meesho Excel template.
openpyxl is not thread-safe for concurrent writes; call from one thread at a time.
"""
import shutil
from pathlib import Path

from openpyxl import load_workbook

SYSTEM_SHEETS = frozenset(
    {"Instructions", "Example Sheet", "Validation Sheet", "Return Reasons"}
)
FORMULA_COLUMNS = frozenset({"G", "T", "U", "V"})
FIRST_DATA_ROW = 5


def write_template(
    template_path: Path,
    output_path: Path,
    products_data: list[dict],
    name_to_col: dict[str, str],
) -> None:
    """
    Copy template_path to output_path and fill each product into a data row
    starting at row 5. Skips formula columns and any field not in name_to_col.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(template_path, output_path)

    wb = load_workbook(output_path, data_only=False)
    ws = _find_data_sheet(wb)

    for idx, fields in enumerate(products_data):
        row_num = FIRST_DATA_ROW + idx
        for field_name, value in fields.items():
            col_letter = name_to_col.get(field_name)
            if col_letter is None or col_letter in FORMULA_COLUMNS:
                continue
            clean = _clean_value(value)
            ws[f"{col_letter}{row_num}"] = clean if clean not in ("", None) else None

    wb.save(output_path)
    wb.close()


def _find_data_sheet(wb):
    for name in wb.sheetnames:
        if name not in SYSTEM_SHEETS:
            return wb[name]
    raise RuntimeError(f"No data sheet found. Sheets: {wb.sheetnames}")


def _clean_value(val):
    """Normalize floats that are whole numbers to int (Meesho rejects 999.0)."""
    if isinstance(val, float) and val.is_integer():
        return int(val)
    if isinstance(val, str):
        stripped = val.strip()
        try:
            f = float(stripped)
            if f.is_integer():
                return int(f)
        except ValueError:
            pass
    return val
