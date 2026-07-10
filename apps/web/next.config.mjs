/** @type {import('next').NextConfig} */
const nextConfig = {
  // Emit a self-contained production server (.next/standalone) so the prod
  // Docker image ships only the minimal runtime + the files it needs - no dev
  // compiler/watcher, no full node_modules. Ignored by `next dev`.
  output: "standalone",
  // Linting is run as its own CI step (`npm run lint`) so a lint backlog never
  // blocks a production build. Type errors are still a hard build failure, and
  // are additionally gated by the standalone `npm run type-check` step.
  eslint: {
    ignoreDuringBuilds: true,
  },
  typescript: {
    ignoreBuildErrors: false,
  },
  // In production the API (api-iscc) is PRIVATE - only the web app can reach it,
  // over the VNet. The browser must talk only to the web origin, so we transparently
  // proxy /api/* to the internal API. This keeps a single whitelisted URL (the web)
  // and never exposes the API publicly.
  //
  // `afterFiles` = these rewrites are evaluated AFTER filesystem routes, so the
  // existing route handlers (/api/auth for SSO, /api/cost, /api/agent) are matched
  // first and never shadowed; only un-handled /api/* paths fall through here.
  //
  // The destination is read from INTERNAL_API_BASE_URL at BUILD time (Next bakes
  // rewrite destinations into the routes manifest). It is ALSO provided as a runtime
  // app setting for the server-side proxy route handlers. In dev the var is unset,
  // so no proxy is added and the browser calls NEXT_PUBLIC_API_URL directly.
  async rewrites() {
    const internalApi = process.env.INTERNAL_API_BASE_URL?.replace(/\/$/, "");
    if (!internalApi) return [];
    return {
      afterFiles: [
        { source: "/api/:path*", destination: `${internalApi}/api/:path*` },
      ],
    };
  },
};

export default nextConfig;
