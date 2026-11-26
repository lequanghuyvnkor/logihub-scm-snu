"use client";
import NetworkMap, { type NetworkMapProps } from "./Map";
export default function MapViewer(props: NetworkMapProps) {
  return <div className="h-full w-full overflow-hidden rounded-xl border border-logihub-border"><NetworkMap {...props} /></div>;
}
