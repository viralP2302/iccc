/** @type {import('next').NextConfig} */
const nextConfig = {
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
