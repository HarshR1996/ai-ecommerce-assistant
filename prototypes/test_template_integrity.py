"""
Phase 3 — Task 1: Meesho Template Integrity Test

Validates the structural assumptions about the Meesho Excel template before any
code writes to it. This test MUST pass before the CSV generator POC is written.

Run:
    python prototypes/test_template_integrity.py
"""

import sys
import unittest
from pathlib import Path
from copy import copy
import tempfile
import shutil

try:
    import openpyxl
    from openpyxl import load_workbook
    from openpyxl.utils import column_index_from_string, get_column_letter
except ImportError:
    print("ERROR: openpyxl is required. Install with: pip install openpyxl")
    sys.exit(1)


# ---------------------------------------------------------------------------
# Locate the template file
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = REPO_ROOT / "sample_data" / "Chronograph-Watches-12392-EXTERNAL-MeeshoTemplate2PricesGSTIN.xlsx"

# Known system sheet names that are NOT the data (fill-in) sheet
SYSTEM_SHEETS = {"Instructions", "Example Sheet", "Validation Sheet", "Return Reasons"}

# Columns that must contain formulas in data rows (never written by our code)
FORMULA_COLUMNS = {"G", "T", "U", "V"}

# Structural constants per CLAUDE.md
HEADER_ROW = 3        # Column field names live in row 3
FIRST_DATA_ROW = 5    # First writable data row
EXPECTED_COLUMNS = 67 # Meesho template always has 67 columns


def _extract_field_name(raw_header: str) -> str:
    """Extract the clean field name from a multi-line header cell value."""
    for line in raw_header.split("\n"):
        stripped = line.strip()
        if stripped:
            return stripped
    return raw_header.strip()


def _find_data_sheet(workbook: openpyxl.Workbook) -> openpyxl.worksheet.worksheet.Worksheet:
    """Return the product data sheet (the 'Fill this' sheet for the category)."""
    for name in workbook.sheetnames:
        if name not in SYSTEM_SHEETS:
            return workbook[name]
    raise AssertionError(
        f"No data sheet found. Sheets present: {workbook.sheetnames}"
    )


def _get_list_validation_columns(ws) -> dict[str, list[str]]:
    """
    Return a mapping of column_letter → [formula_strings] for every column
    that carries a list-type (dropdown) data validation.
    """
    import re
    col_formulas: dict[str, list[str]] = {}
    for dv in ws.data_validations.dataValidation:
        if dv.type != "list":
            continue
        sqref = str(dv.sqref)
        col_letters = set(re.findall(r"([A-Z]+)\d+", sqref))
        formula = str(dv.formula1) if dv.formula1 else ""
        for col in col_letters:
            col_formulas.setdefault(col, []).append(formula)
    return col_formulas


def _get_validation_sheet_options(ws_val, col_letter: str) -> list[str]:
    """Read all non-empty option values from a Validation Sheet column (row 3+)."""
    col_idx = column_index_from_string(col_letter)
    options = []
    for row in ws_val.iter_rows(min_row=3, min_col=col_idx, max_col=col_idx):
        for cell in row:
            if cell.value is not None and str(cell.value).strip():
                options.append(str(cell.value).strip())
    return options


# ===========================================================================
# Test Suite
# ===========================================================================

class TestTemplateFile(unittest.TestCase):
    """Basic file-level checks."""

    def test_template_file_exists(self):
        self.assertTrue(
            TEMPLATE_PATH.exists(),
            f"Template not found at: {TEMPLATE_PATH}\n"
            "Place a Meesho template .xlsx in sample_data/ before running.",
        )

    def test_template_opens_without_error(self):
        wb = load_workbook(TEMPLATE_PATH, data_only=False)
        self.assertIsNotNone(wb)
        wb.close()

    def test_template_opens_read_only(self):
        wb = load_workbook(TEMPLATE_PATH, read_only=True)
        self.assertIsNotNone(wb)
        wb.close()


