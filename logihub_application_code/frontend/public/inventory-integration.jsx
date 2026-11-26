// Integration layer for the pinned Vercel UI and the existing compiled modules.
// Original page modules remain intact; messages are restricted to this origin/frame.
const { useEffect: useEffectModule, useMemo: useMemoModule, useRef: useRefModule, useState: useStateModule } = React;

const REGION_CENTERS_MODULE = {
  seoul: [37.5665,126.978], incheon: [37.4563,126.7052], gyeonggi: [37.4138,127.5183],
  gangwon: [37.8228,128.1555], chungbuk: [36.8,127.7], chungnam: [36.6588,126.6728],
  sejong: [36.48,127.289], daejeon: [36.3504,127.3845], jeonbuk: [35.7175,127.1449],
  jeonnam: [34.8679,126.991], gwangju: [35.1595,126.8526], gyeongbuk: [36.576,128.5056],
  daegu: [35.8711,128.6014], gyeongnam: [35.4606,128.2132], ulsan: [35.5389,129.3114],
  busan: [35.1796,129.0756], jeju: [33.4996,126.5312],
};
const SITE_CENTERS_MODULE = {
  H01:[37.5665,126.978], H02:[37.4563,126.7052], H03:[37.0084,127.2652], H04:[36.3504,127.3845],
  H05:[36.991,127.9259], H06:[37.3422,127.9201], H07:[35.1595,126.8526], H08:[35.9483,126.9578],
  H09:[35.8711,128.6014], H10:[35.1041,129.0413], H11:[35.2281,128.6811], H12:[33.4996,126.5312],
  WS01:[37.5565,126.938], WS02:[37.0084,127.2652], WS03:[37.4063,126.6352],
  WS04:[36.3604,127.3545], WS05:[35.0996,128.9614], WS06:[35.1795,126.8926],
};

function moduleHub(hub) {
  const id = hub.id || hub.hub_id;
  const position = Number.isFinite(Number(hub.lat)) && Number.isFinite(Number(hub.lon)) && hub.lat != null && hub.lon != null
    ? [Number(hub.lat), Number(hub.lon)] : SITE_CENTERS_MODULE[id] || REGION_CENTERS_MODULE[hub.region];
  return position ? { ...hub, id, name: hub.name || hub.company_name || id, lat: position[0], lon: position[1] } : null;
}

function inventoryContextForFlow(flow) {
  const data = window.API_STATE?.liveScenarios;
  const id = flow.selectedScenario || data?.recommended || (window.SCENARIOS || []).find(item => item.rank === 1)?.id || "S3";
  const live = data?.scenarios?.[id];
  const candidateHubs = (window.HUBS || []).map(moduleHub).filter(Boolean);
  const name = `${id} · Live optimized network`;
  const useLive = live?.status === "Optimal" && Array.isArray(live.opened_hubs) && live.opened_hubs.length > 0;
  return {
    scenarios: useLive ? [{ name, opened_hubs: live.opened_hubs, assignments: live.assignments || [] }] : [],
    candidateHubs,
    preferredNetworkId: useLive ? `custom:${name}` : /^S[0-8]$/.test(id) ? id : "S3",
    sourceLabel: useLive ? `${id} · live network allocation` : `${id} · catalog network, synthetic SKU demand`,
  };
}
window.inventoryContextForFlow = inventoryContextForFlow;

function EmbeddedModule({ module, payload, autoHeight = false, onHubClick, onRegionClick }) {
  const frame = useRefModule(null);
  const [height, setHeight] = useStateModule(900);
  const sendContext = () => {
    frame.current?.contentWindow?.postMessage({ type: "logihub:module-context", module, version: 1, payload }, location.origin);
    frame.current?.contentWindow?.postMessage({ type: "logihub:theme", version: 1, theme: window.LogiHubTheme?.get() || "light" }, location.origin);
  };
  useEffectModule(() => {
    const receive = event => {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow) return;
      const message = event.data;
      if (message?.module !== module || message.version !== 1) return;
      if (message.type === "logihub:module-ready") sendContext();
      if (autoHeight && message.type === "logihub:module-height" && Number.isFinite(message.payload)) {
        setHeight(Math.max(700, Math.min(20000, Math.ceil(message.payload))));
      }
      if (message.type === "logihub:hub-selected" && typeof message.payload === "string") onHubClick?.(message.payload);
      if (message.type === "logihub:region-selected" && typeof message.payload === "string") onRegionClick?.(message.payload);
    };
    window.addEventListener("message", receive);
    sendContext();
    return () => window.removeEventListener("message", receive);
  }, [module, payload, autoHeight, onHubClick, onRegionClick]);
  return <iframe ref={frame} title={module === "inventory" ? "Inventory and policy comparison" : "Interactive network map"}
    src={module === "inventory" ? "/inventory" : "/network-map"} onLoad={sendContext}
    className={module === "inventory" ? "inventory-module-frame" : "network-module-frame"}
    style={{ width: "100%", height: autoHeight ? height : "100%", border: 0, display: "block" }} />;
}

