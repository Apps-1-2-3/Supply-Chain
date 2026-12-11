import type { NextConfig } from 'next';
const config: NextConfig = {
  turbopack: { root: process.cwd() },
  experimental: { turbopackPluginRuntimeStrategy: 'workerThreads' },
};
export default config;