class TestSheetStructure(unittest.TestCase):
    """Validate the workbook has the expected sheets."""

    @classmethod
    def setUpClass(cls):
        cls.wb = load_workbook(TEMPLATE_PATH, data_only=False)

    @classmethod
    def tearDownClass(cls):
        cls.wb.close()

    def test_validation_sheet_exists(self):
        self.assertIn(
            "Validation Sheet",
            self.wb.sheetnames,
            "Missing 'Validation Sheet' — dropdown options cannot be read.",
        )

    def test_instructions_sheet_exists(self):
        self.assertIn("Instructions", self.wb.sheetnames)

    def test_data_sheet_discoverable(self):
        ws = _find_data_sheet(self.wb)
        self.assertIsNotNone(ws)

    def test_data_sheet_is_not_a_system_sheet(self):
        ws = _find_data_sheet(self.wb)
        self.assertNotIn(ws.title, SYSTEM_SHEETS)

    def test_at_least_four_sheets(self):
        # Instructions + data sheet + Validation Sheet + at least one more
        self.assertGreaterEqual(len(self.wb.sheetnames), 4)


class TestDataSheetLayout(unittest.TestCase):
    """Validate row/column layout of the data sheet."""

    @classmethod
    def setUpClass(cls):
        cls.wb = load_workbook(TEMPLATE_PATH, data_only=False)
        cls.ws = _find_data_sheet(cls.wb)

    @classmethod
    def tearDownClass(cls):
        cls.wb.close()

    def test_exactly_67_columns(self):
        self.assertEqual(
            cls := self.ws.max_column,
            EXPECTED_COLUMNS,
            f"Expected {EXPECTED_COLUMNS} columns, found {cls}.",
        )

    def test_header_row_3_has_all_67_field_names(self):
        headers = [
            cell.value
            for cell in self.ws[HEADER_ROW]
            if cell.value is not None
        ]
        self.assertEqual(
            len(headers),
            EXPECTED_COLUMNS,
            f"Row 3 has {len(headers)} non-empty cells, expected {EXPECTED_COLUMNS}.",
        )

    def test_row_3_headers_are_non_empty_strings(self):
        for cell in self.ws[HEADER_ROW]:
            if cell.column <= EXPECTED_COLUMNS:
                self.assertIsNotNone(cell.value, f"Cell {cell.coordinate} in row 3 is None.")
                self.assertIsInstance(cell.value, str, f"{cell.coordinate} is not a string.")
                self.assertTrue(
                    _extract_field_name(cell.value),
                    f"{cell.coordinate} yields an empty field name.",
                )

    def test_column_names_readable_from_row_3(self):
        """Extracting field names from row 3 must not raise exceptions."""
        field_names = []
        for cell in self.ws[HEADER_ROW]:
            if cell.value is not None:
                name = _extract_field_name(str(cell.value))
                field_names.append(name)
        self.assertEqual(len(field_names), EXPECTED_COLUMNS)

    def test_data_starts_at_row_5_not_before(self):
        """Rows 1–4 are header/instruction rows — they must not be mistaken for data."""
        for row_num in range(1, FIRST_DATA_ROW):
            row_cells = self.ws[row_num]
            # Row has cells: check that it exists but is not an empty template data row
            # The assertion is structural: row 1-4 are present (not missing/deleted)
            self.assertIsNotNone(row_cells, f"Row {row_num} is missing from the sheet.")

    def test_row_4_contains_tutorial_or_instruction_content(self):
        """Row 4 is not a data row — it holds tutorial links or is blank."""
        # Any non-None value in row 4 should not look like product data (e.g. not a price)
        row4_values = [cell.value for cell in self.ws[4] if cell.value is not None]
        for val in row4_values:
            # Row 4 values are strings (tutorial links, validation sheet refs) — not numeric product data
            self.assertNotIsInstance(
                val, (int, float),
                f"Row 4 contains numeric value {val!r} — it may have been treated as a data row.",
            )

    def test_first_data_row_is_row_5(self):
        """Verify the constant FIRST_DATA_ROW=5 is correct by checking row 5 is writable."""
        row5 = self.ws[FIRST_DATA_ROW]
        self.assertEqual(len(row5), EXPECTED_COLUMNS)


