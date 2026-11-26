"""Versioned inputs and separate policy/evaluation views for inventory experiments."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Quantity = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
PositiveQuantity = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
FiniteNumber = Annotated[float, Field(strict=True, allow_inf_nan=False)]
PositiveInteger = Annotated[int, Field(strict=True, gt=0)]
Identifier = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class InventoryModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, validate_default=True
    )


class InventoryConfig(InventoryModel):
    """One hub, one SKU, daily periods, and instantaneous replenishment.

    Quantity and cost units are shared by all records in the scenario. Inventory
    capacity is a stock bound, not the annual throughput in the location solver.
    Episodic disposal has zero salvage value and occurs after holding is charged.
    """

    hub_id: Identifier
    sku_id: Identifier
    unit: Identifier = "unit"
    currency: Identifier = "USD"
    period_unit: Literal["day"] = "day"
    cycle_length: PositiveInteger
    lead_time_periods: Annotated[int, Field(strict=True, ge=0, le=0)] = 0
    mode: Literal["continuous", "episodic"] = "continuous"
    max_inventory: PositiveQuantity
    initial_inventory: Quantity = 0.0
    holding_cost_per_unit_period: Quantity = 1.0
    lost_sales_penalty_per_unit: Quantity = 1.0

    @model_validator(mode="after")
    def initial_inventory_fits(self) -> InventoryConfig:
        if self.initial_inventory > self.max_inventory:
            raise ValueError("initial_inventory must not exceed max_inventory")
        return self


class DemandRecord(InventoryModel):
    """Simulator-only true demand; never included in policy feedback."""

    date: date
    demand_qty: Quantity


class SyntheticDemandSpec(InventoryModel):
    """D_t = max(0, pattern[h] + Uniform(-noise, noise)), independently per day.

    Clipping at zero means pattern values are not necessarily distribution means.
    This is a synthetic cyclic model, not an exact reproduction of paper results.
    """

    distribution: Literal["clipped_uniform_v1"] = "clipped_uniform_v1"
    seed: Annotated[int, Field(strict=True, ge=0)] = 42
    start_date: date = date(2023, 1, 1)
    cycles: PositiveInteger = 4
    demand_pattern: Annotated[tuple[Quantity, ...], Field(min_length=1)]
    noise_half_width: Quantity = 1.0


class InventoryScenario(InventoryModel):
    """Synthetic inventory input, separate from LogiHub's locked engine contract.

    Runtime validation additionally checks stock bounds, consecutive dates, and
    consistency of optional generation metadata; these cross-field conditions
    are not fully expressible in the exported JSON Schema.
    """

    schema_version: Literal["inventory-v1.0"] = "inventory-v1.0"
    source: Literal["synthetic"] = "synthetic"
    config: InventoryConfig
    demand: Annotated[tuple[DemandRecord, ...], Field(min_length=1)]
    generation: SyntheticDemandSpec | None = None

    @model_validator(mode="after")
    def validate_timeline(self) -> InventoryScenario:
        for previous, current in zip(self.demand, self.demand[1:]):
            if current.date - previous.date != timedelta(days=1):
                raise ValueError("demand dates must be consecutive and increasing by one day")
        if self.generation is not None:
            if len(self.generation.demand_pattern) != self.config.cycle_length:
                raise ValueError("demand_pattern length must equal cycle_length")
            if len(self.demand) != self.generation.cycles * self.config.cycle_length:
                raise ValueError("demand length does not match generation cycles")
            if self.demand[0].date != self.generation.start_date:
                raise ValueError("first demand date must match generation start_date")
        return self


class InventoryObservation(InventoryModel):
    """Information available immediately before the next order; indices are 1-based."""

    period: PositiveInteger
    cycle: PositiveInteger
    cycle_step: PositiveInteger
    date: date | None
    on_hand: Quantity
    done: bool


class InventoryFeedback(InventoryModel):
    """Observable outcome only: no true demand, lost quantity, or true total cost.

    Zero leftover inventory alone does not distinguish exact depletion from
    excess demand, so an evaluator's stockout flag must not be added here.
    """

    period: PositiveInteger
    cycle: PositiveInteger
    cycle_step: PositiveInteger
    date: date
    starting_inventory: Quantity
    base_stock_level: Quantity
    ordered_qty: Quantity
    available_inventory: Quantity
    sales_qty: Quantity
    leftover_inventory: Quantity
    discarded_qty: Quantity
    ending_inventory: Quantity
    holding_cost: Quantity
    pseudo_cost: FiniteNumber
    cycle_ended: bool


class InventoryStep(InventoryModel):
    observation: InventoryObservation
    feedback: InventoryFeedback


class EvaluationRecord(InventoryModel):
    """Privileged simulator log for evaluation, never passed to a policy."""

    feedback: InventoryFeedback
    demand_qty: Quantity
    lost_sales_qty: Quantity
    lost_sales_cost: Quantity
    total_cost: Quantity


def scenario_json_schema() -> dict:
    """Export the standalone input contract with its JSON Schema dialect."""
    schema = InventoryScenario.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://logihub-intelligence.local/schemas/inventory_contract_v1_0.schema.json"
    return schema
