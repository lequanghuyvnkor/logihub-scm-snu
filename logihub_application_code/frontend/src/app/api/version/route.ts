import { createHash } from "node:crypto";
import { stat } from "node:fs/promises";
import { join } from "node:path";
import manifest from "../../../../deployed-ui-manifest.json";

export const dynamic = "force-dynamic";

export async function GET() {
  let version = process.env.VERCEL_GIT_COMMIT_SHA || manifest.upstream_commit;
  if (process.env.NODE_ENV === "development") {
    const names = [...manifest.files.filter(file => file.path.includes("/public/")).map(file => file.path.split("/").pop()!),
      "inventory-integration.jsx", "styles-inventory.css", "theme.js", "styles-theme.css"];
    const stamps = await Promise.all(names.map(async name => {
      const file = await stat(join(process.cwd(), "public", name));
      return `${name}:${file.mtimeMs}:${file.size}`;
    }));
    version = createHash("sha256").update(stamps.join("|")).digest("hex");
  }
  return Response.json({ version }, { headers: { "Cache-Control": "no-store" } });
}