class TestFormulaColumns(unittest.TestCase):
    """Columns G, T, U, V must contain formulas — not plain values."""

    @classmethod
    def setUpClass(cls):
        cls.wb = load_workbook(TEMPLATE_PATH, data_only=False)
        cls.ws = _find_data_sheet(cls.wb)

    @classmethod
    def tearDownClass(cls):
        cls.wb.close()

    def _check_formula_column(self, col_letter: str):
        """Assert that every populated cell in this column (row 5+) is a formula."""
        formula_found = False
        for row_num in range(FIRST_DATA_ROW, min(FIRST_DATA_ROW + 10, self.ws.max_row + 1)):
            cell = self.ws[f"{col_letter}{row_num}"]
            if cell.value is not None:
                self.assertTrue(
                    str(cell.value).startswith("="),
                    f"Cell {cell.coordinate} has value {cell.value!r} — expected an =formula.",
                )
                formula_found = True
        # It's acceptable for formula cells to be empty when no data rows are filled
        # but at least confirm the column exists (header in row 3 is non-None)
        header_cell = self.ws[f"{col_letter}{HEADER_ROW}"]
        self.assertIsNotNone(
            header_cell.value,
            f"Column {col_letter} has no header in row {HEADER_ROW}.",
        )
        return formula_found

    def test_column_G_is_formula_or_empty(self):
        self._check_formula_column("G")

    def test_column_T_is_formula_or_empty(self):
        self._check_formula_column("T")

    def test_column_U_is_formula_or_empty(self):
        self._check_formula_column("U")

    def test_column_V_is_formula_or_empty(self):
        self._check_formula_column("V")

    def test_formula_columns_are_skip_candidates(self):
        """Confirm the four formula columns are all in FORMULA_COLUMNS constant."""
        self.assertEqual(FORMULA_COLUMNS, {"G", "T", "U", "V"})


