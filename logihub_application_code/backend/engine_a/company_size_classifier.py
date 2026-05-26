"""A-G3: Company size classifier and SLA resolver for LogiHub Group A.

Loads thresholds from ``mocks/group_C_data/company_size_thresholds.json``
(located relative to this file) and classifies companies into
"Small", "Mid", or "Large" based on annual revenue (KRW) and an optional
employee-count guardrail.

Public API
----------
classify_company(annual_revenue_krw, product_family, employee_count=None) -> str
get_sla_hours(company_size, product_family) -> str
classify_od_matrix(od_df, revenue_col, product_col) -> pd.DataFrame
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

import pandas as pd

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_THRESHOLDS_PATH = (
    Path(__file__).resolve().parent.parent
    / "mocks"
    / "group_C_data"
    / "company_size_thresholds.json"
)

_VALID_PRODUCT_FAMILIES = {
    "Fresh_Food",
    "FMCG_Packaged",
    "Pharmaceuticals",
    "Industrial_Materials",
    "Durables_Electronics",
    "Ecommerce_Misc",
}

_BILLION_KRW = 1_000_000_000        # 1 billion KRW  (1 bn KRW = 1 krw_bn)
_TRILLION_KRW = 1_000_000_000_000   # 1 trillion KRW (1 tn KRW = 1 krw_tn)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _load_thresholds() -> dict:
    """Load and cache the threshold JSON from disk."""
    if not _THRESHOLDS_PATH.exists():
        raise FileNotFoundError(
            f"company_size_thresholds.json not found at: {_THRESHOLDS_PATH}"
        )
    with _THRESHOLDS_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def _revenue_to_krw_bn(annual_revenue_krw: float) -> float:
    """Convert raw KRW amount to KRW billions for threshold comparison."""
    return annual_revenue_krw / _BILLION_KRW


def _revenue_to_krw_tn(annual_revenue_krw: float) -> float:
    """Convert raw KRW amount to KRW trillions for threshold comparison."""
    return annual_revenue_krw / _TRILLION_KRW


def _resolve_product_family(product_family: str) -> str:
    """Raise ValueError if product_family is not one of the 6 valid families."""
    if product_family not in _VALID_PRODUCT_FAMILIES:
        raise ValueError(
            f"Unknown product_family: {product_family!r}. "
            f"Must be one of: {sorted(_VALID_PRODUCT_FAMILIES)}"
        )
    return product_family


def _classify_by_revenue(annual_revenue_krw: float, family_thresholds: dict) -> str:
    """Return 'Small', 'Mid', or 'Large' based purely on revenue thresholds.

    The JSON stores thresholds as ``krw_bn_*`` (billions) and ``krw_tn_*``
    (trillions).  This function normalises both to raw KRW for comparison.
    """
    small_t = family_thresholds["small"]
    large_t = family_thresholds["large"]

    # --- Determine large floor in raw KRW ---
    if "krw_tn_min" in large_t:
        large_floor = large_t["krw_tn_min"] * _TRILLION_KRW
    elif "krw_bn_min" in large_t:
        large_floor = large_t["krw_bn_min"] * _BILLION_KRW
    else:
        large_floor = float("inf")

    # --- Determine small ceiling in raw KRW ---
    if "krw_bn_max" in small_t:
        small_ceil = small_t["krw_bn_max"] * _BILLION_KRW
    elif "krw_tn_max" in small_t:
        small_ceil = small_t["krw_tn_max"] * _TRILLION_KRW
    else:
        small_ceil = 0.0

    if annual_revenue_krw >= large_floor:
        return "Large"
    if annual_revenue_krw < small_ceil:
        return "Small"
    return "Mid"


def _employee_guardrail(
    revenue_size: str,
    employee_count: int,
    family_thresholds: dict,
) -> str:
    """Apply employee-count guardrail to upgrade/downgrade the revenue-based result.

    The guardrail only promotes Small → Mid or demotes Large → Mid when the
    employee count strongly contradicts the revenue classification.  It never
    overrides a "Large" revenue determination downward past "Mid", and never
    overrides a "Small" revenue determination upward past "Mid".
    """
    small_t = family_thresholds["small"]
    large_t = family_thresholds["large"]

    emp_small_max = small_t.get("employee_max", 0)
    emp_large_min = large_t.get("employee_min", float("inf"))

    # If revenue says Small but employee count is above the large-floor: → Mid
    if revenue_size == "Small" and employee_count >= emp_large_min:
        return "Mid"

    # If revenue says Large but employee count is below the small ceiling: → Mid
    if revenue_size == "Large" and employee_count < emp_small_max:
        return "Mid"

    # Otherwise, revenue-based result stands.
    return revenue_size


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def classify_company(
    annual_revenue_krw: float,
    product_family: str,
    employee_count: Optional[int] = None,
) -> str:
    """Classify a company into 'Small', 'Mid', or 'Large'.

    Parameters
    ----------
    annual_revenue_krw:
        Annual revenue expressed in raw Korean Won (KRW), e.g. 80_000_000_000
        for 80 billion KRW.
    product_family:
        One of the six LogiHub product families (case-sensitive).
    employee_count:
        Optional.  When provided, used as a secondary guardrail — it can
        moderate an extreme revenue-based result by one tier at most.

    Returns
    -------
    "Small", "Mid", or "Large"

    Raises
    ------
    ValueError
        If ``product_family`` is not one of the 6 valid families.
    FileNotFoundError
        If ``company_size_thresholds.json`` cannot be found.
    """
    _resolve_product_family(product_family)
    data = _load_thresholds()
    family_thresholds = data["thresholds"][product_family]

    size = _classify_by_revenue(annual_revenue_krw, family_thresholds)

    if employee_count is not None and employee_count > 0:
        size = _employee_guardrail(size, employee_count, family_thresholds)

    return size


def get_sla_hours(company_size: str, product_family: str) -> str:
    """Return the SLA time string for a company size and product family.

    Parameters
    ----------
    company_size:
        "Small", "Mid", or "Large" (as returned by ``classify_company``).
    product_family:
        One of the six LogiHub product families.

    Returns
    -------
    str
        SLA string such as ``"24h"``, ``"12h"``, ``"6h"``, etc.

    Raises
    ------
    ValueError
        If ``company_size`` is not one of the three valid tiers, or
        ``product_family`` is not one of the six valid families.
    """
    _resolve_product_family(product_family)

    size_lower = company_size.lower()
    if size_lower not in {"small", "mid", "large"}:
        raise ValueError(
            f"Unknown company_size: {company_size!r}. Must be 'Small', 'Mid', or 'Large'."
        )

    data = _load_thresholds()
    sla_block = data["sla_by_size"]

    family_sla = sla_block.get(product_family)
    if not family_sla:
        raise ValueError(
            f"No SLA entry found for product_family: {product_family!r}"
        )

    return family_sla[size_lower]


def classify_od_matrix(
    od_df: pd.DataFrame,
    revenue_col: str = "annual_revenue_krw",
    product_col: str = "product_family",
) -> pd.DataFrame:
    """Add a ``company_size`` column to an O/D-matrix style DataFrame.

    Parameters
    ----------
    od_df:
        DataFrame containing at least ``revenue_col`` and ``product_col``.
        An optional ``employee_count`` column is used as a guardrail if present.
    revenue_col:
        Column name for annual revenue in raw KRW.
    product_col:
        Column name for the product family string.

    Returns
    -------
    pd.DataFrame
        A copy of ``od_df`` with an added ``company_size`` column.
        Rows where classification fails (unknown product family, non-numeric
        revenue, etc.) receive the value ``"Unknown"``.
    """
    result = od_df.copy()
    has_employees = "employee_count" in result.columns

    def _row_classify(row: pd.Series) -> str:
        try:
            revenue = float(row[revenue_col])
            family = str(row[product_col])
            emp = int(row["employee_count"]) if has_employees and pd.notna(row.get("employee_count")) else None
            return classify_company(revenue, family, emp)
        except Exception:
            return "Unknown"

    result["company_size"] = result.apply(_row_classify, axis=1)
    return result
