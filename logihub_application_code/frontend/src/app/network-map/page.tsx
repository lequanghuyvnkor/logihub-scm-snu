"use client";

import MapViewer from "@/components/MapViewer";
import { useDeployedUIContext } from "@/lib/deployed-ui-bridge";

interface Context {
  result?: any; candidateHubs?: any[]; selectedHubId?: string; hubStatus?: Record<string, string>;
  regions?: { id: string; name: string; lat: number; lon: number; intensity: number }[]; selectedRegion?: string;
}
const standalone: Context = {};

export default function NetworkMapModule() {
  const { context, send } = useDeployedUIContext("map", standalone);
  return <div className="h-screen w-full overflow-hidden">
    {context && <MapViewer result={context.result} candidateHubs={context.candidateHubs || []}
      selectedHubId={context.selectedHubId} hubStatus={context.hubStatus} regions={context.regions}
      selectedRegion={context.selectedRegion} fitContainer
      onHubSelect={id => send("logihub:hub-selected", id)} onRegionSelect={id => send("logihub:region-selected", id)} />}
  </div>;
}
