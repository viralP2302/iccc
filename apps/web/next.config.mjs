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
};

export default nextConfig;
