"use client";

import InventoryView from "@/components/InventoryView";
import { useDeployedUIContext } from "@/lib/deployed-ui-bridge";

interface Context { scenarios: any[]; candidateHubs: any[]; preferredNetworkId?: string; sourceLabel?: string }
const standalone: Context = { scenarios: [], candidateHubs: [] };

export default function InventoryModule() {
  const { context, container } = useDeployedUIContext("inventory", standalone, true);
  return <div ref={container} className="bg-background p-4 text-foreground sm:p-6">
    {context ? <InventoryView key={context.preferredNetworkId || "standalone"} scenarios={Array.isArray(context.scenarios) ? context.scenarios : []}
      candidateHubs={Array.isArray(context.candidateHubs) ? context.candidateHubs : []}
      preferredNetworkId={context.preferredNetworkId} embedded sourceLabel={context.sourceLabel} />
      : <p role="status" className="p-6 text-sm text-slate-400">Loading inventory workspace…</p>}
  </div>;
}
