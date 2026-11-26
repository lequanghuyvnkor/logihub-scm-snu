"""Run a fixed-base-stock demo, or use 'compare' to benchmark inventory learners."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .data import load_scenario
from .environment import InventoryEnvironment


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "compare":
        from .experiments import main as compare_main
        compare_main(sys.argv[2:])
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario", type=Path,
        default=Path(__file__).parent / "examples" / "synthetic_scenario.json",
    )
    parser.add_argument("--base-stock", type=float, default=8.0)
    parser.add_argument("--output", type=Path, help="Optional privileged evaluation log")
    args = parser.parse_args()

    try:
        scenario = load_scenario(args.scenario)
        env = InventoryEnvironment(scenario)
        while not env.done:
            env.step(args.base_stock)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    records = env.evaluation_history
    summary = {
        "source": scenario.source,
        "policy": "fixed_base_stock_demo",
        "mode": env.config.mode,
        "periods": len(records),
        "base_stock_level": args.base_stock,
        "currency": env.config.currency,
        "holding_cost": sum(row.feedback.holding_cost for row in records),
        "lost_sales_cost": sum(row.lost_sales_cost for row in records),
        "total_cost": sum(row.total_cost for row in records),
        "ending_inventory": env.observation.on_hand,
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(
                {"summary": summary, "scenario": scenario.model_dump(mode="json"),
                 "evaluation_history": [row.model_dump(mode="json") for row in records]},
                indent=2, allow_nan=False,
            ) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
