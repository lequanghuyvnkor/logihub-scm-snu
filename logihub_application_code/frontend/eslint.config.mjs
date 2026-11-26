import nextVitals from "eslint-config-next/core-web-vitals";

export default [
  ...nextVitals,
  { ignores: [".next/**", "public/**", "node_modules/**", "next-env.d.ts"] },
  { rules: { "react/no-unescaped-entities": "off" } },
  {
    // Preserve the existing explicit state reconciliation; React Compiler is not enabled.
    files: ["src/components/InventoryView.tsx"],
    rules: { "react-hooks/set-state-in-effect": "off", "react-hooks/preserve-manual-memoization": "off" },
  },
  {
    files: ["src/components/AnalysisView.tsx", "src/components/Map.tsx", "src/lib/deployed-ui-bridge.ts"],
    rules: { "react-hooks/set-state-in-effect": "off" },
  },
];
