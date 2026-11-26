import math
from datetime import date, timedelta

import pytest

from engine_inventory import (
    CyclicBaseStockPolicy, DemandRecord, FixedBaseStockPolicy, HQLPolicy,
    InventoryConfig, InventoryEnvironment, InventoryScenario, LearningSettings,
    MetaHQLPolicy, NoReplenishmentPolicy,
)
from engine_inventory.experiments import fit_fixed_level, run_policy
from engine_inventory.hql import _EpisodeLearner, normalized_reward
from engine_inventory.policy import action_grid


def scenario(demands, mode="episodic", **overrides):
    payload = dict(hub_id="H1", sku_id="S1", cycle_length=1, max_inventory=2,
                   holding_cost_per_unit_period=1, lost_sales_penalty_per_unit=1,
                   mode=mode)
    payload.update(overrides)
    return InventoryScenario(config=InventoryConfig(**payload), demand=tuple(
        DemandRecord(date=date(2023, 1, 1) + timedelta(days=index), demand_qty=qty)
        for index, qty in enumerate(demands)
    ))


def rollout(env, policy):
    actions = []
    while not env.done:
        action = policy.act(env.observation)
        actions.append(action)
        policy.observe(env.step(action).feedback)
    return actions


def test_baselines_have_hand_calculated_costs_and_correct_calendar_levels():
    data = scenario([4, 0, 4, 0], mode="continuous", cycle_length=2, max_inventory=4)
    fixed = run_policy(data, FixedBaseStockPolicy(data.config, 4))
    cyclic = run_policy(data, CyclicBaseStockPolicy(data.config, (4, 0)))
    zero = run_policy(data, NoReplenishmentPolicy(data.config))
    assert fixed["total_cost"] == 8
    assert cyclic["total_cost"] == 0
    assert zero["total_cost"] == 8
    assert zero["sales_qty"] == 0
    with pytest.raises(ValueError):
        CyclicBaseStockPolicy(data.config, (1,))
    with pytest.raises(ValueError):
        FixedBaseStockPolicy(data.config, 5)


def test_fixed_level_fitting_selects_training_cost_minimum():
    training = scenario([1] * 6)
    assert fit_fixed_level(training, action_grid(training.config, 3)) == 1


def test_normalization_uses_observable_cost_with_values_in_unit_interval():
    config = scenario([0]).config
    assert normalized_reward(config, 2, 0) == 0
    assert normalized_reward(config, 0, 2) == 1
    assert normalized_reward(config, 0, 0) == 0.5


def test_hql_backward_update_and_elimination_learn_deterministic_one_period_case():
    data = scenario([1] * 8)
    policy = HQLPolicy(data.config, 8, LearningSettings(
        action_count=3, confidence_mode="practical", practical_scale=0.0001,
    ))
    env = InventoryEnvironment(data)
    policy.observe(env.step(policy.act(env.observation)).feedback)
    assert policy.q_values[0] == pytest.approx((0.5, 0.75, 0.5))
    assert policy.running_sets == ((0, 1, 2),)  # k=1 confidence bound is infinite.
    policy.observe(env.step(policy.act(env.observation)).feedback)
    assert policy.running_sets == ((1,),)
    actions = rollout(env, policy)
    assert actions == [1] * 6
    assert sum(row.total_cost for row in env.evaluation_history) == 2


def test_delayed_target_skips_infeasible_stages_instead_of_bootstrapping_them():
    data = scenario([0, 1, 1], cycle_length=3, max_inventory=3)
    env = InventoryEnvironment(data)
    trace = [env.step(level).feedback for level in (3, 0, 0)]
    learner = _EpisodeLearner(data.config, 3, LearningSettings(action_count=4))
    learner.active = [(0, 1, 2, 3), (0,), (0,)]
    target, stop = learner._target(0, 3, trace, list(learner.active))
    # Rewards 0, 1/3, 1/2; no intermediate V is feasible, terminal V is zero.
    assert target == pytest.approx(5 / 6)
    assert stop == 3
    learner.learn_episode(trace)
    assert learner.q[0][3] == pytest.approx(5 / 6)
    assert learner.skipped_transitions > 0


def test_one_sided_simulation_rejects_unobservable_larger_action():
    data = scenario([3], max_inventory=4)
    trace = [InventoryEnvironment(data).step(1).feedback]
    learner = _EpisodeLearner(data.config, 1, LearningSettings(action_count=5))
    with pytest.raises(ValueError, match="unobserved"):
        learner._target(0, 3, trace, list(learner.active))


def test_partial_episode_is_not_padded_or_used_as_a_complete_hql_sample():
    data = scenario([1, 1, 1], cycle_length=2)
    policy = HQLPolicy(data.config, 3)
    env = InventoryEnvironment(data)
    rollout(env, policy)
    assert policy.diagnostics()["episodes"] == 1
    assert policy.diagnostics()["partial_episode_periods"] == 1


def test_paper_confidence_formulas_and_explicit_practical_variant():
    data = scenario([1], cycle_length=2)
    learner = _EpisodeLearner(data.config, 100, LearningSettings(action_count=3))
    assert math.isinf(learner.confidence_bound(1))
    assert learner.confidence_bound(5) == pytest.approx(8 * math.sqrt(2**5 * 9 * math.log(300) / 4))
    meta = MetaHQLPolicy(scenario([1], mode="continuous", cycle_length=2).config, 100,
                         LearningSettings(meta_c2=2))
    assert meta._arm_bound(4) == pytest.approx(4 * math.sqrt(2**7 * math.log(100) / 4))


