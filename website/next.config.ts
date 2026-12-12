import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  images: {
    qualities: [75, 85],
    // Permit content-version queries only for the approved local media directories.
    localPatterns: [
      { pathname: "/marketing/**" },
      { pathname: "/screenshots/**" },
      { pathname: "/**", search: "" },
    ],
    // Images uploaded in Super Admin › Website are served by the API (shown unoptimized, see CmsSections).
    remotePatterns: [new URL(`${(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/api\/v\d+\/?$/, "")}/uploads/**`)],
  },
  experimental: {
    optimizePackageImports: ["lucide-react"],
  },
  // Product pages live on the app domain (app.pesaa.io). Old links on the website domain keep working.
  async redirects() {
    const app = (process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000").replace(/\/+$/, "");
    return ["login", "register", "forgot-password", "reset-password", "dashboard"].map((p) => ({
      source: `/${p}`,
      destination: `${app}/${p}`,
      permanent: true,
    }));
  },
};

export default nextConfig;
