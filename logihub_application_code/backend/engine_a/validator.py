"""A-G2: Shipment CSV validator for LogiHub Group A data ingestion.

Public API
----------
validate_shipment_csv(filepath)        -- run 7-step validation, return result dict
convert_weight_to_volume(weight_kg, sub_code, density_table_path=None)  -- utility
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REQUIRED_COLUMNS = {
    "shipment_id",
    "origin_region",
    "destination_region",
    "product_family",
    "weight_kg",
    "shipment_date",
    "sku_code",
}

VALID_PRODUCT_FAMILIES = {
    "Fresh_Food",
    "FMCG_Packaged",
    "Pharmaceuticals",
    "Industrial_Materials",
    "Durables_Electronics",
    "Ecommerce_Misc",
}

# 17 canonical Korean administrative regions (full names only; aliases accepted via
# _REGION_ALIASES for leniency but the canonical set is what validation checks against).
KOREAN_REGIONS_17 = {
    "서울특별시", "부산광역시", "대구광역시", "인천광역시", "광주광역시",
    "대전광역시", "울산광역시", "세종특별자치시", "경기도", "강원특별자치도",
    "충청북도", "충청남도", "전북특별자치도", "전라남도", "경상북도",
    "경상남도", "제주특별자치도",
}

# Accepted aliases mapped to canonical names — checked during region validation so
# that the validator is tolerant of shortened forms found in real Korean data exports.
_REGION_ALIASES: dict[str, str] = {
    alias: canonical
    for canonical, aliases in [
        ("서울특별시",    ["서울", "서울시"]),
        ("부산광역시",    ["부산", "부산시"]),
        ("대구광역시",    ["대구", "대구시"]),
        ("인천광역시",    ["인천", "인천시"]),
        ("광주광역시",    ["광주", "광주시"]),
        ("대전광역시",    ["대전", "대전시"]),
        ("울산광역시",    ["울산", "울산시"]),
        ("세종특별자치시", ["세종", "세종시"]),
        ("경기도",       ["경기"]),
        ("강원특별자치도", ["강원", "강원도"]),
        ("충청북도",     ["충북"]),
        ("충청남도",     ["충남"]),
        ("전북특별자치도", ["전북", "전라북도"]),
        ("전라남도",     ["전남"]),
        ("경상북도",     ["경북"]),
        ("경상남도",     ["경남"]),
        ("제주특별자치도", ["제주", "제주도"]),
    ]
    for alias in aliases
}

_VALID_REGIONS_ALL: set[str] = KOREAN_REGIONS_17 | set(_REGION_ALIASES.keys())

# SKU pattern: 2-4 uppercase letters, hyphen, 4-6 digits.  e.g. "FF-001", "ABCD-123456"
_SKU_PATTERN = re.compile(r"^[A-Z]{2,4}-[0-9]{4,6}$")

# Z-score threshold for outlier detection
_OUTLIER_ZSCORE = 3.0

# Default density table path (relative to this file)
_DEFAULT_DENSITY_TABLE = (
    Path(__file__).resolve().parent.parent / "mocks" / "group_A_data" / "density_table.json"
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load_density_lookup(density_table_path: str | Path | None) -> dict[str, float]:
    """Return {sub_code: density_kg_per_m3} from the density JSON, or {} on failure."""
    path = Path(density_table_path) if density_table_path else _DEFAULT_DENSITY_TABLE
    if not path.exists():
        return {}
    try:
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        return {
            entry["sub_code"]: float(entry["density_kg_per_m3"])
            for entry in data.get("density_table", [])
            if "sub_code" in entry and "density_kg_per_m3" in entry
        }
    except Exception:
        return {}


def _load_known_sub_codes(density_table_path: str | Path | None) -> set[str]:
    """Return set of all valid sub_codes from the density table."""
    return set(_load_density_lookup(density_table_path).keys())


# ---------------------------------------------------------------------------
# validate_shipment_csv
# ---------------------------------------------------------------------------

def validate_shipment_csv(filepath: str) -> dict[str, Any]:
    """Validate a shipment CSV through 7 quality checks.

    Parameters
    ----------
    filepath:
        Absolute or relative path to the CSV file to validate.

    Returns
    -------
    dict with keys:
        passed   – bool, True only when no errors were found
        errors   – list of error message strings
        warnings – list of warning message strings
        stats    – {total_rows, valid_rows, error_rows, warning_rows,
                    duplicate_ids, outlier_rows, negative_zero_rows,
                    invalid_date_rows, invalid_sku_rows, invalid_region_rows}
    """
    errors: list[str] = []
    warnings: list[str] = []

    stats: dict[str, Any] = {
        "total_rows": 0,
        "valid_rows": 0,
        "error_rows": 0,
        "warning_rows": 0,
        "duplicate_ids": 0,
        "outlier_rows": 0,
        "negative_zero_rows": 0,
        "invalid_date_rows": 0,
        "invalid_sku_rows": 0,
        "invalid_region_rows": 0,
    }

    # ------------------------------------------------------------------ #
    # Load CSV
    # ------------------------------------------------------------------ #
    try:
        df = pd.read_csv(filepath, dtype=str)
    except FileNotFoundError:
        errors.append(f"File not found: {filepath}")
        return {"passed": False, "errors": errors, "warnings": warnings, "stats": stats}
    except Exception as exc:
        errors.append(f"Could not read CSV: {exc}")
        return {"passed": False, "errors": errors, "warnings": warnings, "stats": stats}

    stats["total_rows"] = len(df)

    # Track which rows have at least one error / warning (by index set).
    error_row_indices: set[int] = set()
    warning_row_indices: set[int] = set()

    # ------------------------------------------------------------------ #
    # Step 1 — Required columns
    # ------------------------------------------------------------------ #
    missing_cols = sorted(REQUIRED_COLUMNS - set(df.columns))
    if missing_cols:
        errors.append(
            f"Step 1 — Missing required columns: {missing_cols}. "
            "Remaining validation steps skipped."
        )
        stats["error_rows"] = stats["total_rows"]
        stats["valid_rows"] = 0
        return {"passed": False, "errors": errors, "warnings": warnings, "stats": stats}

    # ------------------------------------------------------------------ #
    # Step 2 — Date format (YYYY-MM-DD)
    # ------------------------------------------------------------------ #
    parsed_dates = pd.to_datetime(df["shipment_date"], format="%Y-%m-%d", errors="coerce")
    bad_date_mask = parsed_dates.isna()
    bad_date_count = int(bad_date_mask.sum())
    if bad_date_count:
        bad_values = df.loc[bad_date_mask, "shipment_date"].unique().tolist()[:5]
        errors.append(
            f"Step 2 — {bad_date_count} row(s) have invalid shipment_date format "
            f"(expected YYYY-MM-DD). Sample bad values: {bad_values}"
        )
        error_row_indices.update(df.index[bad_date_mask].tolist())
    stats["invalid_date_rows"] = bad_date_count

    # ------------------------------------------------------------------ #
    # Step 3 — SKU code pattern (or density-table membership)
    # ------------------------------------------------------------------ #
    known_sub_codes = _load_known_sub_codes(None)

    def _sku_valid(sku: str) -> bool:
        if known_sub_codes and sku in known_sub_codes:
            return True
        return bool(_SKU_PATTERN.match(str(sku).strip()))

    sku_valid_mask = df["sku_code"].apply(lambda v: _sku_valid(str(v).strip()))
    bad_sku_count = int((~sku_valid_mask).sum())
    if bad_sku_count:
        bad_skus = df.loc[~sku_valid_mask, "sku_code"].unique().tolist()[:5]
        errors.append(
            f"Step 3 — {bad_sku_count} row(s) have invalid sku_code "
            f"(must match [A-Z]{{2,4}}-[0-9]{{4,6}} or appear in density_table). "
            f"Sample bad values: {bad_skus}"
        )
        error_row_indices.update(df.index[~sku_valid_mask].tolist())
    stats["invalid_sku_rows"] = bad_sku_count

    # ------------------------------------------------------------------ #
    # Step 4 — Duplicate shipment_id detection
    # ------------------------------------------------------------------ #
    dup_mask = df["shipment_id"].duplicated(keep=False)
    dup_count = int(dup_mask.sum())
    if dup_count:
        dup_ids = df.loc[dup_mask, "shipment_id"].unique().tolist()[:5]
        errors.append(
            f"Step 4 — {dup_count} row(s) contain duplicate shipment_id values. "
            f"Sample IDs: {dup_ids}"
        )
        error_row_indices.update(df.index[dup_mask].tolist())
    stats["duplicate_ids"] = dup_count

    # ------------------------------------------------------------------ #
    # Step 5 — Outlier detection on weight_kg (per product_family group)
    # ------------------------------------------------------------------ #
    df["_weight_kg_num"] = pd.to_numeric(df["weight_kg"], errors="coerce")
    outlier_rows: set[int] = set()

    for family, group in df.groupby("product_family", dropna=False):
        numeric = group["_weight_kg_num"].dropna()
        if len(numeric) < 4:
            # Not enough data to compute meaningful z-scores; skip.
            continue
        mean = numeric.mean()
        std = numeric.std(ddof=1)
        if std == 0:
            continue
        z_scores = (group["_weight_kg_num"] - mean).abs() / std
        outlier_idx = group.index[(z_scores > _OUTLIER_ZSCORE) & group["_weight_kg_num"].notna()]
        outlier_rows.update(outlier_idx.tolist())

    if outlier_rows:
        warnings.append(
            f"Step 5 — {len(outlier_rows)} row(s) have weight_kg more than "
            f"{_OUTLIER_ZSCORE} standard deviations from their product_family mean "
            f"(potential data entry errors)."
        )
        warning_row_indices.update(outlier_rows)
    stats["outlier_rows"] = len(outlier_rows)

    # ------------------------------------------------------------------ #
    # Step 6 — Negative / zero weight_kg
    # ------------------------------------------------------------------ #
    nonpositive_mask = df["_weight_kg_num"] <= 0
    # Also flag rows where weight could not be parsed at all (NaN from coerce)
    nonpositive_mask = nonpositive_mask | df["_weight_kg_num"].isna()
    bad_weight_count = int(nonpositive_mask.sum())
    if bad_weight_count:
        errors.append(
            f"Step 6 — {bad_weight_count} row(s) have weight_kg <= 0 or non-numeric."
        )
        error_row_indices.update(df.index[nonpositive_mask].tolist())
    stats["negative_zero_rows"] = bad_weight_count

    # ------------------------------------------------------------------ #
    # Step 7 — Region code validation (origin and destination)
    # ------------------------------------------------------------------ #
    invalid_region_rows: set[int] = set()
    for col in ("origin_region", "destination_region"):
        bad_region_mask = ~df[col].apply(lambda v: str(v).strip() in _VALID_REGIONS_ALL)
        bad_region_count = int(bad_region_mask.sum())
        if bad_region_count:
            bad_vals = df.loc[bad_region_mask, col].unique().tolist()[:5]
            errors.append(
                f"Step 7 — {bad_region_count} row(s) have an unrecognised {col} "
                f"(must be one of the 17 Korean administrative regions or a known alias). "
                f"Sample bad values: {bad_vals}"
            )
            invalid_region_rows.update(df.index[bad_region_mask].tolist())
    stats["invalid_region_rows"] = len(invalid_region_rows)
    error_row_indices.update(invalid_region_rows)

    # ------------------------------------------------------------------ #
    # Aggregate stats
    # ------------------------------------------------------------------ #
    # Drop internal helper column before returning.
    df.drop(columns=["_weight_kg_num"], inplace=True, errors="ignore")

    stats["error_rows"] = len(error_row_indices)
    stats["warning_rows"] = len(warning_row_indices - error_row_indices)
    stats["valid_rows"] = stats["total_rows"] - len(error_row_indices)

    passed = len(errors) == 0
    return {
        "passed": passed,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
    }


# ---------------------------------------------------------------------------
# convert_weight_to_volume
# ---------------------------------------------------------------------------

def convert_weight_to_volume(
    weight_kg: float,
    sub_code: str,
    density_table_path: str | None = None,
) -> float:
    """Convert a weight in kg to volume in m³ using the sub-code density lookup.

    Parameters
    ----------
    weight_kg:
        Mass of the shipment in kilograms.
    sub_code:
        Product sub-code key to look up in the density table (e.g. ``"FF-001"``).
    density_table_path:
        Optional explicit path to ``density_table.json``.
        Defaults to ``../mocks/group_A_data/density_table.json`` relative to this file.

    Returns
    -------
    float
        Volume in cubic metres (m³).  Returns ``0.0`` if the sub_code is unknown
        or ``weight_kg`` is not positive.

    Raises
    ------
    ValueError
        If ``weight_kg`` is negative (caller error, not data quality issue).
    """
    if weight_kg < 0:
        raise ValueError(f"weight_kg must be >= 0, got {weight_kg}")
    if weight_kg == 0:
        return 0.0

    lookup = _load_density_lookup(density_table_path)
    density = lookup.get(str(sub_code).strip())
    if density is None or density <= 0:
        return 0.0

    return weight_kg / density
