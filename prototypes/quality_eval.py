"""
Phase 3 — Task 8: Quality Evaluation Scripts

Automated scoring of AI-generated Meesho listings and product images
against Meesho listing guidelines.

Usage:
    # Evaluate a listing Excel (auto-finds the template in sample_data/)
    python prototypes/quality_eval.py --listing output/accuracy_test.xlsx

    # Evaluate generated product images
    python prototypes/quality_eval.py --images "output/images/product 1/"

    # Evaluate both at once
    python prototypes/quality_eval.py \
        --listing output/accuracy_test.xlsx \
        --images "output/images/product 1/"

    # Specify template explicitly if needed
    python prototypes/quality_eval.py \
        --listing output/accuracy_test.xlsx \
        --template "sample_data/Chronograph-Watches-12392-EXTERNAL-MeeshoTemplate2PricesGSTIN.xlsx"

Requires:
    pip install openpyxl Pillow
    (pyyaml only needed if --ai-check flag is used with prompts/loader)

Exit codes:
    0 — all checks PASS or WARN
    1 — any check FAIL
"""

import argparse
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
_missing: list[str] = []
try:
    from openpyxl import load_workbook
    from openpyxl.utils import column_index_from_string
except ImportError:
    _missing.append("openpyxl")
try:
    from PIL import Image, ImageStat
except ImportError:
    _missing.append("Pillow")

if _missing:
    print(f"ERROR: Missing packages: {', '.join(_missing)}")
    print(f"       pip install {' '.join(_missing)}")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent

SYSTEM_SHEETS = {"Instructions", "Example Sheet", "Validation Sheet", "Return Reasons"}
FORMULA_COLUMNS = {"G", "T", "U", "V"}
HEADER_ROW = 3
FIRST_DATA_ROW = 5

REQUIRED_FIELDS = {
    "Product Name", "Meesho Price", "MRP", "GST %", "SKU ID",
    "Brand Name", "Country of Origin", "Net Quantity (N)", "Inventory",
}
VALID_GST = {"0", "5", "12", "18", "28"}

# Fields with list validations in the template that are written as free text
DROPDOWN_BYPASS = {"Group ID"}

TARGET_SIZE = 1024
MAX_FILE_SIZE_MB = 2.0
CORNER_PX = 20
WHITE_MIN = 235
WHITE_BG_SLOT_NAMES = {"white_bg_main", "alternate_angle", "infographic"}


# ---------------------------------------------------------------------------
# Check result model
# ---------------------------------------------------------------------------

@dataclass
class Check:
    label: str
    status: str       # "PASS" | "WARN" | "FAIL"
    detail: str


@dataclass
class SubjectResult:
    name: str
    checks: list[Check] = field(default_factory=list)

    def add(self, label: str, status: str, detail: str) -> None:
        self.checks.append(Check(label, status, detail))

    def passed(self, label: str, detail: str) -> None:
        self.add(label, "PASS", detail)

    def warned(self, label: str, detail: str) -> None:
        self.add(label, "WARN", detail)

    def failed(self, label: str, detail: str) -> None:
        self.add(label, "FAIL", detail)

    @property
    def score(self) -> tuple[float, int]:
        pts = sum(
            1.0 if c.status == "PASS" else 0.5 if c.status == "WARN" else 0.0
            for c in self.checks
        )
        return pts, len(self.checks)

    @property
    def pct(self) -> int:
        pts, total = self.score
        return round(pts / total * 100) if total else 0

    @property
    def has_failures(self) -> bool:
        return any(c.status == "FAIL" for c in self.checks)


# ---------------------------------------------------------------------------
# Template helpers (minimal — read column map + dropdown options from xlsx)
# ---------------------------------------------------------------------------

def _find_data_sheet(wb):
    for name in wb.sheetnames:
        if name not in SYSTEM_SHEETS:
            return wb[name]
    raise RuntimeError(f"No data sheet found in workbook. Sheets: {wb.sheetnames}")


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


def _read_dropdown_options(wb, ws_data) -> dict[str, list[str]]:
    ws_val = wb["Validation Sheet"]
    col_map = _read_column_map(ws_data)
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


