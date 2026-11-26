export const dynamic = "force-dynamic";

export function GET() {
  const config = {
    apiBaseUrl: (process.env.NEXT_PUBLIC_API_ORIGIN || "").replace(/\/+$/, ""),
    development: process.env.NODE_ENV === "development",
  };
  return new Response(`window.LOGIHUB_CONFIG = ${JSON.stringify(config)};`, {
    headers: { "Content-Type": "application/javascript; charset=utf-8", "Cache-Control": "no-store" },
  });
}
