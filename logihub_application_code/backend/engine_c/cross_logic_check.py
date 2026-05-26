"""
Engine C — Cross-Logic Consistency Checker
==========================================
Detects logical contradictions in LogiHub output data across 15 rules.

Usage:
    from engine_c.cross_logic_check import run_cross_logic_check
    result = run_cross_logic_check()   # uses default mock paths
    result = run_cross_logic_check(data_dir="/path/to/data")
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _this_dir() -> Path:
    return Path(__file__).resolve().parent


def _default_c_dir() -> Path:
    return _this_dir().parent / "mocks" / "group_C_data"


def _default_b_dir() -> Path:
    return _this_dir().parent / "mocks" / "group_B_data"


def _load_csv(path: Path) -> list[dict[str, str]]:
    """Return list of row dicts; empty list if file missing."""
    if not path.is_file():
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _load_json(path: Path) -> Any:
    """Return parsed JSON or None if file missing."""
    if not path.is_file():
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _violation(rule_id: str, severity: str, message: str, affected: str) -> dict:
    return {"rule_id": rule_id, "severity": severity, "message": message, "affected": affected}


def _warning(rule_id: str, severity: str, message: str, affected: str) -> dict:
    return {"rule_id": rule_id, "severity": severity, "message": message, "affected": affected}


# ---------------------------------------------------------------------------
# Rule implementations
# ---------------------------------------------------------------------------

def _check_r01(hub_roles: list[dict], utilization: list[dict]) -> list[dict]:
    """R01 [HIGH]: Hub with utilization > 95% in any month AND role == 'reserve' or 'Central'."""
    issues = []
    if not hub_roles or not utilization:
        return issues
    role_map = {row["hub_id"].strip(): row["role"].strip() for row in hub_roles}
    seen = set()
    for row in utilization:
        hub_id = row.get("hub_id", "").strip()
        try:
            util = float(row.get("utilization_pct", 0))
        except (ValueError, TypeError):
            continue
        role = role_map.get(hub_id, "")
        if util > 95 and role.lower() in ("reserve", "central"):
            key = hub_id
            if key not in seen:
                seen.add(key)
                issues.append(_violation(
                    "R01", "HIGH",
                    f"Hub '{hub_id}' has utilization {util}% (>95%) but is assigned role '{role}' "
                    f"(buffer/central role) — overloaded hub in buffer role.",
                    hub_id,
                ))
    return issues


def _check_r02(hub_roles: list[dict], utilization: list[dict], capacity_gap: list[dict]) -> list[dict]:
    """R02 [HIGH]: Hub with utilization > 100% in any month AND no recommended_action in capacity_gap."""
    issues = []
    if not utilization:
        return issues
    gap_hubs = {row.get("hub_id", "").strip() for row in capacity_gap if row.get("recommended_action", "").strip()}
    seen = set()
    for row in utilization:
        hub_id = row.get("hub_id", "").strip()
        try:
            util = float(row.get("utilization_pct", 0))
        except (ValueError, TypeError):
            continue
        if util > 100 and hub_id not in gap_hubs:
            if hub_id not in seen:
                seen.add(hub_id)
                issues.append(_violation(
                    "R02", "HIGH",
                    f"Hub '{hub_id}' has utilization {util}% (>100%) but has no recommended_action "
                    f"in the capacity gap file — missing overflow plan.",
                    hub_id,
                ))
    return issues


def _check_r03(scenario_comparison: list[dict]) -> list[dict]:
    """R03 [HIGH]: BCR < 1.5 but bcr_decision != 'Reconsider'."""
    issues = []
    if not scenario_comparison:
        return issues
    for row in scenario_comparison:
        sid = row.get("scenario_id", "").strip()
        bcr_str = row.get("bcr", "")
        decision = row.get("bcr_decision", "").strip()
        if bcr_str == "":
            continue
        try:
            bcr = float(bcr_str)
        except (ValueError, TypeError):
            continue
        if decision.lower() == "baseline":
            continue  # S0 baseline is exempt from BCR decision rules
        if bcr < 1.5 and decision.lower() != "reconsider":
            issues.append(_violation(
                "R03", "HIGH",
                f"Scenario '{sid}' has BCR={bcr:.2f} (<1.5) but bcr_decision='{decision}' instead of 'Reconsider'.",
                sid,
            ))
    return issues


def _check_r04(scenario_comparison: list[dict]) -> list[dict]:
    """R04 [HIGH]: Total capex > annual_saving (BCR < 1.0) → negative ROI."""
    issues = []
    if not scenario_comparison:
        return issues
    for row in scenario_comparison:
        sid = row.get("scenario_id", "").strip()
        capex_str = row.get("total_capex", row.get("required_capex_usd", ""))
        savings_str = row.get("annual_saving", row.get("annual_savings_usd", ""))
        if capex_str == "" or savings_str == "":
            continue
        try:
            capex = float(capex_str)
            savings = float(savings_str)
        except (ValueError, TypeError):
            continue
        if capex > savings:
            ratio = savings / capex if capex else 0
            issues.append(_violation(
                "R04", "HIGH",
                f"Scenario '{sid}': total_capex={capex:,.0f} > annual_saving={savings:,.0f} "
                f"(effective BCR={ratio:.2f} < 1.0) — negative ROI scenario.",
                sid,
            ))
    return issues


def _check_r05(hub_roles: list[dict]) -> list[dict]:
    """R05 [MEDIUM]: Hub role 'Secure' but dominant_product_family not in pharma/durables."""
    issues = []
    valid_families = {"pharmaceuticals", "durables_electronics"}
    for row in hub_roles:
        hub_id = row.get("hub_id", "").strip()
        role = row.get("role", "").strip()
        product = row.get("dominant_product_family", "").strip()
        if role.lower() == "secure" and product.lower() not in valid_families:
            issues.append(_violation(
                "R05", "MEDIUM",
                f"Hub '{hub_id}' is assigned role 'Secure' but dominant product family is "
                f"'{product}' — expected Pharmaceuticals or Durables_Electronics.",
                hub_id,
            ))
    return issues


def _check_r06(hub_roles: list[dict]) -> list[dict]:
    """R06 [MEDIUM]: Hub role 'Bulky' but dominant_product_family not in Industrial_Materials."""
    issues = []
    valid_families = {"industrial_materials"}
    for row in hub_roles:
        hub_id = row.get("hub_id", "").strip()
        role = row.get("role", "").strip()
        product = row.get("dominant_product_family", "").strip()
        if role.lower() == "bulky" and product.lower() not in valid_families:
            issues.append(_violation(
                "R06", "MEDIUM",
                f"Hub '{hub_id}' is assigned role 'Bulky' but dominant product family is "
                f"'{product}' — expected Industrial_Materials.",
                hub_id,
            ))
    return issues


def _check_r07(playbook: list[dict]) -> list[dict]:
    """R07 [MEDIUM]: Seasonal event with seasonal_index > 1.1 AND len(recommended_actions) < 3."""
    issues = []
    if not playbook:
        return issues
    for event in playbook:
        eid = event.get("event_id", "?")
        name = event.get("event_name", eid)
        si_raw = event.get("seasonal_index", {})
        actions = event.get("recommended_actions", [])
        # seasonal_index can be a dict; get max value
        if isinstance(si_raw, dict):
            values = [v for v in si_raw.values() if isinstance(v, (int, float))]
            max_si = max(values) if values else 0.0
        elif isinstance(si_raw, (int, float)):
            max_si = float(si_raw)
        else:
            max_si = 0.0
        if max_si > 1.1 and len(actions) < 3:
            issues.append(_violation(
                "R07", "MEDIUM",
                f"Event '{name}' has seasonal_index={max_si:.2f} (>1.1) but only "
                f"{len(actions)} recommended action(s) — underprepared event (need ≥3).",
                eid,
            ))
    return issues


def _check_r08(playbook: list[dict]) -> list[dict]:
    """R08 [MEDIUM]: service_continuity_flag=true event with seasonal_index > 1.05."""
    issues = []
    if not playbook:
        return issues
    for event in playbook:
        eid = event.get("event_id", "?")
        name = event.get("event_name", eid)
        if not event.get("service_continuity_flag", False):
            continue
        si_raw = event.get("seasonal_index", {})
        if isinstance(si_raw, dict):
            values = [v for v in si_raw.values() if isinstance(v, (int, float))]
            max_si = max(values) if values else 0.0
        elif isinstance(si_raw, (int, float)):
            max_si = float(si_raw)
        else:
            max_si = 0.0
        if max_si > 1.05:
            issues.append(_violation(
                "R08", "MEDIUM",
                f"Event '{name}' has service_continuity_flag=true but seasonal_index={max_si:.2f} (>1.05) "
                f"— flag conflict: continuity events should not have high demand multipliers.",
                eid,
            ))
    return issues


def _check_r09(playbook: list[dict]) -> list[dict]:
    """R09 [MEDIUM]: Two events sharing same month with combined seasonal_index > 1.25 on same hub."""
    issues = []
    if not playbook:
        return issues
    # Build: (month, hub) -> list of (event_id, max_si)
    from collections import defaultdict
    month_hub_events: dict = defaultdict(list)
    for event in playbook:
        eid = event.get("event_id", "?")
        months = event.get("months", [])
        hubs = event.get("affected_hubs", [])
        si_raw = event.get("seasonal_index", {})
        if isinstance(si_raw, dict):
            values = [v for v in si_raw.values() if isinstance(v, (int, float))]
            max_si = max(values) if values else 0.0
        elif isinstance(si_raw, (int, float)):
            max_si = float(si_raw)
        else:
            max_si = 0.0
        for month in months:
            for hub in hubs:
                month_hub_events[(month, hub)].append((eid, max_si))
    seen = set()
    for (month, hub), events in month_hub_events.items():
        if len(events) < 2:
            continue
        total_si = sum(si for _, si in events)
        if total_si > 1.25:
            key = (month, hub)
            if key not in seen:
                seen.add(key)
                event_ids = [e for e, _ in events]
                issues.append(_violation(
                    "R09", "MEDIUM",
                    f"Hub '{hub}' in month '{month}' has {len(events)} overlapping events "
                    f"(combined seasonal_index={total_si:.2f} > 1.25) with no joint plan: {event_ids}.",
                    f"{hub}/{month}",
                ))
    return issues


def _check_r10(thresholds: dict) -> list[dict]:
    """R10 [MEDIUM]: Company size 'Large' Pharmaceuticals with SLA > 4h."""
    issues = []
    if not thresholds:
        return issues
    sla_by_size = thresholds.get("sla_by_size", {})
    pharma_sla = sla_by_size.get("Pharmaceuticals", {})
    large_sla = pharma_sla.get("large", "")
    if not large_sla:
        return issues
    # Parse SLA string like "4h" or "24h"
    try:
        sla_hours = int(large_sla.replace("h", "").strip())
    except (ValueError, TypeError):
        return issues
    if sla_hours > 4:
        issues.append(_violation(
            "R10", "MEDIUM",
            f"Company size 'Large' for Pharmaceuticals has SLA={large_sla} which exceeds 4h threshold "
            f"— SLA breach risk for regulated pharmaceutical shipments.",
            "Pharmaceuticals/Large",
        ))
    return issues


def _check_r11(scenario_comparison: list[dict]) -> list[dict]:
    """R11 [MEDIUM]: Recommended scenario (S3) service_level_pct < 88."""
    issues = []
    if not scenario_comparison:
        return issues
    for row in scenario_comparison:
        sid = row.get("scenario_id", "").strip()
        if sid != "S3":
            continue
        sl_str = row.get("service_level_pct", "")
        if sl_str == "":
            continue
        try:
            sl = float(sl_str)
        except (ValueError, TypeError):
            continue
        if sl < 88:
            issues.append(_violation(
                "R11", "MEDIUM",
                f"Recommended scenario '{sid}' has service_level_pct={sl:.1f}% which is below "
                f"the 88% threshold — service level below acceptable standard.",
                sid,
            ))
    return issues


def _check_r12(hub_roles: list[dict]) -> list[dict]:
    """R12 [LOW]: Hub capacity_tons > 0 but annual_volume_tons > capacity_tons * 0.95."""
    issues = []
    for row in hub_roles:
        hub_id = row.get("hub_id", "").strip()
        try:
            capacity = float(row.get("capacity_tons", 0))
            volume = float(row.get("annual_volume_tons", 0))
        except (ValueError, TypeError):
            continue
        if capacity > 0 and volume > capacity * 0.95:
            pct = (volume / capacity) * 100
            issues.append(_warning(
                "R12", "LOW",
                f"Hub '{hub_id}' annual_volume={volume:,.0f}t is {pct:.1f}% of capacity={capacity:,.0f}t "
                f"(exceeds 95% threshold) — near-capacity warning.",
                hub_id,
            ))
    return issues


def _check_r13(playbook: list[dict], hub_roles: list[dict]) -> list[dict]:
    """R13 [LOW]: Seasonal event referencing a hub_id not in hub_role_assignment."""
    issues = []
    if not playbook or not hub_roles:
        return issues
    valid_hubs = {row["hub_id"].strip() for row in hub_roles}
    for event in playbook:
        eid = event.get("event_id", "?")
        name = event.get("event_name", eid)
        for hub in event.get("affected_hubs", []):
            if hub.strip() not in valid_hubs:
                issues.append(_warning(
                    "R13", "LOW",
                    f"Event '{name}' references hub '{hub}' which does not appear in "
                    f"hub_role_assignment — stale hub reference.",
                    f"{eid}/{hub}",
                ))
    return issues


def _check_r14(scenario_comparison: list[dict]) -> list[dict]:
    """R14 [LOW]: Any scenario with BCR > 10.0 — suspiciously high BCR."""
    issues = []
    if not scenario_comparison:
        return issues
    for row in scenario_comparison:
        sid = row.get("scenario_id", "").strip()
        bcr_str = row.get("bcr", "")
        if bcr_str == "":
            continue
        try:
            bcr = float(bcr_str)
        except (ValueError, TypeError):
            continue
        if bcr > 10.0:
            issues.append(_warning(
                "R14", "LOW",
                f"Scenario '{sid}' has BCR={bcr:.2f} which exceeds 10.0 — "
                f"BCR suspiciously high, likely capex underestimated.",
                sid,
            ))
    return issues


def _check_r15(playbook: list[dict]) -> list[dict]:
    """R15 [LOW]: Seasonal playbook has no event covering Pharmaceuticals or Industrial_Materials."""
    issues = []
    if not playbook:
        # Can't check if data unavailable
        return issues
    target_families = {"pharmaceuticals", "industrial_materials"}
    covered = set()
    for event in playbook:
        for pf in event.get("affected_product_families", []):
            covered.add(pf.lower())
    missing = target_families - covered
    if missing:
        missing_readable = [m.title().replace("_", " ") for m in missing]
        issues.append(_warning(
            "R15", "LOW",
            f"Seasonal playbook has no event covering: {', '.join(missing_readable)} "
            f"— missing continuity plan for critical product families.",
            ", ".join(missing_readable),
        ))
    return issues


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_cross_logic_check(data_dir: str = None) -> dict:
    """
    Run 15 cross-logic consistency rules on LogiHub output data.

    Parameters
    ----------
    data_dir : str, optional
        Base directory that contains the data files.  When *None* the module
        looks for group_C_data and group_B_data under
        ``logihub_application_code/backend/mocks/`` relative to this file.

    Returns
    -------
    dict with keys:
        passed      : bool
        violations  : list of dicts (severity HIGH/MEDIUM)
        warnings    : list of dicts (severity LOW)
        summary     : {"total_rules": 15, "violations": int, "warnings": int}
    """
    if data_dir is not None:
        base = Path(data_dir)
        c_dir = base
        b_dir = base
    else:
        c_dir = _default_c_dir()
        b_dir = _default_b_dir()

    # ------------------------------------------------------------------
    # Load data files (gracefully skip if missing)
    # ------------------------------------------------------------------
    hub_roles = _load_csv(c_dir / "hub_role_assignment.csv")
    utilization = _load_csv(b_dir / "utilization_by_hub_month.csv")
    scenario_comparison = _load_csv(b_dir / "scenario_comparison.csv")
    playbook = _load_json(c_dir / "seasonal_playbook.json") or []
    thresholds = _load_json(c_dir / "company_size_thresholds.json") or {}
    network_risk = _load_csv(c_dir / "network_risk_report.csv")
    capacity_gap = _load_csv(b_dir / "capacity_gap_by_peak_period.csv")

    # ------------------------------------------------------------------
    # Run all 15 rules
    # ------------------------------------------------------------------
    all_violations: list[dict] = []
    all_warnings: list[dict] = []

    def _add(results: list[dict]) -> None:
        for item in results:
            if item["severity"] == "LOW":
                all_warnings.append(item)
            else:
                all_violations.append(item)

    _add(_check_r01(hub_roles, utilization))
    _add(_check_r02(hub_roles, utilization, capacity_gap))
    _add(_check_r03(scenario_comparison))
    _add(_check_r04(scenario_comparison))
    _add(_check_r05(hub_roles))
    _add(_check_r06(hub_roles))
    _add(_check_r07(playbook))
    _add(_check_r08(playbook))
    _add(_check_r09(playbook))
    _add(_check_r10(thresholds))
    _add(_check_r11(scenario_comparison))
    _add(_check_r12(hub_roles))
    _add(_check_r13(playbook, hub_roles))
    _add(_check_r14(scenario_comparison))
    _add(_check_r15(playbook))

    return {
        "passed": len(all_violations) == 0,
        "violations": all_violations,
        "warnings": all_warnings,
        "summary": {
            "total_rules": 15,
            "violations": len(all_violations),
            "warnings": len(all_warnings),
        },
    }


# ---------------------------------------------------------------------------
# CLI helper (registered in cli.py)
# ---------------------------------------------------------------------------

def cmd_cross_logic_check(args) -> int:
    """Entry point for the 'cross-check' CLI sub-command."""
    data_dir = getattr(args, "data_dir", None) or None
    result = run_cross_logic_check(data_dir=data_dir)

    summary = result["summary"]
    passed = result["passed"]
    status = "[PASS]" if passed else "[FAIL]"

    print(f"\n{status} Cross-Logic Check — {summary['total_rules']} rules evaluated")
    print(f"  Violations : {summary['violations']}")
    print(f"  Warnings   : {summary['warnings']}")

    if result["violations"]:
        print("\n--- VIOLATIONS ---")
        for v in result["violations"]:
            print(f"  [{v['severity']}] {v['rule_id']} | {v['affected']}")
            print(f"       {v['message']}")

    if result["warnings"]:
        print("\n--- WARNINGS ---")
        for w in result["warnings"]:
            print(f"  [{w['severity']}] {w['rule_id']} | {w['affected']}")
            print(f"       {w['message']}")

    if passed and not result["warnings"]:
        print("\n  All rules passed with no warnings.")

    print()
    return 0 if passed else 1
