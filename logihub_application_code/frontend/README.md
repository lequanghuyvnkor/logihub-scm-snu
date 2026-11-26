# LogiHub frontend

`/` redirects to `/LogiHub.html`, matching the Vercel entry point. This UI retains
the ten-step setup/decision/exploration flow and adds **Inventory** to the sidebar.
The previous Next.js dashboard, including uploads, analysis, saved scenarios and
its Inventory tab, remains at `/workbench`; both interfaces link to each other.

Run FastAPI from `../backend` with `python -m uvicorn main:app --port 8000`, then:

```sh
npm ci
npm run dev
```

Open http://localhost:3000. Both interfaces use `NEXT_PUBLIC_API_URL`, defaulting
to `http://localhost:8000`. Set it in `.env.local` before starting or building when
using another API. `/api/ui-config` exposes this public setting to the HTML shell.

## Inventory and map integration

`public/inventory-integration.jsx` adds the Inventory page and replaces the legacy
tile map with the bundled Natural Earth map. Same-origin iframe routes `/inventory`
and `/network-map` reuse the existing React components, API types and charts.
Versioned messages check both the sender origin and window. The Inventory iframe
resizes to its content, including expanded comparison results, on desktop/mobile.

Select a warehouse, eligible sample SKU, HQL/Meta-HQL, or **Compare policies**.
Comparisons accept 1–20 evaluation seeds and show mean costs, sample SD and 95%
Student-t confidence intervals; episodic and continuous modes remain separate.
All policies use the same demand path within each seed. A single seed has no
estimated SD/CI. Tables, pointwise CI bands, CSV and persisted job history use the
same implementation in both interfaces.

After running the live nine-scenario optimizer, the selected scenario's actual
opened hubs and allocations become a custom Inventory network. Before a live run,
the selected S0–S8 catalog network is used and labelled explicitly. SKU demand is
always synthetic, one warehouse/one SKU, zero lead time, measured in cases rather
than freight tons. Ineligible SKU allocations use the existing nearest eligible
warehouse rule.

`backend/deployed_ui_api.py` adds the status/defaults and three/nine-scenario batch
endpoints expected by the deployed UI. It calls the existing solvers. Default
freight demand is normalized to 80% of candidate capacity, as in the deployed
branch; the original `/api/load-mock-data` route stays available to the workbench.
An infeasible scenario remains infeasible and is excluded from recommendations.
Live scenarios survive reloads in the same browser tab; their dataset revision
must match the current API dataset before they are restored.

The imported onboarding/report pages retain their existing prototype behavior,
including the v2 upload slot preview. The workbench retains its live CSV uploader.

## Source and build

`deployed-ui-manifest.json` records the upstream baseline at commit
`76d4209a97c057bd6a5c06f0a186698dea40edf9`. All fifteen public source assets were
verified against the deployed Vercel site before integration. The recorded Git
blob hashes describe that baseline, rather than the subsequently integrated files.

Changes to upstream modules are limited to the entry HTML, API bridge, app/shell
v2, scenario selection in `pages-engine.jsx` and `pages-v2-decision.jsx`. Other
upstream pages, data and styles remain byte-identical; regression tests check this.
New integration code and responsive styles are in separate files. Existing local
source changes were backed up under `output/ui-sync/` before synchronization.

React and Babel runtime versions/integrity are pinned in
`public/vendor/runtime-manifest.json`. `scripts/vendor-deployed-ui.py` can fetch
those exact originals again and verifies their SHA-384 hashes. Normal builds use
these committed local files and need no CDN download. Babel compiles the eleven
JSX modules during `prebuild`, rather than in the browser. Development watches JSX
source and recompiles it; the HTML development poll reloads changed public assets.
Generated `public/compiled/` files are ignored by Git.

## Validation and deployment

From the repository root:

```sh
python -m pytest -q
```

From this folder:

```sh
npm run lint
npx tsc --noEmit
npm run test:e2e
npm run build
npm start
```

Browser tests use installed Google Chrome, cover both entry points and start local
servers when needed. `PLAYWRIGHT_CHANNEL` can select another installed channel.

For Vercel use this frontend folder as the project root, the Next.js preset, and
`npm run build`. Set `NEXT_PUBLIC_API_URL` to the externally hosted HTTPS FastAPI
URL in the deployment environment and rebuild after changing it. The HTML shell
and compiled Inventory use the same value. Backend API endpoints and its SQLite
job store must be deployed separately. Building locally does not publish to Vercel.
