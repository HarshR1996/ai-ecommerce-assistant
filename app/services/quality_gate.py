"""
Quality checks for a single product's listing data (in-memory dict).
Operates on the field dict before writing to Excel, so issues can be
surfaced to the caller without a round-trip through the file.
"""
import re
from dataclasses import dataclass

REQUIRED_FIELDS = {
    "Product Name", "Meesho Price", "MRP", "GST %", "SKU ID",
    "Brand Name", "Country of Origin", "Net Quantity (N)", "Inventory",
}
VALID_GST = {"0", "5", "12", "18", "28"}


@dataclass
class QualityIssue:
    field: str
    level: str    # "error" | "warning"
    message: str


def check_listing(fields: dict) -> list[QualityIssue]:
    """Run all quality checks and return a list of issues (never raises)."""
    issues: list[QualityIssue] = []
    _check_required(fields, issues)
    _check_product_name(fields, issues)
    _check_price_sanity(fields, issues)
    _check_gst(fields, issues)
    _check_description(fields, issues)
    _check_pincode(fields, issues)
    return issues


def has_errors(issues: list[QualityIssue]) -> bool:
    return any(i.level == "error" for i in issues)


def to_dict(issues: list[QualityIssue]) -> dict:
    """Serialize for storage in task_products.listing_validation JSONB column."""
    return {
        "errors": [
            {"field": i.field, "message": i.message}
            for i in issues if i.level == "error"
        ],
        "warnings": [
            {"field": i.field, "message": i.message}
            for i in issues if i.level == "warning"
        ],
    }


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def _check_required(fields: dict, issues: list) -> None:
    for f in REQUIRED_FIELDS:
        if not fields.get(f):
            issues.append(QualityIssue(f, "error", f"Required field '{f}' is empty"))


def _check_product_name(fields: dict, issues: list) -> None:
    name = str(fields.get("Product Name", ""))
    if not name:
        return  # already caught by _check_required
    if len(name) > 60:
        issues.append(QualityIssue(
            "Product Name", "error",
            f"Too long ({len(name)} chars, max 60): '{name[:50]}...'"
        ))
    elif len(name) < 20:
        issues.append(QualityIssue(
            "Product Name", "warning",
            f"Short ({len(name)} chars) — may hurt SEO"
        ))


def _check_price_sanity(fields: dict, issues: list) -> None:
    try:
        price = float(str(fields.get("Meesho Price", 0) or 0))
        mrp = float(str(fields.get("MRP", 0) or 0))
        if price > 0 and mrp > 0 and price > mrp:
            issues.append(QualityIssue(
                "Meesho Price", "error",
                f"Selling price ({price}) is higher than MRP ({mrp})"
            ))
    except (ValueError, TypeError):
        pass


def _check_gst(fields: dict, issues: list) -> None:
    gst = fields.get("GST %")
    if gst is None:
        return
    raw = str(gst)
    gst_str = str(int(float(raw))) if raw.replace(".", "", 1).isdigit() else raw
    if gst_str not in VALID_GST:
        issues.append(QualityIssue(
            "GST %", "warning",
            f"Unexpected value {gst!r} (expected: {', '.join(sorted(VALID_GST))})"
        ))


def _check_description(fields: dict, issues: list) -> None:
    desc = str(fields.get("Product Description", "") or "")
    if not desc:
        issues.append(QualityIssue("Product Description", "error", "Description is empty"))
        return
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", desc) if s.strip()]
    if len(sentences) < 3:
        issues.append(QualityIssue(
            "Product Description", "warning",
            f"Only {len(sentences)} sentence(s) — Meesho recommends 3-5"
        ))


def _check_pincode(fields: dict, issues: list) -> None:
    pin = str(fields.get("Manufacturer/Packer Pincode", "") or "")
    if pin and not re.fullmatch(r"\d{6}", pin):
        issues.append(QualityIssue(
            "Manufacturer/Packer Pincode", "warning",
            f"Expected 6-digit number, got: {pin!r}"
        ))
