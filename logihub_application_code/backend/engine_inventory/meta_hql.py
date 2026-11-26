"""Meta-HQL: shifted HQL copies, doubling blocks, and successive arm elimination.

Algorithm 2, Section 5 and Appendix C of doi:10.1287/mnsc.2023.4947.
Arm means use realized normalized episode rewards (Appendix C, pp. 50-51),
not the maximum learned Q-value. Switching periods contribute to evaluation
cost but do not enter either arm's HQL updates or completed-episode mean.
"""
from __future__ import annotations

import math

from .hql import LearningSettings, _EpisodeLearner
from .policy import SequentialPolicy
from .schemas import InventoryConfig, InventoryFeedback, InventoryObservation


class MetaHQLPolicy(SequentialPolicy):
    def __init__(
        self, config: InventoryConfig, horizon: int, settings: LearningSettings | None = None,
    ) -> None:
        super().__init__(config, horizon)
        if config.mode != "continuous":
            raise ValueError("Meta-HQL requires continuous mode without inventory disposal")
        self.settings = settings or LearningSettings()
        self.name = "meta_hql_" + self.settings.confidence_mode
        self._learners = [_EpisodeLearner(config, horizon, self.settings)
                          for _ in range(config.cycle_length)]
        self._active = list(range(config.cycle_length))
        self._phase = 0
        self._queue = list(self._active)
        self._queue_index = 0
        self._remaining_episodes = 1
        self._waiting = True
        self._pending_wait = False
        self._trace: list[InventoryFeedback] = []
        self._reward_totals = [0.0] * config.cycle_length
        self._switching_periods = 0
        self._blocks: list[dict] = []
        self._eliminations: list[dict] = []

    @property
    def current_arm(self) -> int:
        """1-based original-calendar step at which the selected arm starts."""
        return self._queue[self._queue_index] + 1

    @property
    def active_arms(self) -> tuple[int, ...]:
        return tuple(arm + 1 for arm in self._active)

    def _choose(self, observation: InventoryObservation) -> float:
        learner = self._learners[self.current_arm - 1]
        if self._waiting:
            aligned = observation.cycle_step == self.current_arm
            low_enough = observation.on_hand <= learner.upper_level(0)
            self._pending_wait = not (aligned and low_enough)
            if self._pending_wait:
                return observation.on_hand  # No replenishment while inventory drains.
            self._waiting = False
            self._blocks.append({"phase": self._phase, "arm": self.current_arm,
                                 "start_period": observation.period,
                                 "planned_episodes": 2 ** self._phase})
        self._pending_wait = False
        return learner.choose(len(self._trace), observation.on_hand)

    def _arm_bound(self, count: int) -> float:
        if count == 0:
            return math.inf
        h = self.config.cycle_length
        if self.settings.confidence_mode == "paper":
            return 2 * self.settings.meta_c2 * math.sqrt(h ** 7 * math.log(max(math.e, self.horizon)) / count)
        return self.settings.practical_scale * h * math.sqrt(
            math.log(max(math.e, h * self.horizon)) / count
        )

    def _complete_phase(self) -> None:
        counts = [self._learners[arm].episodes for arm in self._active]
        means = {arm: self._reward_totals[arm] / self._learners[arm].episodes
                 for arm in self._active}
        best = max(means.values())
        bound = self._arm_bound(min(counts))
        eliminated = [arm for arm in self._active if best - means[arm] > 2 * bound]
        self._active = [arm for arm in self._active if arm not in eliminated]
        self._eliminations.append({
            "phase": self._phase, "completed_episodes_per_arm": min(counts),
            "mean_episode_rewards": {str(arm + 1): value for arm, value in means.items()},
            "confidence_bound": bound, "eliminated_arms": [arm + 1 for arm in eliminated],
        })
        self._phase += 1
        self._queue = list(self._active)
        self._queue_index = 0
        self._remaining_episodes = 2 ** self._phase

    def _learn(self, feedback: InventoryFeedback) -> None:
        if feedback.discarded_qty != 0:
            raise ValueError("Meta-HQL must never receive inventory-disposal feedback")
        if self._pending_wait:
            self._switching_periods += 1
            return
        self._trace.append(feedback)
        if len(self._trace) < self.config.cycle_length:
            return
        arm = self.current_arm - 1
        learner = self._learners[arm]
        self._reward_totals[arm] += learner.learn_episode(self._trace)
        learner.trim_to_first_step()
        self._trace.clear()
        self._remaining_episodes -= 1
        if self._remaining_episodes:
            return
        if self._queue_index + 1 < len(self._queue):
            self._queue_index += 1
            self._remaining_episodes = 2 ** self._phase
        else:
            self._complete_phase()
        self._waiting = True

    def diagnostics(self) -> dict:
        return {
            "settings": self.settings.model_dump(), "phase": self._phase,
            "active_arms": list(self.active_arms), "current_arm": self.current_arm,
            "switching_periods": self._switching_periods,
            "partial_episode_periods": len(self._trace), "blocks": self._blocks,
            "phase_results": self._eliminations,
            "arms": [{"arm": index + 1, **learner.diagnostics()}
                     for index, learner in enumerate(self._learners)],
        }
