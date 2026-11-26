import { readFile, writeFile, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { resolve, dirname } from "node:path";

const directory = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(import.meta.url);

export async function buildDeployedUI() {
  const Babel = require(resolve(directory, "public/vendor/babel-7.29.0.min.js"));
  const html = await readFile(resolve(directory, "public/LogiHub.html"), "utf8");
  const names = [...html.matchAll(/src="compiled\/([a-z0-9-]+)\.js/g)].map(match => match[1]);
  if (names.length < 11) throw new Error("Deployed UI entry point is missing expected page modules");
  await mkdir(resolve(directory, "public/compiled"), { recursive: true });
  for (const name of names) {
    const source = await readFile(resolve(directory, `public/${name}.jsx`), "utf8");
    const code = Babel.transform(source, { presets: ["react"], sourceType: "script", filename: `${name}.jsx` }).code + "\n";
    const target = resolve(directory, `public/compiled/${name}.js`);
    const previous = await readFile(target, "utf8").catch(() => "");
    if (code !== previous) await writeFile(target, code);
  }
  return names.length;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  console.log(`Compiled ${await buildDeployedUI()} deployed UI modules`);
}
