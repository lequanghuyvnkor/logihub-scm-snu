"""Single-hub, single-SKU lost-sales environment with zero replenishment lead time."""
from __future__ import annotations

from pydantic import TypeAdapter

from .schemas import (
    EvaluationRecord,
    InventoryConfig,
    InventoryFeedback,
    InventoryObservation,
    InventoryScenario,
    InventoryStep,
    Quantity,
)


_BASE_STOCK = TypeAdapter(Quantity)


class InventoryEnvironment:
    """Use an order-up-to level as the action, not an order quantity.

    At each step, q=max(0, target-x) arrives before demand. Unmet demand is lost.
    Continuous mode carries inventory across cycles. Episodic mode discards
    leftovers after holding cost at each H-th period, with zero salvage value.

    A future policy receives only ``config``, ``observation`` and ``step()``
    feedback, not the scenario, environment, or privileged evaluation history.
    This API boundary is not a security sandbox against hostile Python code.
    """

    def __init__(self, scenario: InventoryScenario) -> None:
        self._scenario = scenario
        self._index = 0
        self._on_hand = scenario.config.initial_inventory
        self._records: list[EvaluationRecord] = []

    @property
    def config(self) -> InventoryConfig:
        return self._scenario.config

    @property
    def done(self) -> bool:
        return self._index >= len(self._scenario.demand)

    @property
    def observation(self) -> InventoryObservation:
        return InventoryObservation(
            period=self._index + 1,
            cycle=self._index // self.config.cycle_length + 1,
            cycle_step=self._index % self.config.cycle_length + 1,
            date=None if self.done else self._scenario.demand[self._index].date,
            on_hand=self._on_hand,
            done=self.done,
        )

    @property
    def evaluation_history(self) -> tuple[EvaluationRecord, ...]:
        """Completed steps only; privileged access for the experiment driver."""
        return tuple(self._records)

    def reset(self) -> InventoryObservation:
        """Explicitly restart the entire experiment, replaying the same demand."""
        self._index = 0
        self._on_hand = self.config.initial_inventory
        self._records.clear()
        return self.observation

    def step(self, base_stock_level: float) -> InventoryStep:
        if self.done:
            raise RuntimeError("scenario is complete; call reset() before another step")
        target = _BASE_STOCK.validate_python(base_stock_level)
        if target > self.config.max_inventory:
            raise ValueError("base_stock_level must not exceed max_inventory")

        before = self.observation
        demand = self._scenario.demand[self._index].demand_qty
        available = max(self._on_hand, target)
        ordered = max(0.0, target - self._on_hand)
        sales = min(available, demand)
        leftover = max(0.0, available - sales)
        lost_sales = max(0.0, demand - sales)
        cycle_ended = before.cycle_step == self.config.cycle_length
        discarded = leftover if self.config.mode == "episodic" and cycle_ended else 0.0
        ending = leftover - discarded
        holding_cost = self.config.holding_cost_per_unit_period * leftover
        lost_sales_cost = self.config.lost_sales_penalty_per_unit * lost_sales

        # Pseudo-cost differs from true cost by -p*D, independent of the action.
        feedback = InventoryFeedback(
            period=before.period,
            cycle=before.cycle,
            cycle_step=before.cycle_step,
            date=before.date,
            starting_inventory=self._on_hand,
            base_stock_level=target,
            ordered_qty=ordered,
            available_inventory=available,
            sales_qty=sales,
            leftover_inventory=leftover,
            discarded_qty=discarded,
            ending_inventory=ending,
            holding_cost=holding_cost,
            pseudo_cost=holding_cost - self.config.lost_sales_penalty_per_unit * sales,
            cycle_ended=cycle_ended,
        )
        record = EvaluationRecord(
            feedback=feedback,
            demand_qty=demand,
            lost_sales_qty=lost_sales,
            lost_sales_cost=lost_sales_cost,
            total_cost=holding_cost + lost_sales_cost,
        )
        # Validate all results before committing state so invalid steps are atomic.
        self._records.append(record)
        self._on_hand = ending
        self._index += 1
        return InventoryStep(observation=self.observation, feedback=feedback)
