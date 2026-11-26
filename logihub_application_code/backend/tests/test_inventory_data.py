import random
from datetime import date

import pytest

from engine_inventory import (
    InventoryConfig, SyntheticDemandSpec, generate_synthetic_scenario,
    load_scenario, save_scenario,
)


def make_config():
    return InventoryConfig(hub_id="HUB_1", sku_id="SKU_1", cycle_length=3, max_inventory=20)


def test_seed_reproduces_data_without_changing_global_rng():
    spec = SyntheticDemandSpec(demand_pattern=(9, 0, 6), cycles=10, seed=42)
    global_state = random.getstate()
    first = generate_synthetic_scenario(make_config(), spec)
    second = generate_synthetic_scenario(make_config(), spec)
    different = generate_synthetic_scenario(
        make_config(), SyntheticDemandSpec(demand_pattern=(9, 0, 6), cycles=10, seed=43)
    )
    assert first == second
    assert first.demand != different.demand
    assert random.getstate() == global_state
    assert len(first.demand) == 30
    assert all(record.demand_qty >= 0 for record in first.demand)
    # Every phase draws from its own declared support, including clipping at zero.
    for index, record in enumerate(first.demand):
        base = spec.demand_pattern[index % 3]
        assert max(0, base - 1) <= record.demand_qty <= base + 1


def test_zero_noise_repeats_the_declared_cycle():
    scenario = generate_synthetic_scenario(
        make_config(),
        SyntheticDemandSpec(demand_pattern=(9, 0, 6), cycles=2, noise_half_width=0),
    )
    assert [row.demand_qty for row in scenario.demand] == [9, 0, 6, 9, 0, 6]
    assert scenario.demand[0].date == date(2023, 1, 1)
    assert scenario.demand[-1].date == date(2023, 1, 6)


def test_generation_rejects_wrong_cycle_and_unrepresentable_dates():
    with pytest.raises(ValueError, match="cycle_length"):
        generate_synthetic_scenario(make_config(), SyntheticDemandSpec(demand_pattern=(1, 2)))
    with pytest.raises(ValueError, match="date range"):
        generate_synthetic_scenario(
            make_config(),
            SyntheticDemandSpec(demand_pattern=(1, 2, 3), start_date=date.max),
        )


def test_json_scenario_round_trip_and_utf8_bom(tmp_path):
    scenario = generate_synthetic_scenario(
        make_config(), SyntheticDemandSpec(demand_pattern=(9, 0, 6), cycles=2)
    )
    target = tmp_path / "nested" / "scenario.json"
    save_scenario(scenario, target)
    assert load_scenario(target) == scenario
    target.write_text(target.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert load_scenario(target) == scenario
