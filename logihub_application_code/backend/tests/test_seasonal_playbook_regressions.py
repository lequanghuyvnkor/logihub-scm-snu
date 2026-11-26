"""Contract and calendar regressions for the seasonal playbook pipeline."""
import json
from pathlib import Path

import pandas as pd
import pytest
from jsonschema import Draft7Validator

from seasonal_playbook_generator import (
    _detect_peaks,
    _generate_event_name,
    _group_into_windows,
    _load_external_config,
    build_seasonal_playbook,
)


SCHEMA_PATH = Path(__file__).resolve().parents[3] / "engine_contract.schema.json"
CONTRACT = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
EVENT_VALIDATOR = Draft7Validator({
    "$ref": "#/definitions/seasonalEvent",
    "definitions": CONTRACT["definitions"],
})


def demand_frame(months, family="FMCG_Packaged", seasonal_index=1.4):
    return pd.DataFrame([
        {"region": "Seoul", "product_family": family, "month": month,
         "seasonal_index": seasonal_index}
        for month in months
    ])


@pytest.mark.parametrize("month,expected", [
    (1, "2025-01"),
    (12, "2025-12"),
    (2.0, "2025-02"),
    ("03", "2025-03"),
    (" 4 ", "2025-04"),
    ("5.0", "2025-05"),
    ("2023-11", "2023-11"),
])
def test_detect_peaks_normalizes_months_without_mutating_input(month, expected):
    frame = demand_frame([month])
    original = frame.copy(deep=True)
    peaks = _detect_peaks(frame, 1.2, reference_year=2025)
    assert peaks["month"].tolist() == [expected]
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize("month", [
    0, 13, -1, 1.5, None, float("nan"), True,
    "2023-13", "2023-00", "0000-01", "not-a-month",
])
def test_invalid_months_raise_clear_errors(month):
    with pytest.raises(ValueError, match="Invalid month"):
        _detect_peaks(demand_frame([month]), 1.2)


@pytest.mark.parametrize("year", [0, 10000, True, "2023"])
def test_invalid_reference_year_is_rejected(year):
    with pytest.raises(ValueError, match="reference_year"):
        _detect_peaks(demand_frame([1]), 1.2, reference_year=year)


def test_numbered_and_dated_rows_for_the_same_month_are_aggregated():
    frame = demand_frame([2, "2023-02"])
    frame["seasonal_index"] = [1.1, 1.5]
    peaks = _detect_peaks(frame, 1.2)
    assert peaks["month"].tolist() == ["2023-02"]
    assert peaks["mean_index"].tolist() == pytest.approx([1.3])


@pytest.mark.parametrize("months,expected", [
    (["2024-01", "2023-12"], [["2023-12", "2024-01"]]),
    (["2023-02", "2024-03"], [["2023-02"], ["2024-03"]]),
])
def test_windows_use_calendar_adjacency_across_years(months, expected):
    windows = _group_into_windows(_detect_peaks(demand_frame(months), 1.2))
    assert [window["months"] for window in windows] == expected


def test_year_boundary_name_preserves_chronological_month_order():
    assert _generate_event_name(["2024-01", "2023-12"], "FMCG_Packaged") == (
        "M12-M01_FMCG_Packaged_peak_window"
    )


@pytest.mark.parametrize("gap_month", [2, "2025-02"])
def test_numbered_demand_joins_capacity_gap_months(tmp_path, gap_month):
    demand = tmp_path / "demand.csv"
    gap = tmp_path / "gap.csv"
    demand_frame([2, 3]).to_csv(demand, index=False)
    pd.DataFrame([
        {"peak_month": gap_month, "hub_id": "H_FEB", "capacity_gap": 7,
         "recommended_action": "Add overflow"},
        {"peak_month": 4, "hub_id": "H_APR", "capacity_gap": 9,
         "recommended_action": "Add April space"},
    ]).to_csv(gap, index=False)

    events = build_seasonal_playbook(
        demand, capacity_gap_csv=gap, min_events=1, reference_year=2025,
    )
    assert len(events) == 1
    event = events[0]
    assert event["months"] == ["2025-02", "2025-03"]
    assert event["affected_hubs"] == ["H_FEB"]
    assert "Add overflow at H_FEB (gap ≈ 7 tons)" in event["recommended_actions"]
    assert not any("April" in action for action in event["recommended_actions"])
    EVENT_VALIDATOR.validate(event)


def test_fallback_events_keep_the_reference_year(tmp_path):
    demand = tmp_path / "demand.csv"
    demand_frame([7], seasonal_index=0.8).to_csv(demand, index=False)
    events = build_seasonal_playbook(demand, min_events=1, reference_year=2026)
    assert len(events) == 1
    assert events[0]["months"] == ["2026-07"]
    EVENT_VALIDATOR.validate(events[0])


def test_catalog_and_generated_events_follow_the_real_product_family_contract(tmp_path):
    families = set(CONTRACT["definitions"]["productFamily"]["enum"])
    profiles, _, _ = _load_external_config()
    assert set(profiles) == families
    demand = tmp_path / "demand.csv"
    pd.concat([demand_frame([2], family=family) for family in sorted(families)]).to_csv(
        demand, index=False,
    )
    events = build_seasonal_playbook(demand, min_events=1)
    assert {event["affected_product_families"][0] for event in events} == families
    for event in events:
        EVENT_VALIDATOR.validate(event)
