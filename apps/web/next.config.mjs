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
  // `afterFiles` rewrites run AFTER filesystem routes BUT BEFORE dynamic
  // (catch-all) route handlers. Our secret-injecting handlers - /api/cost,
  // /api/agent - and the /api/auth SSO handler are catch-all dynamic routes, so a
  // blanket `/api/:path*` rewrite would shadow them and strip the X-IAM-Secret
  // header (the API then returns 403). We therefore EXCLUDE those prefixes from
  // the proxy so they reach their handlers; every other /api/* path still proxies
  // transparently to the private API over the VNet.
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
        {
          source: "/api/:path((?!auth/|cost/|agent/).*)",
          destination: `${internalApi}/api/:path`,
        },
      ],
    };
  },
};

export default nextConfig;
