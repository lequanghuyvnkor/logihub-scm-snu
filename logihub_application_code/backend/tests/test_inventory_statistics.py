"""Known-value checks for uncertainty across independent evaluation seeds."""
import json
import math

import pytest

from engine_inventory.experiments import aggregate_runs


def sample_runs(costs, mode="episodic", policy="fixed_training_fit"):
    return [{
        "mode": mode, "policy": policy, "seed": seed, "information": "none", "periods": 2,
        "total_cost": cost, "holding_cost": cost * 0.7, "lost_sales_cost": cost * 0.3,
        "average_inventory": 1, "fill_rate": 0.8, "rollout_seconds": 0,
        "curves": [{"period": 1, "cumulative_cost": cost / 5}, {"period": 2, "cumulative_cost": cost}],
    } for seed, cost in enumerate(costs)]


def test_sample_sd_and_student_t_ci_match_known_three_seed_example():
    summary, curves = aggregate_runs(sample_runs([10, 20, 30]))
    row = summary[0]
    margin = 4.3026527299 * 10 / math.sqrt(3)  # t(0.975, df=2), not a normal z critical value.
    assert row["seed_count"] == 3
    assert row["mean_total_cost"] == 20
    assert row["sd_total_cost"] == 10
    assert row["ci95_total_cost_lower"] == pytest.approx(20 - margin)
    assert row["ci95_total_cost_upper"] == pytest.approx(20 + margin)
    assert row["sd_average_cost"] == 5
    assert row["ci95_average_cost_lower"] == pytest.approx((20 - margin) / 2)
    assert row["ci95_average_cost_upper"] == pytest.approx((20 + margin) / 2)
    assert curves[0]["mean_cumulative_cost"] == 4
    assert curves[0]["sd_cumulative_cost"] == 2
    assert curves[0]["ci95_cumulative_cost_lower"] == pytest.approx((20 - margin) / 5)
    assert curves[-1]["ci95_cumulative_cost_upper"] == row["ci95_total_cost_upper"]
    assert curves[-1]["ci95_average_cost_upper"] == row["ci95_average_cost_upper"]


def test_two_seed_interval_uses_df_one_and_does_not_clip_negative_limits():
    summary, _ = aggregate_runs(sample_runs([0, 2]))
    row = summary[0]
    assert row["sd_total_cost"] == pytest.approx(math.sqrt(2))
    assert row["ci95_total_cost_lower"] == pytest.approx(1 - 12.7062047364)
    assert row["ci95_total_cost_upper"] == pytest.approx(1 + 12.7062047364)


def test_single_seed_uncertainty_is_undefined_and_json_safe():
    summary, curves = aggregate_runs(sample_runs([7]))
    assert summary[0]["mean_total_cost"] == 7
    assert summary[0]["sd_total_cost"] is None
    assert summary[0]["sd_average_cost"] is None
    assert summary[0]["ci95_total_cost_lower"] is summary[0]["ci95_total_cost_upper"] is None
    assert all(point["sd_cumulative_cost"] is None and point["ci95_cumulative_cost_lower"] is None for point in curves)
    json.dumps({"summary": summary, "curves": curves}, allow_nan=False)


def test_constant_costs_have_zero_width_intervals_without_nan():
    summary, curves = aggregate_runs(sample_runs([7, 7, 7]))
    assert summary[0]["sd_total_cost"] == 0
    assert summary[0]["ci95_total_cost_lower"] == summary[0]["ci95_total_cost_upper"] == 7
    assert curves[-1]["ci95_cumulative_cost_lower"] == curves[-1]["ci95_cumulative_cost_upper"] == 7
    json.dumps({"summary": summary, "curves": curves}, allow_nan=False)


def test_statistics_never_pool_physical_modes_or_policy_groups():
    runs = (sample_runs([10, 20, 30]) + sample_runs([100, 200, 300], mode="continuous")
            + sample_runs([1000, 2000, 3000], policy="hql_practical"))
    summary, curves = aggregate_runs(runs)
    assert len(summary) == 3
    assert all(row["seed_count"] == 3 for row in summary)
    by_group = {(row["mode"], row["policy"]): row for row in summary}
    assert by_group[("episodic", "fixed_training_fit")]["sd_total_cost"] == 10
    assert by_group[("continuous", "fixed_training_fit")]["sd_total_cost"] == 100
    assert by_group[("episodic", "hql_practical")]["sd_total_cost"] == 1000
    assert len(curves) == 6
