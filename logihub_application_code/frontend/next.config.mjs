/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    const upstream = (process.env.API_UPSTREAM_URL || process.env.NEXT_PUBLIC_API_URL ||
      (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "https://logihub-scm-snu.onrender.com")).replace(/\/+$/, "");
    return { fallback: [{ source: "/api/:path*", destination: `${upstream}/api/:path*` }] };
  },
  async redirects() {
    return [{ source: "/", destination: "/LogiHub.html", permanent: false }];
  },
};

export default nextConfig;
