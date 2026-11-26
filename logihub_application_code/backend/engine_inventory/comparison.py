"""Prepare bounded dashboard comparisons from a selected network catchment."""
from __future__ import annotations

from typing import Annotated

from pydantic import Field, model_validator

from .experiments import ComparisonSettings
from .network import InventoryRunRequest, InventorySelectionRequest, prepare_inventory_run


class InventoryComparisonRequest(InventorySelectionRequest):
    seeds: Annotated[
        tuple[Annotated[int, Field(strict=True, ge=0, le=2147483647)], ...],
        Field(min_length=1, max_length=20),
    ] | None = None
    training_cycles: Annotated[int, Field(strict=True, ge=2, le=100)] = 50
    training_seed: Annotated[int, Field(strict=True, ge=0, le=2147483647)] = 1000003

    @model_validator(mode="before")
    @classmethod
    def primary_seed(cls, value):
        # Keep the original scalar seed for old clients and the generation template.
        if isinstance(value, dict) and isinstance(value.get("seeds"), (list, tuple)) and value["seeds"]:
            first = value["seeds"][0]
            if "seed" in value and value["seed"] != first:
                raise ValueError("seed must match the first entry in seeds when both are provided")
            return {**value, "seed": first}
        return value

    @property
    def evaluation_seeds(self) -> tuple[int, ...]:
        return self.seeds if self.seeds is not None else (self.seed,)

    @model_validator(mode="after")
    def independent_training(self) -> InventoryComparisonRequest:
        if len(set(self.evaluation_seeds)) != len(self.evaluation_seeds):
            raise ValueError("evaluation seeds must be unique")
        if self.training_seed in self.evaluation_seeds:
            raise ValueError("training_seed must differ from every evaluation seed")
        if len(self.evaluation_seeds) * self.cycles > 5000:
            raise ValueError("a comparison supports at most 5000 combined evaluation seed-cycles")
        return self


def prepare_inventory_comparison(request: InventoryComparisonRequest) -> tuple[ComparisonSettings, dict]:
    selection = request.model_dump(exclude={"training_seed", "training_cycles", "seeds"})
    scenario, context = prepare_inventory_run(InventoryRunRequest(**selection, policy="meta_hql"))
    config, generation = scenario.config, scenario.generation
    settings = ComparisonSettings(
        hub_id=config.hub_id, sku_id=config.sku_id, unit=config.unit, currency=config.currency,
        seeds=request.evaluation_seeds, cycles=request.cycles, training_seed=request.training_seed,
        training_cycles=request.training_cycles, start_date=generation.start_date,
        demand_pattern=generation.demand_pattern, noise_half_width=generation.noise_half_width,
        max_inventory=config.max_inventory,
        holding_cost_per_unit_period=config.holding_cost_per_unit_period,
        lost_sales_penalty_per_unit=config.lost_sales_penalty_per_unit,
        action_count=request.action_count, confidence_modes=(request.confidence_mode,),
        practical_scale=request.practical_scale,
        checkpoint_interval=max(1, (len(scenario.demand) + 299) // 300),
    )
    context["config_by_mode"] = {
        mode: config.model_copy(update={"mode": mode}).model_dump(mode="json")
        for mode in settings.modes
    }
    return settings, context
