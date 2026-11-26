import csv
import json
from datetime import date

import pytest
from pydantic import ValidationError

from engine_inventory import DemandRecord, FixedBaseStockPolicy, HQLPolicy, InventoryConfig, InventoryScenario
from engine_inventory.experiments import (
    ComparisonSettings, run_comparison, run_policy, save_comparison,
)


@pytest.fixture
def zero_scenario():
    return InventoryScenario(
        config=InventoryConfig(hub_id="H1", sku_id="S1", cycle_length=1,
                               max_inventory=2, mode="episodic"),
        demand=(DemandRecord(date=date(2023, 1, 1), demand_qty=0),
                DemandRecord(date=date(2023, 1, 2), demand_qty=0)),
    )


@pytest.mark.parametrize("overrides", [
    {"seeds": (1, 1)}, {"seeds": (1000003,)}, {"cycles": 0}, {"action_count": 1},
    {"modes": ()}, {"confidence_modes": ("paper", "paper")},
    {"practical_scale": 0}, {"seeds": (True,)},
])
def test_invalid_comparison_settings_are_rejected(overrides):
    with pytest.raises(ValidationError):
        ComparisonSettings(**overrides)


def test_paired_experiment_uses_same_test_demands_and_separate_training(tmp_path):
    settings = ComparisonSettings(
        seeds=(0, 1), cycles=4, training_cycles=3, demand_pattern=(1, 3),
        noise_half_width=0, max_inventory=4, action_count=5, checkpoint_interval=3,
    )
    result = run_comparison(settings)
    assert len(result["runs"]) == 20
    assert len(result["summary"]) == 10
    assert all(row["cyclic_levels"] == [1, 3] for row in result["fitted_baselines"])
    for mode in settings.modes:
        for seed in settings.seeds:
            group = [row for row in result["runs"] if row["mode"] == mode and row["seed"] == seed]
            assert {row["demand_qty"] for row in group} == {16}
            assert all(row["periods"] == 8 for row in group)
            assert all(row["curves"][-1]["period"] == 8 for row in group)
            zero = next(row for row in group if row["policy"] == "no_replenishment")
            assert zero["total_cost"] == 16
            assert zero["fill_rate"] == 0
            assert next(row for row in group if row["policy"] == "cyclic_training_quantile")["information"] == "independent_full_demand_training"
    save_comparison(result, tmp_path)
    saved = json.loads((tmp_path / "comparison.json").read_text(encoding="utf-8"))
    assert saved["settings"]["training_seed"] not in saved["settings"]["seeds"]
    assert len(list(csv.DictReader((tmp_path / "summary.csv").open(encoding="utf-8")))) == 10
    assert all(row["sd_total_cost"] == 0 for row in result["summary"])


def test_fitted_baselines_do_not_change_when_test_seed_changes():
    kwargs = dict(cycles=2, training_cycles=2, demand_pattern=(1, 3), max_inventory=4,
                  action_count=3, modes=("episodic",), confidence_modes=("practical",))
    first = run_comparison(ComparisonSettings(seeds=(0,), **kwargs))
    second = run_comparison(ComparisonSettings(seeds=(17,), **kwargs))
    assert first["fitted_baselines"] == second["fitted_baselines"]


def test_zero_demand_fill_rate_is_undefined_and_json_safe(zero_scenario):
    data = zero_scenario
    result = run_policy(data, FixedBaseStockPolicy(data.config, 0))
    assert result["fill_rate"] is None
    assert result["total_cost"] == 0
    json.dumps(result, allow_nan=False)


def test_zero_demand_comparison_preserves_undefined_fill_rates():
    result = run_comparison(ComparisonSettings(
        seeds=(0,), cycles=2, training_cycles=2, demand_pattern=(0,),
        noise_half_width=0, max_inventory=2, action_count=5,
        confidence_modes=("practical",), checkpoint_interval=1,
    ))
    assert len(result["summary"]) == 8
    assert all(row["mean_fill_rate"] is None for row in result["summary"])
    json.dumps(result, allow_nan=False)


def test_runner_rejects_wrong_policy_configuration_and_invalid_checkpoints(zero_scenario):
    data = zero_scenario
    with pytest.raises(ValueError, match="configurations"):
        run_policy(data, FixedBaseStockPolicy(data.config.model_copy(update={"mode": "continuous"}), 1))
    with pytest.raises(ValueError, match="checkpoint"):
        run_policy(data, FixedBaseStockPolicy(data.config, 1), 0)
    with pytest.raises(ValueError, match="horizon"):
        run_policy(data, HQLPolicy(data.config, horizon=1))


def test_comparison_reuses_exact_evaluation_data_and_reports_all_fitting_progress(monkeypatch):
    from engine_inventory import experiments
    real_run = experiments.run_policy
    observed, progress = [], []
    def observe_input(scenario, policy, *args, **kwargs):
        observed.append((scenario, policy.name))
        return real_run(scenario, policy, *args, **kwargs)
    monkeypatch.setattr(experiments, "run_policy", observe_input)
    settings = ComparisonSettings(
        hub_id="H_NETWORK", sku_id="S_NETWORK", unit="case", seeds=(17,),
        cycles=3, training_cycles=2, demand_pattern=(1, 3), max_inventory=4,
        action_count=5, confidence_modes=("practical",), checkpoint_interval=2,
    )
    result = run_comparison(settings, on_progress=lambda done, total: progress.append((done, total)))
    evaluations = [(scenario, policy) for scenario, policy in observed if scenario.demand[0].date == settings.start_date]
    training = [scenario for scenario, _ in observed if scenario.demand[0].date < settings.start_date]
    assert len(evaluations) == 8
    assert all(scenario.demand == evaluations[0][0].demand for scenario, _ in evaluations)
    assert all(scenario.config.initial_inventory == 0 for scenario, _ in evaluations)
    assert all(scenario.config.hub_id == "H_NETWORK" and scenario.config.unit == "case" for scenario, _ in evaluations)
    assert len(training) == 2 * settings.action_count
    assert all(scenario.demand[-1].date < settings.start_date for scenario in training)
    assert len({row["demand_fingerprint"] for row in result["runs"]}) == 1
    assert result["test_data"][0]["periods"] == 6
    assert progress[0] == (0, settings.total_steps)
    assert progress[-1] == (settings.total_steps, settings.total_steps)
    assert all(total == settings.total_steps for _, total in progress)
    assert all(a[0] <= b[0] for a, b in zip(progress, progress[1:]))
