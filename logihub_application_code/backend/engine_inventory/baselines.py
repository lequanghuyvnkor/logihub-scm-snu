"""Simple policies and independent-training baselines; no test-demand fitting."""
from __future__ import annotations

import math

from .policy import validate_target
from .schemas import InventoryConfig, InventoryFeedback, InventoryObservation, InventoryScenario


class FixedBaseStockPolicy:
    name = "fixed_base_stock"
    information = "preset_levels"

    def __init__(self, config: InventoryConfig, level: float) -> None:
        self.config = config
        self.level = validate_target(config, level)

    def act(self, observation: InventoryObservation) -> float:
        if observation.done:
            raise RuntimeError("cannot act after the experiment horizon")
        return self.level

    def observe(self, feedback: InventoryFeedback) -> None:
        pass

    def diagnostics(self) -> dict:
        return {"level": self.level}


class NoReplenishmentPolicy(FixedBaseStockPolicy):
    name = "no_replenishment"
    information = "none"

    def __init__(self, config: InventoryConfig) -> None:
        super().__init__(config, 0.0)


class CyclicBaseStockPolicy:
    name = "cyclic_base_stock"
    information = "preset_levels"

    def __init__(self, config: InventoryConfig, levels: tuple[float, ...]) -> None:
        self.config = config
        if len(levels) != config.cycle_length:
            raise ValueError("one base-stock level is required for each cycle step")
        self.levels = tuple(validate_target(config, level) for level in levels)

    def act(self, observation: InventoryObservation) -> float:
        if observation.done:
            raise RuntimeError("cannot act after the experiment horizon")
        return self.levels[observation.cycle_step - 1]

    def observe(self, feedback: InventoryFeedback) -> None:
        pass

    def diagnostics(self) -> dict:
        return {"levels": list(self.levels)}


def fit_cyclic_quantile(training: InventoryScenario, grid: tuple[float, ...]) -> tuple[float, ...]:
    """Myopic per-phase newsvendor levels, not an optimal cyclic inventory oracle.

    Training uses full demands from a distinct historical synthetic stream.
    Clipping/rounding selects the nearest upper grid level, bounded by capacity.
    """
    config = training.config
    holding = config.holding_cost_per_unit_period
    penalty = config.lost_sales_penalty_per_unit
    if penalty == 0:
        return (0.0,) * config.cycle_length
    ratio = 1 / (1 + holding / penalty)
    levels = []
    for phase in range(config.cycle_length):
        samples = sorted(row.demand_qty for row in training.demand[phase::config.cycle_length])
        if not samples:
            raise ValueError("training must contain every phase of the cycle")
        quantile = samples[max(0, math.ceil(ratio * len(samples)) - 1)]
        levels.append(next((level for level in grid if level >= quantile), grid[-1]))
    return tuple(levels)