def test_policy_lifecycle_rejects_missing_duplicate_or_mismatched_feedback():
    data = scenario([1, 1])
    env = InventoryEnvironment(data)
    policy = HQLPolicy(data.config, 2)
    with pytest.raises(RuntimeError, match="act"):
        policy.observe(env.step(2).feedback)
    env.reset()
    target = policy.act(env.observation)
    with pytest.raises(RuntimeError, match="pending"):
        policy.act(env.observation)
    feedback = env.step(target).feedback
    with pytest.raises(ValueError, match="match"):
        policy.observe(feedback.model_copy(update={"period": 2}))
    with pytest.raises(TypeError, match="evaluator"):
        policy.observe(env.evaluation_history[0])
    policy.observe(feedback)
    with pytest.raises(RuntimeError):
        policy.observe(feedback)


@pytest.mark.parametrize("kind", ["hql", "meta"])
def test_learning_decisions_cannot_distinguish_hidden_excess_demand(kind):
    mode = "episodic" if kind == "hql" else "continuous"
    exact = scenario([2] * 24, mode=mode, cycle_length=2)
    excess = scenario([200] * 24, mode=mode, cycle_length=2)
    policy_type = HQLPolicy if kind == "hql" else MetaHQLPolicy
    learning = LearningSettings(action_count=5, confidence_mode="practical")
    first = policy_type(exact.config, 24, learning)
    second = policy_type(excess.config, 24, learning)
    first_env, second_env = InventoryEnvironment(exact), InventoryEnvironment(excess)
    assert rollout(first_env, first) == rollout(second_env, second)
    assert first.diagnostics() == second.diagnostics()
    assert sum(row.total_cost for row in first_env.evaluation_history) != sum(
        row.total_cost for row in second_env.evaluation_history
    )


def test_meta_blocks_double_and_keep_stock_while_aligning_to_shifted_calendar():
    data = scenario([0] * 40, mode="continuous", cycle_length=2)
    policy = MetaHQLPolicy(data.config, 40, LearningSettings(action_count=3))
    env = InventoryEnvironment(data)
    rollout(env, policy)
    info = policy.diagnostics()
    assert [row["planned_episodes"] for row in info["blocks"][:6]] == [1, 1, 2, 2, 4, 4]
    assert [row["arm"] for row in info["blocks"][:6]] == [1, 2, 1, 2, 1, 2]
    for block in info["blocks"]:
        assert (block["start_period"] - 1) % 2 + 1 == block["arm"]
    assert info["switching_periods"] >= 5
    assert all(row.feedback.discarded_qty == 0 for row in env.evaluation_history)
    assert env.observation.on_hand == 2
    assert 40 == info["switching_periods"] + info["partial_episode_periods"] + 2 * sum(
        arm["episodes"] for arm in info["arms"]
    )


def test_meta_waits_for_both_low_inventory_and_the_correct_cycle_step():
    data = scenario([0, 1, 1, 0, 0, 0], mode="continuous", cycle_length=2, initial_inventory=2)
    policy = MetaHQLPolicy(data.config, 6, LearningSettings(action_count=3))
    policy._learners[0].active = [(0,), (0,)]
    env = InventoryEnvironment(data)
    rollout(env, policy)
    assert policy.diagnostics()["switching_periods"] == 4
    assert policy.diagnostics()["blocks"][0]["start_period"] == 5
    assert all(row.feedback.ordered_qty == 0 for row in env.evaluation_history[:4])
    assert env.evaluation_history[0].feedback.ending_inventory == 2


def test_meta_estimator_uses_realized_episode_rewards_not_optimistic_q_values():
    data = scenario([0], mode="continuous")
    policy = MetaHQLPolicy(data.config, 1, LearningSettings(action_count=3))
    rollout(InventoryEnvironment(data), policy)
    info = policy.diagnostics()
    assert info["phase_results"][0]["mean_episode_rewards"] == {"1": 0}
    assert max(policy._learners[0].q[0]) == 0.5


def test_meta_eliminates_using_empirical_gap_only_after_a_complete_phase():
    data = scenario([0], mode="continuous", cycle_length=2)
    policy = MetaHQLPolicy(data.config, 100, LearningSettings(
        confidence_mode="practical", practical_scale=0.0001,
    ))
    for learner in policy._learners:
        learner.episodes = 10
    policy._reward_totals = [15, 0]
    policy._complete_phase()
    assert policy.active_arms == (1,)
    assert policy.diagnostics()["phase_results"][0]["eliminated_arms"] == [2]
    assert policy.diagnostics()["phase"] == 1


def test_shifted_trimming_caps_every_stage_and_preserves_a_boundary_action():
    config = scenario([0], cycle_length=2, max_inventory=3).config
    learner = _EpisodeLearner(config, 10, LearningSettings(action_count=4))
    learner.active = [(0, 1), (2, 3)]
    learner.trim_to_first_step()
    assert learner.active == [(0, 1), (1,)]
    assert learner.upper_level(1) <= learner.upper_level(0)


@pytest.mark.parametrize("case", ["hql_continuous", "hql_initial_stock", "meta_episodic", "zero_cost", "zero_horizon"])
def test_learning_rejects_incompatible_model_assumptions(case):
    with pytest.raises(ValueError):
        if case == "hql_continuous":
            HQLPolicy(scenario([0], mode="continuous").config, 1)
        elif case == "hql_initial_stock":
            HQLPolicy(scenario([0], initial_inventory=1).config, 1)
        elif case == "meta_episodic":
            MetaHQLPolicy(scenario([0]).config, 1)
        elif case == "zero_cost":
            HQLPolicy(scenario([0], holding_cost_per_unit_period=0, lost_sales_penalty_per_unit=0).config, 1)
        else:
            HQLPolicy(scenario([0]).config, 0)