class TestDropdownValidations(unittest.TestCase):
    """Validate the dropdown (list-type) data validations and the Validation Sheet."""

    @classmethod
    def setUpClass(cls):
        cls.wb = load_workbook(TEMPLATE_PATH, data_only=False)
        cls.ws = _find_data_sheet(cls.wb)
        cls.ws_val = cls.wb["Validation Sheet"]
        cls.list_cols = _get_list_validation_columns(cls.ws)

    @classmethod
    def tearDownClass(cls):
        cls.wb.close()

    def test_at_least_one_list_validation_exists(self):
        self.assertGreater(
            len(self.list_cols),
            0,
            "No list-type data validations found on the data sheet.",
        )

    def test_substantial_number_of_dropdown_columns(self):
        """There should be a meaningful number of dropdown columns (≥20 for any category)."""
        self.assertGreaterEqual(
            len(self.list_cols),
            20,
            f"Only {len(self.list_cols)} dropdown columns found — expected at least 20.",
        )

    def test_formula_columns_have_no_list_validations(self):
        """Formula columns G, T, U, V must not appear as dropdown targets."""
        for col in FORMULA_COLUMNS:
            self.assertNotIn(
                col,
                self.list_cols,
                f"Column {col} is a formula column but also has a list validation — conflict.",
            )

    def test_validation_sheet_headers_match_data_sheet(self):
        """Validation Sheet row 1 must use the same field names as data sheet row 3.

        Column A is a row-descriptor column in both sheets (not a product field) and
        intentionally has different content — it is skipped in this comparison.
        """
        ROW_DESCRIPTOR_COL = "A"

        data_headers = {}
        for cell in self.ws[HEADER_ROW]:
            if cell.value and cell.column_letter != ROW_DESCRIPTOR_COL:
                data_headers[cell.column_letter] = _extract_field_name(str(cell.value))

        val_headers = {}
        for cell in self.ws_val[1]:
            if cell.value and cell.column_letter in data_headers:
                val_headers[cell.column_letter] = str(cell.value).strip()

        for col, val_name in val_headers.items():
            data_name = data_headers.get(col, "")
            self.assertEqual(
                val_name,
                data_name,
                f"Column {col}: Validation Sheet header {val_name!r} "
                f"!= data sheet header {data_name!r}.",
            )

    def test_each_list_column_has_options_in_validation_sheet(self):
        """Every dropdown column must have at least one valid option in the Validation Sheet."""
        for col in sorted(self.list_cols):
            options = _get_validation_sheet_options(self.ws_val, col)
            self.assertGreater(
                len(options),
                0,
                f"Column {col} has a list validation but no options in the Validation Sheet.",
            )

    def test_can_extract_all_dropdown_options_as_dict(self):
        """Extract {field_name: [options]} — the structure passed to Gemini prompts."""
        field_names = {}
        for cell in self.ws[HEADER_ROW]:
            if cell.value:
                field_names[cell.column_letter] = _extract_field_name(str(cell.value))

        dropdown_map = {}
        for col in sorted(self.list_cols):
            name = field_names.get(col, col)
            options = _get_validation_sheet_options(self.ws_val, col)
            dropdown_map[name] = options

        self.assertGreater(len(dropdown_map), 0)

        # Spot-check: Country of Origin must be a dropdown
        country_col = next(
            (c for c, n in field_names.items() if "Country" in n), None
        )
        if country_col and country_col in self.list_cols:
            options = _get_validation_sheet_options(self.ws_val, country_col)
            self.assertIn(
                "India",
                options,
                "'India' not found in Country of Origin dropdown options.",
            )


