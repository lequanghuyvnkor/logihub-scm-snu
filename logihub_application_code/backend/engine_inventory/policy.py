"""Policy interface: neither scenarios nor evaluator records cross this boundary."""
from __future__ import annotations

import math
from typing import Protocol

from pydantic import TypeAdapter

from .schemas import InventoryConfig, InventoryFeedback, InventoryObservation, PositiveInteger, Quantity


class InventoryPolicy(Protocol):
    name: str
    information: str
    config: InventoryConfig

    def act(self, observation: InventoryObservation) -> float: ...
    def observe(self, feedback: InventoryFeedback) -> None: ...
    def diagnostics(self) -> dict: ...


def validate_target(config: InventoryConfig, level: float) -> float:
    target = TypeAdapter(Quantity).validate_python(level)
    if target > config.max_inventory:
        raise ValueError("base-stock level exceeds max_inventory")
    return target


def action_grid(config: InventoryConfig, count: int) -> tuple[float, ...]:
    TypeAdapter(PositiveInteger).validate_python(count)
    if count < 2:
        raise ValueError("action_count must be at least 2")
    return tuple(config.max_inventory * (index / (count - 1)) for index in range(count))


class SequentialPolicy:
    """Enforce act/observe ordering and reject feedback from a different action."""

    information = "online_censored_feedback"

    def __init__(self, config: InventoryConfig, horizon: int) -> None:
        self.config = config
        self.horizon = TypeAdapter(PositiveInteger).validate_python(horizon)
        self._next_period = 1
        self._pending: tuple[InventoryObservation, float] | None = None

    def act(self, observation: InventoryObservation) -> float:
        if self._pending is not None:
            raise RuntimeError("observe the pending action before calling act again")
        if observation.done or observation.period > self.horizon:
            raise RuntimeError("cannot act after the experiment horizon")
        if observation.period != self._next_period:
            raise ValueError("observations must start at period 1 and be consecutive")
        if (observation.cycle_step != (observation.period - 1) % self.config.cycle_length + 1
                or observation.cycle != (observation.period - 1) // self.config.cycle_length + 1):
            raise ValueError("observation cycle does not match the configured calendar")
        target = validate_target(self.config, self._choose(observation))
        self._pending = (observation, target)
        return target

    def observe(self, feedback: InventoryFeedback) -> None:
        if not isinstance(feedback, InventoryFeedback):
            raise TypeError("policies accept InventoryFeedback, not evaluator records")
        if self._pending is None:
            raise RuntimeError("act must be called before observe")
        observation, target = self._pending
        if (feedback.period != observation.period or feedback.date != observation.date
                or feedback.cycle_step != observation.cycle_step
                or feedback.cycle != observation.cycle
                or not math.isclose(feedback.base_stock_level, target, abs_tol=1e-10)
                or not math.isclose(feedback.starting_inventory, observation.on_hand, abs_tol=1e-10)):
            raise ValueError("feedback does not match the pending observation/action")
        self._learn(feedback)
        self._pending = None
        self._next_period += 1

    def _choose(self, observation: InventoryObservation) -> float:
        raise NotImplementedError

    def _learn(self, feedback: InventoryFeedback) -> None:
        raise NotImplementedError
