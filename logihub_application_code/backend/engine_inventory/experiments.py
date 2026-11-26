"""Paired-seed cost comparisons on independent synthetic training/test streams."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from functools import lru_cache
from typing import Annotated, Literal
from collections.abc import Callable

from pydantic import Field, model_validator

from .baselines import (
    CyclicBaseStockPolicy, FixedBaseStockPolicy, NoReplenishmentPolicy, fit_cyclic_quantile,
)
from .data import generate_synthetic_scenario
from .environment import InventoryEnvironment
from .hql import HQLPolicy, LearningSettings
from .meta_hql import MetaHQLPolicy
from .policy import InventoryPolicy, action_grid
from .schemas import (
    InventoryConfig, InventoryModel, InventoryScenario, PositiveInteger, PositiveQuantity,
    Quantity, SyntheticDemandSpec, Identifier,
)


def run_policy(
    scenario: InventoryScenario, policy: InventoryPolicy, checkpoint_interval: int = 50,
    *, include_history: bool = False, on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    """The driver owns ground truth; the policy only receives censored feedback."""
    if policy.config != scenario.config:
        raise ValueError("policy and scenario configurations must match")
    if getattr(policy, "horizon", len(scenario.demand)) != len(scenario.demand):
        raise ValueError("policy horizon does not match the scenario")
    if isinstance(checkpoint_interval, bool) or not isinstance(checkpoint_interval, int) or checkpoint_interval < 1:
        raise ValueError("checkpoint_interval must be a positive integer")
    env = InventoryEnvironment(scenario)
    started = time.perf_counter()
    while not env.done:
        result = env.step(policy.act(env.observation))
        policy.observe(result.feedback)
        completed = result.observation.period - 1
        if on_progress is not None and (completed % checkpoint_interval == 0 or result.observation.done):
            on_progress(completed, len(scenario.demand))
    rollout_seconds = time.perf_counter() - started
    records = env.evaluation_history
    total_demand = sum(row.demand_qty for row in records)
    total_sales = sum(row.feedback.sales_qty for row in records)
    cumulative = 0.0
    curves = []
    for period, record in enumerate(records, 1):
        cumulative += record.total_cost
        if period % checkpoint_interval == 0 or period == len(records):
            curves.append({"period": period, "cumulative_cost": cumulative,
                           "average_cost": cumulative / period})
    output = {
        "policy": policy.name, "mode": scenario.config.mode,
        "information": policy.information, "periods": len(records),
        "total_cost": cumulative, "average_cost": cumulative / len(records),
        "holding_cost": sum(row.feedback.holding_cost for row in records),
        "lost_sales_cost": sum(row.lost_sales_cost for row in records),
        "demand_qty": total_demand, "sales_qty": total_sales,
        "fill_rate": total_sales / total_demand if total_demand else None,
        "average_inventory": statistics.fmean(row.feedback.leftover_inventory for row in records),
        "ending_inventory": env.observation.on_hand,
        "rollout_seconds": rollout_seconds, "curves": curves,
        "diagnostics": policy.diagnostics(),
    }
    if include_history:
        total = holding = lost = 0.0
        series = []
        for row in records:
            feedback = row.feedback
            total += row.total_cost
            holding += feedback.holding_cost
            lost += row.lost_sales_cost
            series.append({
                "period": feedback.period, "date": feedback.date.isoformat(),
                "inventory": feedback.ending_inventory, "ordered_qty": feedback.ordered_qty,
                "base_stock_level": feedback.base_stock_level, "demand_qty": row.demand_qty,
                "sales_qty": feedback.sales_qty, "lost_sales_qty": row.lost_sales_qty,
                "discarded_qty": feedback.discarded_qty, "period_cost": row.total_cost,
                "holding_cost": feedback.holding_cost, "lost_sales_cost": row.lost_sales_cost,
                "cumulative_cost": total, "cumulative_holding_cost": holding,
                "cumulative_lost_sales_cost": lost,
            })
        output["series"] = series
    return output


def fit_fixed_level(
    training: InventoryScenario, grid: tuple[float, ...],
    *, on_progress: Callable[[int, int], None] | None = None,
) -> float:
    """Select a constant level by full-trajectory cost on training data only."""
    if not grid:
        raise ValueError("the fitting grid must not be empty")
    completed = 0
    def training_cost(level):
        nonlocal completed
        cost = run_policy(
            training, FixedBaseStockPolicy(training.config, level), len(training.demand)
        )["total_cost"]
        completed += len(training.demand)
        if on_progress is not None:
            on_progress(completed, len(grid) * len(training.demand))
        return cost
    return min(grid, key=training_cost)


class ComparisonSettings(InventoryModel):
    hub_id: Identifier = "SYNTHETIC_HUB_1"
    sku_id: Identifier = "SYNTHETIC_SKU_1"
    unit: Identifier = "unit"
    currency: Identifier = "USD"
    seeds: Annotated[tuple[Annotated[int, Field(strict=True, ge=0)], ...], Field(min_length=1)] = (0, 1, 2, 3, 4)
    training_seed: Annotated[int, Field(strict=True, ge=0)] = 1000003
    cycles: PositiveInteger = 1000
    training_cycles: PositiveInteger = 100
    start_date: date = date(2023, 1, 1)
    demand_pattern: Annotated[tuple[Quantity, ...], Field(min_length=1)] = (9, 4, 1, 0, 6)
    noise_half_width: Quantity = 1.0
    max_inventory: PositiveQuantity = 10.0
    holding_cost_per_unit_period: Quantity = 1.0
    lost_sales_penalty_per_unit: Quantity = 1.0
    action_count: Annotated[int, Field(strict=True, ge=2, le=10001)] = 41
    practical_scale: PositiveQuantity = 0.25
    meta_c2: PositiveQuantity = 1.0
    modes: Annotated[tuple[Literal["episodic", "continuous"], ...], Field(min_length=1)] = ("episodic", "continuous")
    confidence_modes: Annotated[tuple[Literal["paper", "practical"], ...], Field(min_length=1)] = ("paper", "practical")
    checkpoint_interval: PositiveInteger = 50

    @property
    def total_steps(self) -> int:
        training = self.action_count * self.training_cycles * len(self.demand_pattern)
        evaluation = len(self.seeds) * (3 + len(self.confidence_modes)) * self.cycles * len(self.demand_pattern)
        return len(self.modes) * (training + evaluation)

    @model_validator(mode="after")
    def validate_experiment(self) -> ComparisonSettings:
        if len(set(self.seeds)) != len(self.seeds) or self.training_seed in self.seeds:
            raise ValueError("test seeds must be unique and distinct from training_seed")
        if len(set(self.modes)) != len(self.modes) or len(set(self.confidence_modes)) != len(self.confidence_modes):
            raise ValueError("modes and confidence_modes must be unique")
        if self.holding_cost_per_unit_period == self.lost_sales_penalty_per_unit == 0:
            raise ValueError("learning requires at least one positive unit cost")
        return self


@lru_cache(maxsize=128)
def _t_critical_95(sample_size: int) -> float:
    from scipy.stats import t
    return float(t.ppf(0.975, df=sample_size - 1))


def _stats(values: list[float]) -> tuple[float, float | None, float | None, float | None]:
    """Sample SD and two-sided Student-t CI of the mean across evaluation seeds."""
    mean = statistics.fmean(values)
    if len(values) < 2:
        return mean, None, None, None
    sd = statistics.stdev(values)
    margin = _t_critical_95(len(values)) * sd / math.sqrt(len(values))
    return mean, sd, mean - margin, mean + margin


def aggregate_runs(runs: list[dict]) -> tuple[list[dict], list[dict]]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for run in runs:
        groups[(run["mode"], run["policy"])].append(run)
    summaries, curves = [], []
    for (mode, policy), group in groups.items():
        mean_cost, sd_cost, lower, upper = _stats([row["total_cost"] for row in group])
        periods = group[0]["periods"]
        summaries.append({
            "mode": mode, "policy": policy, "information": group[0]["information"],
            "seed_count": len(group), "periods": group[0]["periods"],
            "mean_total_cost": mean_cost, "sd_total_cost": sd_cost,
            "ci95_total_cost_lower": lower, "ci95_total_cost_upper": upper,
            "mean_average_cost": mean_cost / periods,
            "sd_average_cost": sd_cost / periods if sd_cost is not None else None,
            "ci95_average_cost_lower": lower / periods if lower is not None else None,
            "ci95_average_cost_upper": upper / periods if upper is not None else None,
            "mean_holding_cost": statistics.fmean(row["holding_cost"] for row in group),
            "mean_lost_sales_cost": statistics.fmean(row["lost_sales_cost"] for row in group),
            "mean_average_inventory": statistics.fmean(row["average_inventory"] for row in group),
            "mean_fill_rate": statistics.fmean(row["fill_rate"] for row in group if row["fill_rate"] is not None)
            if any(row["fill_rate"] is not None for row in group) else None,
            "mean_rollout_seconds": statistics.fmean(row["rollout_seconds"] for row in group),
        })
        for index, point in enumerate(group[0]["curves"]):
            totals = [row["curves"][index]["cumulative_cost"] for row in group]
            mean_total, sd_total, lower, upper = _stats(totals)
            curves.append({"mode": mode, "policy": policy, "period": point["period"],
                           "seed_count": len(group),
                           "mean_cumulative_cost": mean_total, "sd_cumulative_cost": sd_total,
                           "ci95_cumulative_cost_lower": lower, "ci95_cumulative_cost_upper": upper,
                           "mean_average_cost": mean_total / point["period"],
                           "sd_average_cost": sd_total / point["period"] if sd_total is not None else None,
                           "ci95_average_cost_lower": lower / point["period"] if lower is not None else None,
                           "ci95_average_cost_upper": upper / point["period"] if upper is not None else None})
    return summaries, curves


def run_comparison(
    settings: ComparisonSettings,
    *, on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    """Compare policies within each physical model; never rank across disposal modes.

    Fixed/cyclic baselines get an independent full-demand training stream. Online
    learners cold-start and only see censored sales. This information advantage
    for pretrained baselines is retained and explicitly reported.
    """
    runs, fitted, test_data = [], [], []
    completed = 0
    def progress(done, total):
        if on_progress is not None:
            on_progress(completed + done, settings.total_steps)
    progress(0, 0)
    horizon = len(settings.demand_pattern) * settings.cycles
    for mode in settings.modes:
        config = InventoryConfig(
            hub_id=settings.hub_id, sku_id=settings.sku_id, unit=settings.unit, currency=settings.currency,
            cycle_length=len(settings.demand_pattern), mode=mode, initial_inventory=0,
            max_inventory=settings.max_inventory,
            holding_cost_per_unit_period=settings.holding_cost_per_unit_period,
            lost_sales_penalty_per_unit=settings.lost_sales_penalty_per_unit,
        )
        training = generate_synthetic_scenario(config, SyntheticDemandSpec(
            seed=settings.training_seed, cycles=settings.training_cycles,
            start_date=settings.start_date - timedelta(days=settings.training_cycles * config.cycle_length),
            demand_pattern=settings.demand_pattern, noise_half_width=settings.noise_half_width,
        ))
        grid = action_grid(config, settings.action_count)
        fixed_level = fit_fixed_level(training, grid, on_progress=progress)
        completed += len(grid) * len(training.demand)
        cyclic_levels = fit_cyclic_quantile(training, grid)
        fitted.append({"mode": mode, "fixed_level": fixed_level,
                       "cyclic_levels": list(cyclic_levels), "training_seed": settings.training_seed,
                       "training_start_date": training.demand[0].date.isoformat(),
                       "training_end_date": training.demand[-1].date.isoformat()})
        for seed in settings.seeds:
            scenario = generate_synthetic_scenario(config, SyntheticDemandSpec(
                seed=seed, cycles=settings.cycles, start_date=settings.start_date,
                demand_pattern=settings.demand_pattern, noise_half_width=settings.noise_half_width,
            ))
            fingerprint = hashlib.sha256(json.dumps(
                [record.model_dump(mode="json") for record in scenario.demand],
                sort_keys=True, separators=(",", ":"), allow_nan=False,
            ).encode()).hexdigest()
            if mode == settings.modes[0]:
                test_data.append({"seed": seed, "periods": horizon, "demand_fingerprint": fingerprint,
                                  "start_date": scenario.demand[0].date.isoformat(),
                                  "end_date": scenario.demand[-1].date.isoformat(),
                                  "demand_qty": sum(record.demand_qty for record in scenario.demand)})
            fixed = FixedBaseStockPolicy(config, fixed_level)
            cyclic = CyclicBaseStockPolicy(config, cyclic_levels)
            fixed.name = "fixed_training_fit"
            cyclic.name = "cyclic_training_quantile"
            fixed.information = cyclic.information = "independent_full_demand_training"
            policies: list[InventoryPolicy] = [NoReplenishmentPolicy(config), fixed, cyclic]
            for confidence_mode in settings.confidence_modes:
                learning = LearningSettings(
                    action_count=settings.action_count, confidence_mode=confidence_mode,
                    practical_scale=settings.practical_scale, meta_c2=settings.meta_c2,
                )
                policy_class = HQLPolicy if mode == "episodic" else MetaHQLPolicy
                policies.append(policy_class(config, horizon, learning))
            for policy in policies:
                runs.append({"seed": seed, "demand_fingerprint": fingerprint, **run_policy(
                    scenario, policy, settings.checkpoint_interval, on_progress=progress,
                )})
                completed += len(scenario.demand)
    summary, curves = aggregate_runs(runs)
    return {
        "experiment_version": "inventory-comparison-v1.1",
        "settings": settings.model_dump(mode="json"), "fitted_baselines": fitted, "test_data": test_data,
        "statistics": {"method": "student_t", "confidence_level": 0.95, "std_ddof": 1,
                       "replication_unit": "evaluation_seed", "training": "fixed_independent_stream",
                       "curve_intervals": "pointwise", "minimum_seeds": 2},
        "notes": [
            "Identical demand paths and initial stock for all policies within each mode/seed.",
            "All costs include initial learning, switching waits, and final partial episodes.",
            "Baseline training is a separate, earlier, full-demand synthetic stream; learners cold-start.",
            "Paper confidence formulas retain configurable C2 (not numerically specified in the paper).",
            "Practical confidence radii and finite grids do not inherit the paper's regret guarantee.",
            "Cyclic quantile is myopic, not an optimal cyclic oracle; no theoretical regret is reported.",
            "Cost SD is across test seeds; rollout time excludes independent baseline fitting.",
            "95% Student-t intervals estimate the mean across seeds, conditional on the fixed training stream.",
            "Intervals are approximate for non-normal costs; curve bands are pointwise, not simultaneous or prediction intervals.",
            "With one evaluation seed, sample SD and confidence limits are undefined (null).",
        ],
        "summary": summary, "curves": curves, "runs": runs,
    }


def save_comparison(result: dict, output_dir: str | Path, plot: bool = False) -> None:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "comparison.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    for key in ("summary", "curves"):
        with (directory / f"{key}.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(result[key][0]))
            writer.writeheader()
            writer.writerows(result[key])
    if plot:
        plot_comparison(result, directory / "comparison.png")


def plot_comparison(result: dict, path: str | Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    modes = result["settings"]["modes"]
    figure, axes = plt.subplots(1, len(modes), figsize=(7 * len(modes), 4.5), squeeze=False)
    for axis, mode in zip(axes[0], modes):
        policies = [row["policy"] for row in result["summary"] if row["mode"] == mode]
        for policy in policies:
            points = [row for row in result["curves"] if row["mode"] == mode and row["policy"] == policy]
            axis.plot([point["period"] for point in points],
                      [point["mean_average_cost"] for point in points], label=policy)
        axis.set(title=f"{mode}: mean over {len(result['settings']['seeds'])} seeds",
                 xlabel="Period (includes exploration and switching)", ylabel="Cumulative cost / periods (USD)")
        axis.grid(alpha=0.25)
        axis.legend(fontsize=8)
    figure.suptitle("Synthetic cyclic inventory: paired demand paths; pretrained baselines vs cold-start learners")
    figure.tight_layout()
    figure.savefig(path, dpi=160)
    plt.close(figure)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=1000)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    parser.add_argument("--training-cycles", type=int, default=100)
    parser.add_argument("--action-count", type=int, default=41)
    parser.add_argument("--confidence-mode", choices=["both", "paper", "practical"], default="both")
    parser.add_argument("--practical-scale", type=float, default=0.25)
    parser.add_argument("--meta-c2", type=float, default=1.0,
                        help="C2 in the paper's symbolic Meta-HQL confidence formula")
    parser.add_argument("--mode", choices=["both", "episodic", "continuous"], default="both")
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parents[3] / "output" / "inventory_comparison")
    parser.add_argument("--plot", action="store_true", help="Requires matplotlib (development dependency)")
    args = parser.parse_args(argv)
    try:
        settings = ComparisonSettings(
            cycles=args.cycles, seeds=tuple(args.seeds), training_cycles=args.training_cycles,
            action_count=args.action_count, practical_scale=args.practical_scale,
            meta_c2=args.meta_c2,
            modes=("episodic", "continuous") if args.mode == "both" else (args.mode,),
            confidence_modes=("paper", "practical") if args.confidence_mode == "both" else (args.confidence_mode,),
        )
        result = run_comparison(settings)
        save_comparison(result, args.output, plot=args.plot)
    except (ValueError, OSError, ImportError, OverflowError) as exc:
        parser.error(str(exc))
    print("mode,policy,mean_total_cost,sd_total_cost,mean_cost_per_period")
    for row in result["summary"]:
        print(f"{row['mode']},{row['policy']},{row['mean_total_cost']:.4f},"
              f"{row['sd_total_cost']:.4f},{row['mean_average_cost']:.4f}")
    print(f"Artifacts: {args.output.resolve()}")


if __name__ == "__main__":
    main()
