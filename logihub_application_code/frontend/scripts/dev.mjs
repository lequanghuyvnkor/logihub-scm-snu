import { spawn } from "node:child_process";
import { watch } from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve, dirname } from "node:path";
import { buildDeployedUI } from "./build-deployed-ui.mjs";

const directory = resolve(dirname(fileURLToPath(import.meta.url)), "..");
await buildDeployedUI();
let pending;
const watcher = watch(resolve(directory, "public"), (_, name) => {
  if (name?.endsWith(".jsx")) {
    clearTimeout(pending);
    pending = setTimeout(() => buildDeployedUI().catch(error => console.error(error)), 150);
  }
});
const server = spawn(process.execPath, [resolve(directory, "node_modules/next/dist/bin/next"), "dev", ...process.argv.slice(2)], {
  cwd: directory, stdio: "inherit", windowsHide: true,
});
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => { watcher.close(); server.kill(); });
server.on("exit", code => { watcher.close(); process.exit(code ?? 0); });