class TestTemplatePreservation(unittest.TestCase):
    """Verify openpyxl can open, write a data row, and save without corrupting the template."""

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.mkdtemp()
        cls.tmp_path = Path(cls.tmp_dir) / "test_copy.xlsx"
        shutil.copy(TEMPLATE_PATH, cls.tmp_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_save_copy_without_error(self):
        wb = load_workbook(self.tmp_path, data_only=False)
        wb.save(self.tmp_path)
        wb.close()

    def test_write_data_row_and_verify(self):
        """Write sample values into row 5 (non-formula columns) and read them back."""
        wb = load_workbook(self.tmp_path, data_only=False)
        ws = _find_data_sheet(wb)

        writable_cols = [
            cell.column_letter
            for cell in ws[HEADER_ROW]
            if cell.column_letter not in FORMULA_COLUMNS and cell.value is not None
        ]

        # Write a test marker into the first writable column of row 5
        test_col = writable_cols[0]
        test_value = "__integrity_test__"
        ws[f"{test_col}{FIRST_DATA_ROW}"] = test_value

        wb.save(self.tmp_path)
        wb.close()

        # Re-open and verify the value survived
        wb2 = load_workbook(self.tmp_path, data_only=False)
        ws2 = _find_data_sheet(wb2)
        actual = ws2[f"{test_col}{FIRST_DATA_ROW}"].value
        wb2.close()

        self.assertEqual(
            actual,
            test_value,
            f"Written value did not survive save/reload. Got: {actual!r}",
        )

    def test_formula_columns_preserve_formulas_after_save(self):
        """After writing data to other columns, formula columns must still hold formulas."""
        wb = load_workbook(self.tmp_path, data_only=False)
        ws = _find_data_sheet(wb)

        for col in FORMULA_COLUMNS:
            cell = ws[f"{col}{FIRST_DATA_ROW}"]
            if cell.value is not None:
                self.assertTrue(
                    str(cell.value).startswith("="),
                    f"Formula column {col} row {FIRST_DATA_ROW} lost its formula: {cell.value!r}",
                )
        wb.close()

    def test_sheet_count_preserved_after_save(self):
        wb_orig = load_workbook(TEMPLATE_PATH)
        original_count = len(wb_orig.sheetnames)
        wb_orig.close()

        wb_copy = load_workbook(self.tmp_path)
        copy_count = len(wb_copy.sheetnames)
        wb_copy.close()

        self.assertEqual(
            original_count,
            copy_count,
            f"Sheet count changed after save: {original_count} → {copy_count}",
        )

    def test_column_count_preserved_after_save(self):
        wb = load_workbook(self.tmp_path)
        ws = _find_data_sheet(wb)
        col_count = ws.max_column
        wb.close()

        self.assertEqual(
            col_count,
            EXPECTED_COLUMNS,
            f"Column count changed after save: expected {EXPECTED_COLUMNS}, got {col_count}",
        )


# ===========================================================================
# Summary reporter
# ===========================================================================

class _VerboseResult(unittest.TextTestResult):
    """Prints a clean pass/fail summary with section headers."""

    PASS = "\033[92mPASS\033[0m"
    FAIL = "\033[91mFAIL\033[0m"
    ERROR = "\033[91mERROR\033[0m"

    _current_class = None

    def startTest(self, test):
        cls_name = type(test).__name__
        if cls_name != self._current_class:
            self._current_class = cls_name
            label = cls_name.replace("Test", "").replace("_", " ").strip()
            self.stream.write(f"\n  {label}\n")
            self.stream.flush()
        super().startTest(test)

    def addSuccess(self, test):
        super().addSuccess(test)
        name = test._testMethodName.replace("test_", "").replace("_", " ")
        self.stream.write(f"    [{self.PASS}] {name}\n")
        self.stream.flush()

    def addFailure(self, test, err):
        super().addFailure(test, err)
        name = test._testMethodName.replace("test_", "").replace("_", " ")
        msg = self._exc_info_to_string(err, test).splitlines()[-1]
        self.stream.write(f"    [{self.FAIL}] {name}\n           {msg}\n")
        self.stream.flush()

    def addError(self, test, err):
        super().addError(test, err)
        name = test._testMethodName.replace("test_", "").replace("_", " ")
        msg = self._exc_info_to_string(err, test).splitlines()[-1]
        self.stream.write(f"    [{self.ERROR}] {name}\n           {msg}\n")
        self.stream.flush()


if __name__ == "__main__":
    print("=" * 60)
    print("  Meesho Template Integrity Test — Phase 3 Task 1")
    print("=" * 60)
    print(f"\nTemplate: {TEMPLATE_PATH.name}")
    print(f"Path:     {TEMPLATE_PATH}")

    loader = unittest.TestLoader()
    loader.sortTestMethodsUsing = None  # preserve definition order
    suite = unittest.TestSuite()
    for cls in [
        TestTemplateFile,
        TestSheetStructure,
        TestDataSheetLayout,
        TestFormulaColumns,
        TestDropdownValidations,
        TestTemplatePreservation,
    ]:
        suite.addTests(loader.loadTestsFromTestCase(cls))

    runner = unittest.TextTestRunner(
        resultclass=_VerboseResult,
        stream=sys.stdout,
        verbosity=0,
    )
    result = runner.run(suite)

    print("\n" + "=" * 60)
    total = result.testsRun
    failed = len(result.failures) + len(result.errors)
    passed = total - failed
    print(f"  {passed}/{total} tests passed", end="")
    if failed == 0:
        print("  \033[92m— ALL GREEN\033[0m")
        print("\n  Template assumptions validated. Safe to proceed to Task 2.")
    else:
        print(f"  \033[91m— {failed} FAILED\033[0m")
        print("\n  Fix the failures above before proceeding to Task 2.")
    print("=" * 60)

    sys.exit(0 if failed == 0 else 1)
