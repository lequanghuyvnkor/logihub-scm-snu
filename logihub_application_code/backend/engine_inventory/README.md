# Cyclic inventory simulation and learning

A standalone simulation foundation for Gong and Simchi-Levi's cyclic-demand
inventory setting. One hub, one SKU, daily periods, zero replenishment lead
time, and lost sales. Quantities may be fractional; all quantities use the
declared `unit`, and costs use `currency` per unit per day (holding) or per
unfulfilled unit (lost sales).

The engine includes episodic **HQL**, nondiscarding **Meta-HQL**, fixed/cyclic
base-stock baselines, and reproducible cost-comparison experiments. The original
demo still uses a fixed base-stock policy. A FastAPI adapter and the LogiHub
Inventory tab connect these learners to selectable network scenarios without
changing the single-hub, single-SKU physical model.

## Run

From the repository root, install the backend development requirements and run
the isolated inventory suite:

```powershell
python -m pip install -r logihub_application_code/backend/requirements-dev.txt
python -m pytest logihub_application_code/backend/tests -q
```

Run the example from the backend directory:

```powershell
cd logihub_application_code/backend
python -m engine_inventory --base-stock 8
python -m engine_inventory --base-stock 8 --output ../../output/inventory_demo.json

# Small comparison; use --help for parameters.
python -m engine_inventory compare --cycles 50 --seeds 0 1 --action-count 21

# 5,000 periods per run, ten paired test seeds, both models and confidence modes.
python -m engine_inventory compare --cycles 1000 --seeds 0 1 2 3 4 5 6 7 8 9 --plot
```

`--scenario` accepts another validated scenario JSON file. The checked-in example
contains 20 daily periods: four repetitions of a five-step demand distribution,
seed 42. Its true demands are **synthetic evaluator inputs**, not policy inputs.
The optional output includes the privileged demand and evaluation history.

## Input contract

The versioned contract is [inventory_contract.schema.json](../../../inventory_contract.schema.json)
at the repository root. It is independent of the existing locked engine
contract. Runtime models are in `schemas.py`; `load_scenario()` applies all
runtime checks. Unknown fields, negative/non-finite quantities, numeric strings,
nonzero lead times, and initial stock exceeding capacity are rejected.

- `schema_version`: `inventory-v1.0`; `source`: `synthetic`.
- `config`: one `hub_id`, one `sku_id`, units, `cycle_length`, `max_inventory`,
  `initial_inventory`, the two unit costs, and `mode`.
- `demand`: consecutive daily `{date, demand_qty}` records for this hub/SKU.
  The first record is cycle step 1; dates do not implicitly select a weekday.
- Optional `generation`: seed, start date, cycle count, a `demand_pattern` with
  exactly H entries, and `noise_half_width`. The generator independently draws
  `max(0, pattern[h] + Uniform(-noise, noise))` with a local RNG. Clipping means
  the pattern is not necessarily the mean demand. This is not an exact
  reproduction of the paper's numerical experiment.

Cross-field checks (consecutive dates, initial stock bound, generation pattern
length/start/horizon) run in Python in addition to JSON Schema validation.
`scenario_json_schema()` exports the schema; regenerate the root JSON file
when the input models change.

## Period mechanics

The action is a **base-stock level**, not an order quantity. With starting
inventory x, action b, demand D, and known unit costs o and p:

```text
ordered_qty         = max(0, b - x)
available_inventory = max(x, b)             # replenishment arrives immediately
sales_qty           = min(available_inventory, D)
leftover_inventory  = available_inventory - sales_qty
lost_sales_qty      = D - sales_qty
holding_cost        = o * leftover_inventory
true_total_cost     = holding_cost + p * lost_sales_qty
observable_pseudo_cost = holding_cost - p * sales_qty
```

The target must be finite and between zero and `max_inventory`. A target below
current stock places no order and does not remove inventory. Invalid actions
leave the current period, stock, and history unchanged.

- `continuous`: carry leftovers into the next period, including cycle boundaries.
- `episodic`: at every H-th period, charge holding on leftovers, then discard them
  with zero salvage value. The next period starts with zero stock. The ledger
  retains both the pre-disposal leftover and post-disposal ending inventory.

Stopping at a partial cycle does not trigger disposal. `reset()` explicitly
restarts the whole experiment, clears its history, and replays the same demands.
After the last step, the observation has `done=True`, `date=None`, and the final
physical stock; another step raises `RuntimeError`.

## Policy and evaluation boundary

```python
from engine_inventory import InventoryEnvironment, load_scenario

scenario = load_scenario("engine_inventory/examples/synthetic_scenario.json")
env = InventoryEnvironment(scenario)
observation = env.observation
while not observation.done:
    result = env.step(base_stock_level=8.0)
    observation = result.observation
    feedback = result.feedback

# Experiment-driver access only:
evaluation = env.evaluation_history
```