function PageInventory2({ navigate, flow }) {
  const [revision, setRevision] = useStateModule(0);
  useEffectModule(() => {
    const update = () => setRevision(value => value + 1);
    const events = ["logihub:backend-ready", "logihub:upload-done", "logihub:scenarios-updated"];
    events.forEach(name => window.addEventListener(name, update));
    return () => events.forEach(name => window.removeEventListener(name, update));
  }, []);
  const payload = useMemoModule(() => inventoryContextForFlow(flow), [flow.selectedScenario, revision]);
  return <div className="page inventory-page">
    <div className="page-head"><div className="page-eyebrow">Inventory · Online learning</div>
      <h1 className="page-title">Inventory & Policy Comparison</h1>
      <div className="page-sub">Single-warehouse inventory, HQL / Meta-HQL and paired baseline comparisons with mean cost, sample SD and 95% confidence intervals.</div>
    </div>
    <div className="inventory-module-shell"><EmbeddedModule module="inventory" payload={payload} autoHeight /></div>
    <div className="inventory-return"><button className="btn" onClick={() => navigate("overview")}>Back to overview</button>
      {flow.optimizationStatus === "done" && <button className="btn" onClick={() => navigate("map")}>Warehouse map</button>}
    </div>
  </div>;
}
window.PageInventory2 = PageInventory2;

// Extend navigation without renumbering or reordering the existing ten-step flow.
window.NAV_V2.push({ tier: "D", label: "Inventory", subtitle: "Learning & evaluation",
  items: [{ id: "inventory", num: "11", name: "Inventory", icon: "layers", optional: true }],
});

// Keep all original map inputs and callbacks while removing runtime tile dependency.
window.LegacyKoreaMap = window.KoreaMap;
window.KoreaMap = function LocalNetworkMap({ highlightRegions = {}, showHubs = true,
  hubs = window.HUBS.filter(hub => hub.status === "selected"), selectedHub = null, hubStatus = {},
  onRegionClick, onHubClick, flowLines = [], selectedRegion = null, legend = null }) {
  const normalized = (showHubs ? hubs : []).map(moduleHub).filter(Boolean);
  const lookup = Object.fromEntries([...(window.HUBS || []), ...hubs].map(moduleHub).filter(Boolean).map(hub => [hub.id, hub]));
  const assignments = flowLines.map(line => {
    const region = REGION_CENTERS_MODULE[String(line.regionId).toLowerCase()], hub = lookup[line.hubId];
    return region && hub ? { region_id: line.regionId, region_lat: region[0], region_lon: region[1],
      hub_id: hub.id, hub_lat: hub.lat, hub_lon: hub.lon } : null;
  }).filter(Boolean);
  const regions = (window.REGIONS || []).filter(region => highlightRegions[region.id] != null || selectedRegion === region.id).map(region => ({
    id: region.id, name: region.name, lat: REGION_CENTERS_MODULE[region.id]?.[0], lon: REGION_CENTERS_MODULE[region.id]?.[1],
    intensity: Number(highlightRegions[region.id] || 0),
  }));
  const payload = { result: { opened_hubs: normalized, assignments }, candidateHubs: [],
    selectedHubId: selectedHub, hubStatus, regions, selectedRegion };
  return <div className="local-map-shell"><EmbeddedModule module="map" payload={payload} onHubClick={onHubClick} onRegionClick={onRegionClick} />
    {legend && <div className="local-map-legend">{legend}</div>}
  </div>;
};
