import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from engine_inventory import DemandRecord, InventoryConfig, InventoryScenario, SyntheticDemandSpec


def config_payload(**overrides):
    return dict(hub_id="HUB_1", sku_id="SKU_1", cycle_length=2, max_inventory=10, **overrides)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("lead_time_periods", 1), ("lead_time_periods", False),
        ("cycle_length", 0), ("cycle_length", True), ("cycle_length", 2.5),
        ("max_inventory", 0), ("initial_inventory", -1), ("initial_inventory", 11),
        ("holding_cost_per_unit_period", -1), ("lost_sales_penalty_per_unit", -1),
        ("max_inventory", float("inf")), ("initial_inventory", float("nan")),
        ("holding_cost_per_unit_period", "1.0"),
        ("lost_sales_penalty_per_unit", True), ("hub_id", "   "),
        ("mode", "backlogging"), ("period_unit", "month"), ("unknown", 1),
    ],
)
def test_invalid_config_is_rejected(field, value):
    payload = config_payload()
    payload[field] = value
    with pytest.raises(ValidationError):
        InventoryConfig(**payload)


@pytest.mark.parametrize("demand", [-1, True, "4", float("nan"), float("inf")])
def test_invalid_demand_is_rejected(demand):
    with pytest.raises(ValidationError):
        DemandRecord(date=date(2023, 1, 1), demand_qty=demand)


@pytest.mark.parametrize("day_offsets", [[0, 0], [1, 0], [0, 2]])
def test_duplicate_reversed_or_missing_dates_are_rejected(day_offsets):
    with pytest.raises(ValidationError, match="consecutive"):
        InventoryScenario(
            config=InventoryConfig(**config_payload()),
            demand=tuple(
                DemandRecord(date=date(2023, 1, 1) + timedelta(days=day), demand_qty=1)
                for day in day_offsets
            ),
        )


def test_scenario_requires_demand_and_rejects_unlabelled_real_data():
    config = InventoryConfig(**config_payload())
    with pytest.raises(ValidationError):
        InventoryScenario(config=config, demand=())
    with pytest.raises(ValidationError):
        InventoryScenario(
            source="actual", config=config,
            demand=(DemandRecord(date=date(2023, 1, 1), demand_qty=1),),
        )


@pytest.mark.parametrize(
    "spec_overrides",
    [{"demand_pattern": (1,)}, {"cycles": 2}, {"start_date": date(2023, 2, 1)}],
)
def test_inconsistent_generation_metadata_is_rejected(spec_overrides):
    spec = dict(demand_pattern=(1, 1), cycles=1)
    spec.update(spec_overrides)
    with pytest.raises(ValidationError):
        InventoryScenario(
            config=InventoryConfig(**config_payload()),
            demand=(DemandRecord(date=date(2023, 1, 1), demand_qty=1),
                    DemandRecord(date=date(2023, 1, 2), demand_qty=1)),
            generation=SyntheticDemandSpec(**spec),
        )


def test_published_json_contract_accepts_example_and_rejects_unsupported_inputs():
    root = Path(__file__).resolve().parents[3]
    schema = json.loads((root / "inventory_contract.schema.json").read_text(encoding="utf-8"))
    example = json.loads(
        (Path(__file__).resolve().parents[1] / "engine_inventory" / "examples"
         / "synthetic_scenario.json").read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    validator.validate(example)
    InventoryScenario.model_validate(example)

    example["config"]["lead_time_periods"] = 2
    assert list(validator.iter_errors(example))
    example["config"]["lead_time_periods"] = 0
    example["demand"][0]["demand_qty"] = -1
    assert list(validator.iter_errors(example))