A policy receives only the safe configuration, observation, and feedback.
Do not pass it the scenario, environment, or evaluation log. `step()` never
returns true demand, unmet demand, true total cost, or a true-stockout flag.
Exact depletion and unobserved excess demand give identical policy observations.
The pseudo-cost differs from true cost by `-p * D`, independent of the action.
The feedback retains costs in their declared units; the learners internally
normalize reward as `(o*M - pseudo_cost) / ((o+p)*M)`, which lies in [0, 1].

`evaluation_history` is an immutable snapshot of completed steps for the driver,
including true demand, lost sales, and true cost. Python attribute privacy is not
a security boundary against hostile policy code.

## Learners

Sources: [published paper, Algorithms 1–2](https://doi.org/10.1287/mnsc.2023.4947)
and [online appendices A/C](https://pubsonline.informs.org/doi/suppl/10.1287/mnsc.2023.4947/suppl_file/mnsc.2023.4947.sm1.pdf).

- `HQLPolicy` requires episodic mode and zero initial inventory. It chooses the
  largest remaining action, or orders nothing if existing inventory is larger.
  At the end of a full episode it performs backward Q updates with
  `alpha_k=(H+1)/(H+k)` and eliminates actions outside the confidence bound.
  Counterfactual trajectories use only censored sales. If excess stock makes
  the next running set infeasible, they simulate no-order periods until a
  feasible stopping time tau, then bootstrap V_tau. They do not bootstrap an
  untrained value at an infeasible intermediate state.
- `MetaHQLPolicy` requires continuous mode. Each of its H independent learners
  starts at a different original-calendar phase. It plays each surviving arm
  for blocks of 1, 2, 4, ... episodes. Switching waits for both the right calendar
  phase and sufficiently low stock, without discarding physical inventory.
  Other stages' action sets are capped at the first stage's upper level. If
  capping would remove an entire interval, its boundary action is retained.
  Arm elimination uses empirical mean **realized episode rewards**, as defined
  in Appendix C, rather than the maximum optimistic Q estimate.

Only completed H-period episodes update Q-values. Costs from incomplete final
episodes and switching waits still count in evaluation. A new policy instance
is required for each rollout; `act`/`observe` calls must alternate in time order.
Both costs cannot be zero when constructing a learner.

```python
from engine_inventory import (
    HQLPolicy, InventoryConfig, LearningSettings, SyntheticDemandSpec,
    generate_synthetic_scenario,
)
from engine_inventory.experiments import run_policy

scenario = generate_synthetic_scenario(
    InventoryConfig(hub_id="H1", sku_id="SKU1", cycle_length=5,
                    max_inventory=10, mode="episodic"),
    SyntheticDemandSpec(demand_pattern=(9, 4, 1, 0, 6), cycles=100),
)
policy = HQLPolicy(scenario.config, horizon=len(scenario.demand), settings=LearningSettings(
    action_count=41, confidence_mode="practical", practical_scale=0.25,
))
result = run_policy(scenario, policy)
```

### Confidence modes and discretization

Policy constructors default to `paper`; the comparison command runs **both**:

- `paper`: `CB1=8*sqrt(9*H^5*log(A*T)/(k-1))`, infinite for k=1, and
  `CB2=2*C2*sqrt(H^7*log(T)/K)`. Here k is a local HQL episode and K is a
  completed-episode count for an arm. The paper leaves C2 symbolic; expose it
  through `meta_c2` / `--meta-c2` (default 1). Eliminate an arm when the gap
  exceeds twice CB2 at a completed meta phase.
- `practical`: `CB1=scale*sqrt(log(A*T)/(k-1))` and
  `CB2=scale*H*sqrt(log(H*T)/K)`, with the same infinite first-episode CB1.
  The preset scale is 0.25. These are empirical confidence radii, not the
  paper's finite-sample guarantees. The report preserves the selected settings.

Logarithms are floored at 1 for degenerate tiny experiments. The action grid is
explicitly `action_count` equally spaced points including 0 and capacity, not
the theoretical T-squared discretization. Neither a coarse grid nor practical
radii establish the paper's continuous-action regret guarantee. Conservative
paper radii can leave all actions/arms active at a horizon of 5,000 periods;
this behavior is retained in the comparison rather than hidden.

## Baselines and experiment protocol

`FixedBaseStockPolicy`, `CyclicBaseStockPolicy`, and `NoReplenishmentPolicy` also
implement `act`/`observe`. The comparison includes:

- `no_replenishment`: place no new orders.
- `fixed_training_fit`: choose the lowest-cost constant grid level on a separate
  earlier synthetic training stream, simulating the same physical model.
- `cyclic_training_quantile`: fit a myopic newsvendor quantile separately for
  each phase using that training stream, then round up to a grid level. This
  is a heuristic, not an optimal cyclic oracle.
- `hql_paper` / `hql_practical` in episodic mode, or `meta_hql_paper` /
  `meta_hql_practical` in continuous mode.

Training seed 1000003 is disjoint from the unique test seeds. Training data
ends before the test start date. Fitted baselines get past **full-demand** data;
online learners cold-start with **censored** feedback. This baseline information
advantage is explicitly labeled. No policy is fitted to test demand. Every
policy in a given mode/seed gets the identical generated demand path, zero
initial stock, and the same costs and capacity. Results are grouped by physical
model; episodic and nondiscarding policies are not ranked together.

Default demand is clipped independent uniform noise of half-width 1 around
`[9, 4, 1, 0, 6]`, H=5, capacity 10, and o=p=1. It is this repository's synthetic
case, not an exact replication of the paper's discretely generated noise.

The command writes to `output/inventory_comparison/` at the repository root:

- `comparison.json`: settings, fitted levels, per-seed metrics, learning and
  switching diagnostics, and aggregate results.
- `summary.csv`: mean total cost, sample SD across seeds, average cost, holding
  and lost-sales costs, fill rate, and rollout time (excluding baseline fitting).
- `curves.csv`: mean cumulative/average costs, including exploration, switching,
  and partial final episodes.
- `comparison.png` with `--plot`: separate average-cost panels for each model.

These are cost comparisons against baselines, not theoretical regret estimates.
Use `--mode continuous` or `--confidence-mode paper` to restrict the comparison.

## FastAPI and dashboard

Start the API from `logihub_application_code/backend` with
`python -m uvicorn main:app --host 127.0.0.1 --port 8000`, then start the frontend
from `logihub_application_code/frontend` with `npm run dev`. Open
`http://localhost:3000` and select **Inventory**. This tab works before a network
CSV upload. `NEXT_PUBLIC_API_URL` can override the frontend's default API URL
(`http://localhost:8000`).

The setup offers a network, warehouse, compatible sample SKU, HQL/Meta-HQL,
number of five-day cycles, seed, and paper/practical confidence formulas. HQL
uses episodic disposal; Meta-HQL carries stock forward. Results show closing
stock (after any disposal), target levels, received orders, demand, fulfilled
demand, and daily or cumulative holding/lost-sales costs. The CSV export
includes every daily evaluator record, including lost sales and disposal.
True demands are for evaluation and charting; they are not passed to learners.
Recent results can be restored after reload, including their network snapshot
and original settings. Learners start fresh on every new run.

Select **Compare policies** to run all baselines with the current network,
warehouse, SKU, cycles, evaluation seeds, and confidence mode. The test stream
for each seed is identical across all eight evaluations, including across modes:

- **Episodic:** HQL, no replenishment, fitted fixed base stock, cyclic quantile.
  Every policy discards leftovers at the end of a five-day cycle.
- **Continuous:** Meta-HQL and the same three baselines, all carrying stock
  forward without cycle-end disposal.

Each mode has its own table of mean total/daily cost, sample SD, 95% CI of
mean total cost, holding cost, lost-sales cost, fill rate, and average stock.
The mean cost curves support optional pointwise confidence bands, in cumulative
or average-per-day units. Highlighted lowest means are calculated within a
mode and do not establish statistical significance. CSV export includes both
modes with explicit `mode`, `seed_count`, SD, and lower/upper CI columns, plus
evaluation/training seed and confidence-method metadata.

Enter 1–20 unique integer evaluation seeds separated by commas or spaces; the
default is `0, 1, 2, 3, 4`. A comparison allows at most 5,000 combined
seed-cycles (`number_of_seeds * cycles`). Each seed starts every policy with
zero stock and its own shared demand path. Progress counts all rollouts plus
baseline fitting. Histories retain the seed list and a demand fingerprint for
each seed. Older single-seed histories remain viewable.

For n >= 2 evaluation seeds, the reported sample SD uses n−1 in the denominator
and the two-sided mean interval is:

```text
mean_cost ± t.ppf(0.975, df=n-1) * sample_sd / sqrt(n)
```

This follows the [NIST mean-confidence-interval definition](https://www.itl.nist.gov/div898/handbook/eda/section3/eda352.htm),
using [SciPy's Student-t quantile](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.t.html).
The sampling unit is an evaluation seed, not a day or policy. Statistics are
never pooled across policies or physical modes. They are conditional on the
fixed independent training stream and do not include baseline fitting
uncertainty. Student-t coverage is approximate for non-normal seed totals;
curve intervals are pointwise, not simultaneous or prediction intervals.
Negative lower bounds are retained. With n=1, SD and CI are undefined (`null`
in API data, blank cells in CSV, unavailable in the UI), rather than reported as zero.

Fixed/cyclic baselines are fitted on an independent full-demand synthetic stream
ending before evaluation begins. Training cycles (2–100, default 50) and seed
(default 1000003) are editable; the training seed must differ from every evaluation
seed. Baselines are fitted once per physical mode and reused across test seeds.
Learners still cold-start using censored sales. Fitted levels, training
dates, and a SHA-256 identifier of the shared evaluation demand are recorded in
the result. This comparison measures simulated costs, not theoretical regret.

### Network and SKU data

- `network.py` loads S0–S8 from the tracked candidate/selected-hub mock CSVs.
  Warehouses constrain SKU choices using their eligible product families.
- Four explicitly synthetic SKU templates cover packaged goods, electronics,
  industrial goods, and e-commerce. They define case-based capacity, costs,
  and a five-day demand distribution; these are not measured SKU histories.
- Regional freight quantities provide normalized allocation weights, not a
  conversion from tons to cases. For precomputed networks, each region is
  assigned to the nearest SKU-compatible open warehouse using great-circle
  distance. The selected warehouse's share scales the synthetic SKU demand.
- Newly saved optimizer scenarios pass their open hubs and regional flow
  snapshot into the API. Eligible flow splits determine warehouse shares;
  regions without eligible flows fall back to the nearest compatible hub.
  The snapshot stays fixed throughout a run. Reopening an older run restores
  that run's snapshot even if a scenario with the same name was later changed.

Inventory capacity and costs are independent of freight throughput, network
opening costs, and transport costs. This integration does not jointly optimize
facility placement and replenishment, or simulate stock transfers between hubs.

### Endpoints and persistence

| Endpoint | Result |
| --- | --- |
| `GET /api/inventory/catalog` | Networks, warehouses, SKU templates, regional weights |
| `POST /api/inventory/runs` | HTTP 202 with an asynchronous run and its validated context |
| `GET /api/inventory/runs` | Ten recent runs, without full time series |
| `GET /api/inventory/runs/{uuid}` | Status, progress, settings, context, and completed results |
| `POST /api/inventory/comparisons` | HTTP 202 with a paired comparison job |
| `GET /api/inventory/comparisons` | Ten recent comparisons, without full results |
| `GET /api/inventory/comparisons/{uuid}` | Comparison progress, separate mode summaries, curves, and per-policy results |

Responses use `{"status":"success","data":...}`. For example, submit:

```json
{
  "network_id": "S3",
  "hub_id": "GG_METRO",
  "sku_id": "DEMO_FMCG",
  "policy": "meta_hql",
  "cycles": 60,
  "seed": 42,
  "action_count": 41,
  "confidence_mode": "practical"
}
```

Input is validated by `InventoryRunRequest`; incompatible warehouse/SKU
combinations return 422. Runs are bounded to 2–1,000 cycles (10–5,000 periods)
and 5–101 grid actions. The local service has two worker threads and at most
eight pending/running jobs; a full queue returns 429. Poll the UUID endpoint
until status is `completed` or `failed`. Missing UUIDs return 404.

Comparison POST bodies use the same selection fields without `policy`, plus
optional `training_cycles`, `training_seed`, and `seeds` (a list of 1–20 unique
integers from 0 to 2147483647). Without `seeds`, the existing scalar `seed`
request still runs one evaluation seed. With a list, its first element sets
the generation-template `seed`; if both are supplied they must agree.
Comparison results v1.1 include statistical-method metadata and pointwise CI
bounds in summaries and curves. The response's `kind` is
`comparison` (`simulation` for individual runs). Both kinds share the bounded
queue, while list/UUID endpoints keep their histories separate. Comparison
progress counts simulated policy periods, including fitting the fixed baseline
over the action grid. SQLite progress is batched to avoid writing every plotted
day. Cost curves include only evaluation costs. `config_by_mode` records the
two physical configurations; the inherited `config` is the demand-generation
template. Existing simulation databases are migrated without losing results.

`service.py` stores requests, immutable contexts, progress, and results in
`output/inventory_runs/runs.sqlite3` (gitignored, SQLite WAL). Completed results
survive API restarts. Interrupted jobs with no progress for ten minutes become
failed instead of remaining stuck in the UI. This thread-backed queue is for
the local app; multiple API processes would need a shared worker queue.

Backend API tests use temporary databases and check both learners, validation,
allocation conservation, flow snapshots, queue limits, persistence, and daily
stock/cost ledgers. Frontend tests run the real API and browser, including
optimizer-to-inventory handoff, CSV/history, the local map, and mobile charts:

```powershell
cd logihub_application_code/frontend
npm run test:e2e
```

The tests use an installed Google Chrome by default; set `PLAYWRIGHT_CHANNEL`
to `msedge` to use installed Microsoft Edge. They start the local API and
frontend if those ports are unused, and reuse existing servers otherwise.
