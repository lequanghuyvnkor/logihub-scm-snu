"""Seeded synthetic cyclic demand and validated JSON scenario I/O."""
from __future__ import annotations

import random
from datetime import timedelta
from pathlib import Path

from .schemas import DemandRecord, InventoryConfig, InventoryScenario, SyntheticDemandSpec


def generate_synthetic_scenario(
    config: InventoryConfig, spec: SyntheticDemandSpec
) -> InventoryScenario:
    if len(spec.demand_pattern) != config.cycle_length:
        raise ValueError("demand_pattern length must equal cycle_length")
    periods = config.cycle_length * spec.cycles
    try:
        spec.start_date + timedelta(days=periods - 1)
    except OverflowError as exc:
        raise ValueError("synthetic timeline exceeds the supported date range") from exc

    # A local RNG keeps scenarios reproducible without changing global RNG state.
    rng = random.Random(spec.seed)
    demand = tuple(
        DemandRecord(
            date=spec.start_date + timedelta(days=index),
            demand_qty=max(
                0.0,
                spec.demand_pattern[index % config.cycle_length]
                + rng.uniform(-spec.noise_half_width, spec.noise_half_width),
            ),
        )
        for index in range(periods)
    )
    return InventoryScenario(config=config, demand=demand, generation=spec)


def load_scenario(path: str | Path) -> InventoryScenario:
    return InventoryScenario.model_validate_json(Path(path).read_text(encoding="utf-8-sig"))


def save_scenario(scenario: InventoryScenario, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(scenario.model_dump_json(indent=2) + "\n", encoding="utf-8")
