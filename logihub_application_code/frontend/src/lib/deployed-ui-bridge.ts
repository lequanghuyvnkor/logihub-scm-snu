"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Same-origin messages are the only boundary between the deployed shell and compiled modules. */
export function useDeployedUIContext<T>(module: "inventory" | "map", fallback: T, autoHeight = false) {
  const [context, setContext] = useState<T | null>(null);
  const container = useRef<HTMLDivElement>(null);
  const send = useCallback((type: string, payload: unknown) => {
    if (window.parent !== window) window.parent.postMessage({ type, module, version: 1, payload }, window.location.origin);
  }, [module]);

  useEffect(() => {
    if (window.parent === window) { setContext(fallback); return; }
    const receive = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== window.parent) return;
      const message = event.data;
      if (message?.type === "logihub:module-context" && message.version === 1 && message.module === module
          && message.payload && typeof message.payload === "object") setContext(message.payload as T);
    };
    window.addEventListener("message", receive);
    send("logihub:module-ready", null);
    return () => window.removeEventListener("message", receive);
  }, [module, fallback, send]);

  useEffect(() => {
    if (!autoHeight || !context || !container.current) return;
    const report = () => send("logihub:module-height", Math.ceil(container.current!.getBoundingClientRect().height) + 2);
    const observer = new ResizeObserver(report);
    observer.observe(container.current);
    report();
    return () => observer.disconnect();
  }, [autoHeight, context, send]);

  return { context, container, send };
}
