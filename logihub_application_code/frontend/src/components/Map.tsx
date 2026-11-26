"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Focus, Minus, Plus, MapPin } from "lucide-react";
import basemap from "@/data/korea-map.json";

export interface NetworkMapProps {
  result?: any; candidateHubs?: any[]; selectedHubId?: string;
  onHubSelect?: (id: string) => void; compact?: boolean;
  fitContainer?: boolean; hubStatus?: Record<string, string>;
  regions?: { id: string; name: string; lat: number; lon: number; intensity: number }[];
  selectedRegion?: string; onRegionSelect?: (id: string) => void;
}
const WIDTH = 1000, HEIGHT = 680, SCALE = 4000;
const mercator = (lat: number) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
const project = (lon: number, lat: number): [number, number] => [
  WIDTH / 2 + (lon - 127.7) * Math.PI / 180 * SCALE,
  HEIGHT / 2 - (mercator(lat) - mercator(36)) * SCALE,
];
const validPosition = (lat: unknown, lon: unknown) =>
  typeof lat === "number" && typeof lon === "number" && Number.isFinite(lat) && Number.isFinite(lon)
  && Math.abs(lat) <= 85 && Math.abs(lon) <= 180;
const number = (value: number) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 }).format(value);

export default function Map({ result, candidateHubs = [], selectedHubId, onHubSelect, compact = false,
  fitContainer = false, hubStatus = {}, regions = [], selectedRegion, onRegionSelect }: NetworkMapProps) {
  const clipId = useId().replace(/:/g, "");
  const [camera, setCamera] = useState({ scale: 1, x: 0, y: 0 });
  const [selection, setSelection] = useState<string | null>(null);
  const [showCandidates, setShowCandidates] = useState(true);
  const drag = useRef<{ x: number; y: number; mapX: number; mapY: number } | null>(null);
  const opened = useMemo(() => new Set<string>((result?.opened_hubs || []).map((hub: any) => hub.id || hub.hub_id)), [result]);
  const hubs = useMemo(() => {
    const items = new globalThis.Map<string, any>();
    [...candidateHubs, ...(result?.opened_hubs || [])].forEach((hub: any) => {
      const id = hub.id || hub.hub_id;
      if (id && validPosition(hub.lat, hub.lon)) items.set(id, { ...hub, id, name: hub.name || hub.company_name || id });
    });
    return Array.from(items.values());
  }, [candidateHubs, result]);
  const assignments = useMemo(() => (Array.isArray(result?.assignments) ? result.assignments : [])
    .filter((row: any) => validPosition(row.region_lat, row.region_lon) && validPosition(row.hub_lat, row.hub_lon)), [result]);
  const signature = hubs.map(hub => `${hub.id}:${hub.lat}:${hub.lon}`).join("|") +
    assignments.map((row: any) => `${row.region_lat}:${row.region_lon}`).join("|");
  const reset = useCallback(() => {
    const points = [project(124.8, 33), project(130.7, 38.6), ...hubs.map(hub => project(hub.lon, hub.lat)),
      ...assignments.map((row: any) => project(row.region_lon, row.region_lat))];
    const xs = points.map(point => point[0]), ys = points.map(point => point[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    const scale = Math.min(2, (WIDTH - 100) / Math.max(1, maxX - minX), (HEIGHT - 110) / Math.max(1, maxY - minY));
    setCamera({ scale, x: WIDTH / 2 - (minX + maxX) / 2 * scale, y: HEIGHT / 2 - (minY + maxY) / 2 * scale });
  }, [hubs, assignments]);
  useEffect(() => { reset(); }, [signature]); // eslint-disable-line react-hooks/exhaustive-deps
  const zoom = (factor: number) => setCamera(previous => {
    const scale = Math.max(0.6, Math.min(8, previous.scale * factor));
    return { scale, x: WIDTH / 2 - (WIDTH / 2 - previous.x) * scale / previous.scale,
      y: HEIGHT / 2 - (HEIGHT / 2 - previous.y) * scale / previous.scale };
  });
  const focus = selectedHubId || selection;
  const focusedHub = hubs.find(hub => hub.id === focus);
  const paths = useMemo(() => basemap.countries.map(country => ({
    name: country.name,
    path: country.polygons.map(ring => ring.map((point, index) => {
      const [x, y] = project(point[0], point[1]);
      return `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ") + " Z").join(" "),
  })), []);

  return (
    <div style={{ background: "var(--map-water)" }} className={`relative isolate w-full overflow-hidden ${fitContainer ? "h-full" : compact ? "h-[300px]" : "h-full min-h-[540px]"}`} data-testid="network-map">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="xMidYMid meet" className="absolute inset-0 h-full w-full touch-none select-none outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
        role="group" aria-label="Interactive South Korea logistics network map" tabIndex={0}
        onKeyDown={event => {
          if (event.key === "+" || event.key === "=") zoom(1.3);
          if (event.key === "-") zoom(1 / 1.3);
          if (event.key === "Home") reset();
          if (event.key.startsWith("Arrow")) {
            event.preventDefault();
            const dx = event.key === "ArrowLeft" ? 30 : event.key === "ArrowRight" ? -30 : 0;
            const dy = event.key === "ArrowUp" ? 30 : event.key === "ArrowDown" ? -30 : 0;
            setCamera(previous => ({ ...previous, x: previous.x + dx, y: previous.y + dy }));
          }
        }}
        onPointerDown={event => {
          if (event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          drag.current = { x: event.clientX, y: event.clientY, mapX: camera.x, mapY: camera.y };
        }}
        onPointerMove={event => {
          if (!drag.current) return;
          const bounds = event.currentTarget.getBoundingClientRect();
          const ratio = Math.min(bounds.width / WIDTH, bounds.height / HEIGHT);
          setCamera(previous => ({ ...previous, x: drag.current!.mapX + (event.clientX - drag.current!.x) / ratio,
            y: drag.current!.mapY + (event.clientY - drag.current!.y) / ratio }));
        }} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}>
        <title>South Korea logistics network</title>
        <desc>Use plus and minus to zoom, drag or arrow keys to pan, and select a warehouse marker for details. The basemap is bundled locally.</desc>
        <defs><clipPath id={clipId}><rect width={WIDTH} height={HEIGHT} /></clipPath></defs>
        <g clipPath={`url(#${clipId})`}>
          <rect width={WIDTH} height={HEIGHT} fill="var(--map-water)" />
          <g transform={`translate(${camera.x} ${camera.y}) scale(${camera.scale})`}>
            {[33, 34, 35, 36, 37, 38, 39].map(lat => <path key={`lat${lat}`} d={`M${project(120, lat).join(",")} L${project(137, lat).join(",")}`} stroke="var(--map-grid)" strokeDasharray="3 8" vectorEffect="non-scaling-stroke" />)}
            {[124, 125, 126, 127, 128, 129, 130, 131, 132].map(lon => <path key={`lon${lon}`} d={`M${project(lon, 29).join(",")} L${project(lon, 43).join(",")}`} stroke="var(--map-grid)" strokeDasharray="3 8" vectorEffect="non-scaling-stroke" />)}
            {paths.map(country => <path key={country.name} d={country.path} fill={country.name === "South Korea" ? "var(--map-land)" : "var(--map-neighbor)"}
              stroke={country.name === "South Korea" ? "var(--map-border)" : "var(--map-neighbor-border)"} strokeWidth={1.1} vectorEffect="non-scaling-stroke" />)}
            {regions.filter(region => validPosition(region.lat, region.lon)).map(region => {
              const [x, y] = project(region.lon, region.lat), selected = region.id === selectedRegion;
              return <circle key={`demand-${region.id}`} cx={x} cy={y} r={(8 + Math.max(0, Math.min(1, region.intensity)) * 14) / camera.scale}
                fill={selected ? "#60a5fa" : "#2dd4bf"} fillOpacity={selected ? 0.5 : 0.18} stroke={selected ? "#93c5fd" : "#2dd4bf"}
                role="button" tabIndex={0} aria-label={`Select region ${region.name}`} className="cursor-pointer"
                onPointerDown={event => event.stopPropagation()} onClick={() => onRegionSelect?.(region.id)}
                onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onRegionSelect?.(region.id); } }}>
                <title>{region.name} · demand intensity {region.intensity.toFixed(2)}</title>
              </circle>;
            })}
            {basemap.regions.map(region => {
              const [x, y] = project(region.lon, region.lat);
              return <g key={region.id} pointerEvents="none"><circle cx={x} cy={y} r={2 / camera.scale} fill="#6a93a3" />
                {!compact && <text x={x + 5 / camera.scale} y={y - 5 / camera.scale} fontSize={10 / camera.scale} fill="var(--map-muted)">{region.id}</text>}</g>;
            })}
            {assignments.map((row: any, index: number) => {
              const from = project(row.region_lon, row.region_lat), to = project(row.hub_lon, row.hub_lat);
              return <path key={`lane${index}`} d={`M${from.join(",")} L${to.join(",")}`} stroke={row.distance_km > 200 ? "var(--map-far-lane)" : "var(--map-lane)"}
                strokeWidth={row.hub_id === focus ? 2.2 : 1.2} opacity={focus && row.hub_id !== focus ? 0.15 : 0.6}
                vectorEffect="non-scaling-stroke"><title>{row.region_id} → {row.hub_id}{Number.isFinite(row.distance_km) ? ` · ${number(row.distance_km)} km` : ""}</title></path>;
            })}
            {hubs.filter(hub => opened.has(hub.id) || showCandidates).map(hub => {
              const [x, y] = project(hub.lon, hub.lat);
              const active = opened.has(hub.id), selected = hub.id === focus;
              return <g key={hub.id} transform={`translate(${x} ${y})`} role="button" tabIndex={0} aria-label={`Select warehouse ${hub.name}`}
                className="cursor-pointer outline-none" onPointerDown={event => event.stopPropagation()}
                onClick={() => { setSelection(hub.id); onHubSelect?.(hub.id); }}
                onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setSelection(hub.id); onHubSelect?.(hub.id); } }}>
                <title>{hub.name} · {hub.id}</title>
                {selected && <circle r={16 / camera.scale} fill="#22d3ee22" stroke="#67e8f9" vectorEffect="non-scaling-stroke" />}
                <circle r={(active ? 7 : 4) / camera.scale} fill={selected ? "#fbbf24" : hubStatus[hub.id] === "overload" ? "#fb7185" : hubStatus[hub.id] === "underused" ? "#94a3b8" : active ? "var(--map-active)" : "#64748b"}
                  stroke={active ? "#e0fbff" : "#a3b5c5"} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
                {active && !compact && <text pointerEvents="none" x={11 / camera.scale} y={4 / camera.scale} fontSize={11 / camera.scale} fontWeight={600}
                  fill={selected ? "var(--map-far-lane)" : "var(--map-label)"} stroke="var(--map-water)" strokeWidth={3 / camera.scale} paintOrder="stroke">{hub.id}</text>}
              </g>;
            })}
          </g>
        </g>
      </svg>
      <div className="absolute left-4 top-4 rounded-xl border border-slate-600/50 bg-[#0c1d2b]/95 px-3 py-2 text-xs text-slate-200 shadow-lg">
        <div className="flex items-center gap-2 font-semibold"><MapPin className="h-3.5 w-3.5 text-cyan-300" />Korea network</div>
        <div className="mt-1 text-[11px] text-slate-400">{opened.size} selected · {assignments.length} allocations</div>
      </div>
      <div className="absolute right-4 top-4 flex flex-col overflow-hidden rounded-xl border border-slate-600/50 bg-[#0c1d2b]/95 text-slate-100 shadow-lg">
        <button type="button" aria-label="Zoom in" title="Zoom in" className="p-2.5 hover:bg-slate-700" onClick={() => zoom(1.3)}><Plus className="h-4 w-4" /></button>
        <button type="button" aria-label="Zoom out" title="Zoom out" className="border-y border-slate-600/50 p-2.5 hover:bg-slate-700" onClick={() => zoom(1 / 1.3)}><Minus className="h-4 w-4" /></button>
        <button type="button" aria-label="Reset map view" title="Reset map view" className="p-2.5 hover:bg-slate-700" onClick={reset}><Focus className="h-4 w-4" /></button>
      </div>
      {focusedHub && !compact && <div className="absolute bottom-12 left-4 max-w-[260px] rounded-xl border border-cyan-500/30 bg-[#0c1d2b]/95 p-4 shadow-xl">
        <p className="text-[10px] font-semibold uppercase tracking-widest text-cyan-300">{opened.has(focusedHub.id) ? "Selected network hub" : "Candidate hub"}</p>
        <h3 className="mt-1 text-sm font-semibold text-white">{focusedHub.name}</h3>
        <p className="mt-2 font-mono text-xs text-slate-400">{focusedHub.lat.toFixed(4)}° N · {focusedHub.lon.toFixed(4)}° E</p>
        <p className="mt-2 text-xs text-slate-300">{assignments.filter((row: any) => row.hub_id === focusedHub.id).length} displayed allocations</p>
      </div>}
      <div className="absolute bottom-0 flex w-full items-center justify-between gap-3 bg-[#0a1823]/95 px-4 py-2 text-[10px] text-slate-400">
        <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={showCandidates} onChange={event => setShowCandidates(event.target.checked)} className="accent-cyan-400" />Candidate hubs</label>
        <a href="https://www.naturalearthdata.com/" target="_blank" rel="noreferrer" className="hover:text-cyan-300">Natural Earth · local vector map</a>
      </div>
    </div>
  );
}
