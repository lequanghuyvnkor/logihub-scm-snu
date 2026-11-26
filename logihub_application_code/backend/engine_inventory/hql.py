"""Elimination-based Half-Q-Learning, Algorithm 1, Gong & Simchi-Levi (2024).

References: doi:10.1287/mnsc.2023.4947, Section 4 and online Appendix A.
Finite grids are explicit engineering discretizations, not the T**2 theory grid.
"""
from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import Field

from .policy import SequentialPolicy, action_grid
from .schemas import (
    InventoryConfig, InventoryFeedback, InventoryModel, InventoryObservation, PositiveQuantity,
)


class LearningSettings(InventoryModel):
    action_count: Annotated[int, Field(strict=True, ge=2, le=10001)] = 41
    confidence_mode: Literal["paper", "practical"] = "paper"
    practical_scale: PositiveQuantity = 0.25
    meta_c2: PositiveQuantity = 1.0


def normalized_reward(config: InventoryConfig, leftover: float, sales: float) -> float:
    """Affine transform of observable pseudo-cost to [0, 1], without true demand."""
    cost_scale = max(config.holding_cost_per_unit_period, config.lost_sales_penalty_per_unit)
    if cost_scale == 0:
        raise ValueError("learning requires at least one positive unit cost")
    holding = config.holding_cost_per_unit_period / cost_scale
    penalty = config.lost_sales_penalty_per_unit / cost_scale
    return (
        holding * (1 - leftover / config.max_inventory)
        + penalty * sales / config.max_inventory
    ) / (holding + penalty)


class _EpisodeLearner:
    """State shared by standalone HQL and each independently trained shifted arm."""

    def __init__(self, config: InventoryConfig, horizon: int, settings: LearningSettings) -> None:
        normalized_reward(config, 0, 0)  # Validate the reward normalization.
        self.config = config
        self.horizon = horizon
        self.settings = settings
        self.grid = action_grid(config, settings.action_count)
        self.h = config.cycle_length
        self.q = [[float(self.h)] * len(self.grid) for _ in range(self.h)]
        self.active = [tuple(range(len(self.grid))) for _ in range(self.h)]
        self.episodes = 0
        self.skipped_transitions = 0

    def upper_level(self, step: int) -> float:
        return self.grid[self.active[step][-1]]

    def choose(self, step: int, on_hand: float) -> float:
        # The no-order fallback preserves excess physical stock, even off-grid.
        return max(on_hand, self.upper_level(step))

    def confidence_bound(self, episode: int) -> float:
        if episode <= 1:
            return math.inf
        log_at = math.log(max(math.e, len(self.grid) * self.horizon))
        if self.settings.confidence_mode == "paper":
            return 8 * math.sqrt(self.h ** 5 * 9 * log_at / (episode - 1))
        return self.settings.practical_scale * math.sqrt(log_at / (episode - 1))

    def _target(
        self, step: int, level: float, trace: list[InventoryFeedback],
        running: list[tuple[int, ...]],
    ) -> tuple[float, int]:
        """Delayed Bellman target: sum rewards up to tau-1, then bootstrap V_tau."""
        inventory = level
        reward = 0.0
        current = step
        tolerance = 1e-10 * max(1, self.config.max_inventory)
        while True:
            feedback = trace[current]
            if inventory > feedback.available_inventory + tolerance:
                raise ValueError("counterfactual requires unobserved upper-sided feedback")
            sales = min(inventory, feedback.sales_qty)
            inventory = max(0.0, inventory - sales)
            reward += normalized_reward(self.config, inventory, sales)
            current += 1
            if current == self.h:
                return reward, current
            cap = self.grid[running[current][-1]]
            if inventory <= cap + tolerance:
                feasible = [index for index in running[current]
                            if self.grid[index] + tolerance >= inventory]
                # q for later steps has already been updated by backward induction.
                return reward + max(self.q[current][index] for index in feasible), current
            # No action in A_current is feasible: order nothing and keep simulating.

    def learn_episode(self, trace: list[InventoryFeedback]) -> float:
        if len(trace) != self.h:
            raise ValueError("HQL updates require one complete H-period episode")
        if any(right.period != left.period + 1 for left, right in zip(trace, trace[1:])):
            raise ValueError("episode feedback must be consecutive")
        running = list(self.active)  # Freeze A^k while computing all stopping times.
        episode = self.episodes + 1
        alpha = (self.h + 1) / (self.h + episode)
        bound = self.confidence_bound(episode)
        for step in range(self.h - 1, -1, -1):
            for index in running[step]:
                target, stop = self._target(step, self.grid[index], trace, running)
                self.skipped_transitions += stop - step - 1
                self.q[step][index] = (1 - alpha) * self.q[step][index] + alpha * target
            best = max(self.q[step][index] for index in running[step])
            self.active[step] = tuple(
                index for index in running[step]
                if best - self.q[step][index] <= bound + 1e-12
            )
        self.episodes = episode
        return sum(normalized_reward(self.config, row.leftover_inventory, row.sales_qty)
                   for row in trace)

    def trim_to_first_step(self) -> None:
        """Cap shifted running sets at the first step's upper level.

        Saturation retains the boundary action if an incorrect arm's entire
        remaining interval lies above the cap; no running set becomes empty.
        """
        cap = self.active[0][-1]
        self.active = [tuple(sorted({min(index, cap) for index in indices}))
                       for indices in self.active]

    def diagnostics(self) -> dict:
        return {
            "episodes": self.episodes,
            "running_set_sizes": [len(indices) for indices in self.active],
            "upper_levels": [self.upper_level(step) for step in range(self.h)],
            "greedy_levels": [self.grid[max(indices, key=lambda index: self.q[step][index])]
                              for step, indices in enumerate(self.active)],
            "skipped_counterfactual_transitions": self.skipped_transitions,
        }


class HQLPolicy(SequentialPolicy):
    """Standalone episodic HQL. Observe sales throughout an episode; learn backward."""

    def __init__(
        self, config: InventoryConfig, horizon: int, settings: LearningSettings | None = None,
    ) -> None:
        super().__init__(config, horizon)
        if config.mode != "episodic" or config.initial_inventory != 0:
            raise ValueError("standalone HQL requires episodic mode and zero initial inventory")
        self.settings = settings or LearningSettings()
        self.name = "hql_" + self.settings.confidence_mode
        self._learner = _EpisodeLearner(config, horizon, self.settings)
        self._trace: list[InventoryFeedback] = []

    def _choose(self, observation: InventoryObservation) -> float:
        return self._learner.choose(len(self._trace), observation.on_hand)

    def _learn(self, feedback: InventoryFeedback) -> None:
        self._trace.append(feedback)
        if len(self._trace) == self.config.cycle_length:
            self._learner.learn_episode(self._trace)
            self._trace.clear()

    @property
    def running_sets(self) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(self._learner.grid[index] for index in indices)
                     for indices in self._learner.active)

    @property
    def q_values(self) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(row) for row in self._learner.q)

    def diagnostics(self) -> dict:
        return {**self._learner.diagnostics(), "settings": self.settings.model_dump(),
                "partial_episode_periods": len(self._trace)}
