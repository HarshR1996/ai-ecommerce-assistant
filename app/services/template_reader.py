"""
Reads the Meesho Excel template structure: column map, dropdown options, category.
All functions are pure (no side-effects) and safe to call from a thread.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

SYSTEM_SHEETS = frozenset(
    {"Instructions", "Example Sheet", "Validation Sheet", "Return Reasons"}
)
FORMULA_COLUMNS = frozenset({"G", "T", "U", "V"})
SKIP_COLUMNS = FORMULA_COLUMNS | frozenset({"A", "B", "C"})
HEADER_ROW = 3
FIRST_DATA_ROW = 5


@dataclass(frozen=True)
class TemplateInfo:
    category: str
    column_map: dict[str, str]               # col_letter → field_name
    name_to_col: dict[str, str]              # field_name → col_letter
    dropdown_options: dict[str, list[str]]   # field_name → valid options list


def load_template(path: Path) -> TemplateInfo:
    """Parse a Meesho Excel template and return its structural metadata."""
    wb = load_workbook(path, data_only=False)
    ws = _find_data_sheet(wb)
    col_map = _read_column_map(ws)
    dropdown_options = _read_dropdown_options(wb, ws, col_map)
    category = _extract_category(wb)
    wb.close()
    return TemplateInfo(
        category=category,
        column_map=col_map,
        name_to_col={v: k for k, v in col_map.items()},
        dropdown_options=dropdown_options,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _find_data_sheet(wb):
    for name in wb.sheetnames:
        if name not in SYSTEM_SHEETS:
            return wb[name]
    raise RuntimeError(f"No data sheet found. Sheets: {wb.sheetnames}")


def _extract_field_name(raw: str) -> str:
    for line in raw.split("\n"):
        s = line.strip()
        if s:
            return s
    return raw.strip()


def _read_column_map(ws) -> dict[str, str]:
    return {
        cell.column_letter: _extract_field_name(str(cell.value))
        for cell in ws[HEADER_ROW]
        if cell.value is not None
    }


def _read_dropdown_options(wb, ws_data, col_map: dict[str, str]) -> dict[str, list[str]]:
    ws_val = wb["Validation Sheet"]

    list_cols: set[str] = set()
    for dv in ws_data.data_validations.dataValidation:
        if dv.type == "list":
            for col in set(re.findall(r"([A-Z]+)\d+", str(dv.sqref))):
                list_cols.add(col)

    options: dict[str, list[str]] = {}
    for col_letter in list_cols:
        field_name = col_map.get(col_letter, col_letter)
        col_idx = column_index_from_string(col_letter)
        vals = [
            str(cell.value).strip()
            for row in ws_val.iter_rows(min_row=3, min_col=col_idx, max_col=col_idx)
            for cell in row
            if cell.value is not None and str(cell.value).strip()
        ]
        if vals:
            options[field_name] = vals

    return options


def _extract_category(wb) -> str:
    ws = _find_data_sheet(wb)
    name = ws.title
    for suffix in (" Fill this", "-Fill this", " fill this"):
        if suffix.lower() in name.lower():
            name = name[: name.lower().index(suffix.lower())]
            break
    return name.replace("-", " ").strip()