def _auto_find_template() -> Path | None:
    candidates = sorted(
        (REPO_ROOT / "sample_data").glob("*.xlsx"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


# ---------------------------------------------------------------------------
# Listing evaluation
# ---------------------------------------------------------------------------

def _read_listing_rows(listing_path: Path, col_map: dict[str, str]) -> list[dict[str, tuple]]:
    """Return list of {field_name: (col_letter, value)} dicts for each data row."""
    wb = load_workbook(listing_path, data_only=True)
    ws = _find_data_sheet(wb)

    name_to_col = {v: k for k, v in col_map.items()}
    rows = []
    for row_idx in range(FIRST_DATA_ROW, ws.max_row + 1):
        row_data: dict[str, tuple] = {}
        has_any = False
        for field_name, col_letter in name_to_col.items():
            cell = ws[f"{col_letter}{row_idx}"]
            val = cell.value
            if val is not None and str(val).strip():
                has_any = True
            row_data[field_name] = (col_letter, val)
        if has_any:
            rows.append(row_data)

    wb.close()
    return rows


def _check_required_fields(row: dict, result: SubjectResult) -> None:
    missing = []
    for field_name in REQUIRED_FIELDS:
        _, val = row.get(field_name, (None, None))
        if val is None or str(val).strip() == "":
            missing.append(field_name)
    if not missing:
        result.passed("Required fields", f"all {len(REQUIRED_FIELDS)} present")
    else:
        result.failed("Required fields", f"missing: {', '.join(sorted(missing))}")


def _check_product_name(row: dict, result: SubjectResult) -> None:
    _, val = row.get("Product Name", (None, None))
    if val is None or str(val).strip() == "":
        result.failed("Product Name", "empty")
        return
    name = str(val).strip()
    length = len(name)
    if length > 60:
        result.failed("Product Name length", f"{length} chars (max 60): '{name[:50]}...'")
    elif length < 20:
        result.warned("Product Name length", f"{length} chars — may be too short for SEO")
    else:
        result.passed("Product Name length", f"{length} chars: '{name[:50]}'")


def _check_price_sanity(row: dict, result: SubjectResult) -> None:
    _, price = row.get("Meesho Price", (None, None))
    _, mrp = row.get("MRP", (None, None))
    issues = []
    try:
        p = float(str(price))
        m = float(str(mrp))
        if p <= 0:
            issues.append("Meesho Price must be > 0")
        if m <= 0:
            issues.append("MRP must be > 0")
        if p > 0 and m > 0 and p > m:
            issues.append(f"Meesho Price ({p}) > MRP ({m})")
        if not issues:
            discount = round((1 - p / m) * 100)
            result.passed("Price sanity", f"Price={p}, MRP={m}, discount={discount}%")
    except (ValueError, TypeError):
        issues.append(f"non-numeric price or MRP (price={price!r}, mrp={mrp!r})")

    if issues:
        result.failed("Price sanity", "; ".join(issues))


def _check_gst(row: dict, result: SubjectResult) -> None:
    _, val = row.get("GST %", (None, None))
    if val is None or str(val).strip() == "":
        result.failed("GST %", "empty")
        return
    gst_str = str(int(float(str(val)))) if str(val).replace(".", "", 1).isdigit() else str(val)
    if gst_str in VALID_GST:
        result.passed("GST %", f"{gst_str}%")
    else:
        result.warned("GST %", f"unexpected value: {val!r} (expected: {', '.join(sorted(VALID_GST))}%)")


def _check_dropdown_compliance(row: dict, dropdown_options: dict[str, list[str]], result: SubjectResult) -> None:
    violations: list[str] = []
    checked = 0
    for field_name, options in dropdown_options.items():
        if field_name in DROPDOWN_BYPASS or field_name not in row:
            continue
        _, val = row[field_name]
        if val is None or str(val).strip() == "":
            continue
        checked += 1
        str_val = str(val).strip()
        str_options = [str(o) for o in options]
        if str_val not in str_options:
            violations.append(f"'{field_name}'={str_val!r}")

    if not violations:
        result.passed("Dropdown compliance", f"{checked} dropdown fields valid")
    elif len(violations) <= 3:
        result.warned("Dropdown compliance", f"{len(violations)} invalid: {', '.join(violations)}")
    else:
        result.warned("Dropdown compliance", f"{len(violations)} invalid fields (first 3: {', '.join(violations[:3])})")


def _check_pincode(row: dict, result: SubjectResult) -> None:
    _, val = row.get("Manufacturer/Packer Pincode", (None, None))
    if val is None or str(val).strip() == "":
        result.warned("Pincode", "Manufacturer/Packer Pincode empty")
        return
    pin = str(val).strip()
    if re.fullmatch(r"\d{6}", pin):
        result.passed("Pincode", f"{pin}")
    else:
        result.warned("Pincode", f"expected 6-digit string, got: {pin!r}")


def _check_description(row: dict, result: SubjectResult) -> None:
    _, val = row.get("Product Description", (None, None))
    if val is None or str(val).strip() == "":
        result.failed("Description", "empty")
        return
    text = str(val).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    count = len(sentences)
    if count >= 3:
        result.passed("Description", f"{count} sentences, {len(text)} chars")
    elif count >= 1:
        result.warned("Description", f"only {count} sentence(s) — Meesho recommends 3-5")
    else:
        result.warned("Description", "no sentence-ending punctuation found")


def _check_sku_uniqueness(all_skus: list[str], result: SubjectResult) -> None:
    seen: dict[str, int] = {}
    duplicates: list[str] = []
    for sku in all_skus:
        if sku:
            seen[sku] = seen.get(sku, 0) + 1
    duplicates = [sku for sku, count in seen.items() if count > 1]
    if not duplicates:
        result.passed("SKU uniqueness", f"{len([s for s in all_skus if s])} unique SKUs")
    else:
        result.failed("SKU uniqueness", f"duplicate SKUs: {', '.join(duplicates)}")


def evaluate_listing(listing_path: Path, template_path: Path) -> list[SubjectResult]:
    wb_tmpl = load_workbook(template_path, data_only=False)
    ws_tmpl = _find_data_sheet(wb_tmpl)
    col_map = _read_column_map(ws_tmpl)
    dropdown_options = _read_dropdown_options(wb_tmpl, ws_tmpl)
    wb_tmpl.close()

    rows = _read_listing_rows(listing_path, col_map)
    if not rows:
        print("  WARNING: no data rows found in listing file.")
        return []

    # Collect SKUs for cross-product uniqueness check
    all_skus = [str(r.get("SKU ID", (None, None))[1] or "").strip() for r in rows]

    results: list[SubjectResult] = []
    for idx, row in enumerate(rows):
        _, name_val = row.get("Product Name", (None, None))
        label = str(name_val or f"Row {FIRST_DATA_ROW + idx}")[:40]
        res = SubjectResult(name=f"Row {FIRST_DATA_ROW + idx} — {label}")

        _check_required_fields(row, res)
        _check_product_name(row, res)
        _check_price_sanity(row, res)
        _check_gst(row, res)
        _check_dropdown_compliance(row, dropdown_options, res)
        _check_pincode(row, res)
        _check_description(row, res)

        # SKU uniqueness is cross-product — report it on each row
        sku_result = SubjectResult(name="_sku")
        _check_sku_uniqueness(all_skus, sku_result)
        res.checks.append(sku_result.checks[0])

        results.append(res)

    return results


# ---------------------------------------------------------------------------
# Image evaluation
# ---------------------------------------------------------------------------

def _corner_is_white(img: "Image.Image") -> tuple[bool, str]:
    rgb = img.convert("RGB")
    s = CORNER_PX
    corners = [
        (0, 0, s, s, "TL"),
        (TARGET_SIZE - s, 0, TARGET_SIZE, s, "TR"),
        (0, TARGET_SIZE - s, s, TARGET_SIZE, "BL"),
        (TARGET_SIZE - s, TARGET_SIZE - s, TARGET_SIZE, TARGET_SIZE, "BR"),
    ]
    non_white = []
    for x1, y1, x2, y2, label in corners:
        crop = rgb.crop((x1, y1, x2, y2))
        stat = ImageStat.Stat(crop)
        avg = tuple(int(m) for m in stat.mean)
        if min(avg) < WHITE_MIN:
            non_white.append(f"{label}:{avg}")
    ok = len(non_white) == 0
    detail = "all corners white" if ok else f"non-white corners: {', '.join(non_white)}"
    return ok, detail


def _has_content(img: "Image.Image") -> tuple[bool, str]:
    """Check image is not blank using grayscale standard deviation."""
    stat = ImageStat.Stat(img.convert("L"))
    stddev = stat.stddev[0]
    has = stddev > 10.0
    detail = f"stddev={stddev:.1f} ({'content detected' if has else 'image appears blank'})"
    return has, detail


def _slot_name_from_path(path: Path) -> str:
    name = path.stem
    for known in WHITE_BG_SLOT_NAMES:
        if known in name:
            return known
    return name


def evaluate_images(images_dir: Path) -> list[SubjectResult]:
    jpg_files = sorted(images_dir.glob("*.jpg")) + sorted(images_dir.glob("*.jpeg"))
    if not jpg_files:
        print(f"  WARNING: no JPG files found in {images_dir}")
        return []

    results: list[SubjectResult] = []
    for path in jpg_files:
        res = SubjectResult(name=path.name)
        img_bytes = path.read_bytes()
        size_mb = len(img_bytes) / (1024 * 1024)

        try:
            img = Image.open(io.BytesIO(img_bytes))
        except Exception as e:
            res.failed("Image open", str(e))
            results.append(res)
            continue

        # Dimensions
        if img.size == (TARGET_SIZE, TARGET_SIZE):
            res.passed("Dimensions", f"{img.size[0]}x{img.size[1]}")
        else:
            res.warned("Dimensions", f"{img.size[0]}x{img.size[1]} (expected {TARGET_SIZE}x{TARGET_SIZE})")

        # File size
        if size_mb <= MAX_FILE_SIZE_MB:
            res.passed("File size", f"{size_mb:.2f} MB")
        else:
            res.failed("File size", f"{size_mb:.2f} MB > {MAX_FILE_SIZE_MB} MB limit")

        # White background (only for slots that require it)
        slot_name = _slot_name_from_path(path)
        if slot_name in WHITE_BG_SLOT_NAMES:
            ok, detail = _corner_is_white(img)
            if ok:
                res.passed("White background", detail)
            else:
                res.warned("White background", detail)
        else:
            res.passed("White background", f"N/A for slot '{slot_name}'")

        # Has content
        has, detail = _has_content(img)
        if has:
            res.passed("Has content", detail)
        else:
            res.failed("Has content", f"image appears blank ({detail})")

        results.append(res)

    return results


# ---------------------------------------------------------------------------
# Report printer
# ---------------------------------------------------------------------------

STATUS_ICON = {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]"}
SEP = "=" * 60


def _print_subject(res: SubjectResult, verbose: bool = True) -> None:
    pts, total = res.score
    pct = res.pct
    flag = " *** FAIL ***" if res.has_failures else ""
    print(f"\n  {res.name}{flag}")
    if verbose:
        for chk in res.checks:
            icon = STATUS_ICON[chk.status]
            print(f"    {icon} {chk.label}: {chk.detail}")
    print(f"    Score: {pts:.1f}/{total} ({pct}%)")


def _print_report(results: list[SubjectResult], title: str) -> bool:
    any_fail = False
    print(f"\n{SEP}")
    print(title)
    print(SEP)
    print(f"  Subjects: {len(results)}")

    for res in results:
        _print_subject(res)
        if res.has_failures:
            any_fail = True

    total_pts = sum(res.score[0] for res in results)
    total_chk = sum(res.score[1] for res in results)
    overall = round(total_pts / total_chk * 100) if total_chk else 0

    print(f"\n  Overall : {total_pts:.1f}/{total_chk} checks ({overall}%)")
    if any_fail:
        print("  Result  : FAIL — see items marked *** FAIL *** above")
    else:
        print("  Result  : PASS (all critical checks pass)")
    return not any_fail


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Quality evaluation for AI-generated Meesho listings and images"
    )
    parser.add_argument("--listing", metavar="PATH", help="Generated listing Excel file to evaluate")
    parser.add_argument(
        "--template", metavar="PATH",
        help="Meesho template Excel (auto-detected from sample_data/ if omitted)",
    )
    parser.add_argument("--images", metavar="DIR", help="Directory of generated product images to evaluate")
    args = parser.parse_args()

    if not args.listing and not args.images:
        parser.error("Provide at least one of --listing or --images.")

    all_pass = True

    if args.listing:
        listing_path = Path(args.listing)
        if not listing_path.exists():
            print(f"ERROR: Listing file not found: {listing_path}")
            sys.exit(1)

        template_path = Path(args.template) if args.template else _auto_find_template()
        if not template_path or not template_path.exists():
            print("ERROR: Could not find Meesho template. Use --template to specify the path.")
            sys.exit(1)

        print(f"\n  Listing  : {listing_path}")
        print(f"  Template : {template_path}")
        results = evaluate_listing(listing_path, template_path)
        ok = _print_report(results, "LISTING QUALITY EVALUATION")
        if not ok:
            all_pass = False

    if args.images:
        images_dir = Path(args.images)
        if not images_dir.is_dir():
            print(f"ERROR: Images directory not found: {images_dir}")
            sys.exit(1)

        print(f"\n  Images   : {images_dir}")
        results = evaluate_images(images_dir)
        ok = _print_report(results, "IMAGE QUALITY EVALUATION")
        if not ok:
            all_pass = False

    sys.exit(0 if all_pass else 1)


if __name__ == "__main__":
    main()
