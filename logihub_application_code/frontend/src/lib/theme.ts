"use client";

import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
declare global {
  interface Window { LogiHubTheme?: { get: () => Theme; set: (theme: Theme) => Theme } }
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    const update = () => setTheme(window.LogiHubTheme?.get() || (document.documentElement.dataset.theme === "dark" ? "dark" : "light"));
    update();
    window.addEventListener("logihub:theme-changed", update);
    return () => window.removeEventListener("logihub:theme-changed", update);
  }, []);
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    window.LogiHubTheme?.set(next);
  };
  return { theme, toggle };
}

const lightColors: Record<string, string> = {
  "#22d3ee": "#087c94", "#38bdf8": "#0369a1", "#7dd3fc": "#0369a1",
  "#fbbf24": "#a16207", "#34d399": "#047857", "#fb7185": "#be123c", "#a78bfa": "#7c3aed",
};
export const chartColor = (color: string, theme: Theme) => theme === "light" ? lightColors[color] || color : color;
