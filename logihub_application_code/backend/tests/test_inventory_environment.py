from datetime import date, timedelta

import pytest

from engine_inventory import (
    DemandRecord, InventoryConfig, InventoryEnvironment, InventoryScenario,
    SyntheticDemandSpec, generate_synthetic_scenario,
)


def make_env(demand, **overrides):
    config = dict(
        hub_id="HUB_1", sku_id="SKU_1", cycle_length=2, max_inventory=20,
        holding_cost_per_unit_period=2, lost_sales_penalty_per_unit=5,
    )
    config.update(overrides)
    return InventoryEnvironment(InventoryScenario(
        config=InventoryConfig(**config),
        demand=tuple(
            DemandRecord(date=date(2023, 1, 1) + timedelta(days=index), demand_qty=qty)
            for index, qty in enumerate(demand)
        ),
    ))


def test_replenishment_arrives_before_demand_and_costs_match_hand_calculation():
    env = make_env([4], initial_inventory=2)
    result = env.step(6)
    feedback = result.feedback
    assert feedback.ordered_qty == 4
    assert feedback.available_inventory == 6
    assert feedback.sales_qty == 4
    assert feedback.ending_inventory == 2
    assert feedback.holding_cost == 4
    assert feedback.pseudo_cost == -16
    assert env.evaluation_history[0].total_cost == 4
    assert result.observation.on_hand == 2
    assert result.observation.done


def test_unmet_demand_is_lost_instead_of_backlogged():
    env = make_env([7, 0])
    result = env.step(3)
    record = env.evaluation_history[0]
    assert result.feedback.sales_qty == 3
    assert result.feedback.ending_inventory == 0
    assert record.lost_sales_qty == 4
    assert record.lost_sales_cost == 20
    assert record.total_cost == 20
    assert result.feedback.pseudo_cost == -15
    assert env.step(0).feedback.sales_qty == 0


def test_zero_demand_retains_inventory_and_charges_holding():
    env = make_env([0], initial_inventory=3)
    result = env.step(5)
    assert result.feedback.sales_qty == 0
    assert result.feedback.ordered_qty == 2
    assert result.feedback.ending_inventory == 5
    assert result.feedback.holding_cost == 10
    assert result.feedback.pseudo_cost == 10


def test_target_below_existing_inventory_does_not_remove_stock():
    env = make_env([3], initial_inventory=10)
    result = env.step(8)
    assert result.feedback.ordered_qty == 0
    assert result.feedback.available_inventory == 10
    assert result.feedback.ending_inventory == 7


@pytest.mark.parametrize("mode, boundary_stock", [("continuous", 8), ("episodic", 0)])
def test_cycle_boundary_preserves_or_discards_stock_and_advances_phase(mode, boundary_stock):
    env = make_env([0, 0, 1], mode=mode)
    first = env.step(8)
    second = env.step(2)
    assert not first.feedback.cycle_ended
    assert second.feedback.cycle_ended
    assert second.feedback.leftover_inventory == 8
    assert second.feedback.holding_cost == 16
    assert second.feedback.ending_inventory == boundary_stock
    assert second.feedback.discarded_qty == 8 - boundary_stock
    assert second.observation.cycle == 2
    assert second.observation.cycle_step == 1
    third = env.step(2)
    assert third.feedback.starting_inventory == boundary_stock
    assert third.feedback.ordered_qty == max(0, 2 - boundary_stock)
    assert third.feedback.sales_qty == 1


def test_partial_cycle_at_end_of_horizon_is_not_implicitly_discarded():
    env = make_env([0], mode="episodic", cycle_length=2)
    result = env.step(5)
    assert result.observation.done
    assert not result.feedback.cycle_ended
    assert result.feedback.discarded_qty == 0
    assert result.observation.on_hand == 5


def test_single_period_cycle_disposes_only_in_episodic_mode():
    env = make_env([1, 0], mode="episodic", cycle_length=1)
    first = env.step(4)
    assert first.feedback.leftover_inventory == 3
    assert first.feedback.discarded_qty == 3
    assert first.observation.on_hand == 0
    assert env.step(4).feedback.ordered_qty == 4


def test_exact_depletion_and_censored_excess_demand_are_indistinguishable_to_policy():
    exact = make_env([3])
    excess = make_env([9])
    assert exact.observation == excess.observation
    assert exact.step(3) == excess.step(3)
    assert exact.evaluation_history[0].lost_sales_qty == 0
    assert excess.evaluation_history[0].lost_sales_qty == 6
    assert exact.evaluation_history[0].total_cost != excess.evaluation_history[0].total_cost


@pytest.mark.parametrize("demand", [0, 1, 4, 8])
def test_observed_sales_reconstruct_feedback_for_lower_actions(demand):
    upper = make_env([demand]).step(5).feedback
    lower = make_env([demand]).step(3).feedback
    simulated_sales = min(3, upper.sales_qty)
    simulated_leftover = 3 - simulated_sales
    assert lower.sales_qty == simulated_sales
    assert lower.leftover_inventory == simulated_leftover
    assert lower.pseudo_cost == 2 * simulated_leftover - 5 * simulated_sales


@pytest.mark.parametrize("target", [-1, 21, True, "4", float("nan"), float("inf")])
def test_invalid_actions_do_not_consume_demand_or_change_state(target):
    env = make_env([4, 8])
    before = env.observation
    with pytest.raises(ValueError):
        env.step(target)
    assert env.observation == before
    assert env.evaluation_history == ()
    assert env.step(6).feedback.sales_qty == 4


def test_capacity_boundary_is_allowed_and_final_state_is_available():
    env = make_env([1])
    assert env.step(20).feedback.available_inventory == 20
    assert env.done
    assert env.observation.date is None
    assert env.observation.on_hand == 19
    with pytest.raises(RuntimeError, match="complete"):
        env.step(1)
    assert len(env.evaluation_history) == 1


def test_reset_replays_same_demand_and_clears_evaluation_history():
    env = make_env([4, 8, 1])
    initial = env.observation
    first = [env.step(action) for action in (6, 9, 2)]
    first_history = env.evaluation_history
    assert env.reset() == initial
    assert env.evaluation_history == ()
    assert [env.step(action) for action in (6, 9, 2)] == first
    assert env.evaluation_history == first_history


@pytest.mark.parametrize("mode", ["continuous", "episodic"])
def test_long_trajectory_conserves_stock_demand_and_pseudo_cost_identity(mode):
    config = InventoryConfig(
        hub_id="HUB_1", sku_id="SKU_1", cycle_length=5, max_inventory=20,
        initial_inventory=3.5, mode=mode,
        holding_cost_per_unit_period=0.25, lost_sales_penalty_per_unit=4,
    )
    scenario = generate_synthetic_scenario(
        config, SyntheticDemandSpec(demand_pattern=(9, 4, 1, 0, 6), cycles=40)
    )
    env = InventoryEnvironment(scenario)
    balance = config.initial_inventory
    while not env.done:
        period = env.observation.period
        result = env.step(float((period * 7) % 21))
        feedback = result.feedback
        record = env.evaluation_history[-1]
        balance += feedback.ordered_qty - feedback.sales_qty - feedback.discarded_qty
        assert feedback.ending_inventory == pytest.approx(balance)
        assert 0 <= feedback.ending_inventory <= config.max_inventory
        assert feedback.sales_qty + record.lost_sales_qty == pytest.approx(record.demand_qty)
        assert record.total_cost == pytest.approx(
            feedback.pseudo_cost + config.lost_sales_penalty_per_unit * record.demand_qty
        )
        assert result.observation.on_hand == feedback.ending_inventory
    assert len(env.evaluation_history) == 200
