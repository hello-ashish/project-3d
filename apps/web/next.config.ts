import path from "path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.join(__dirname, "../../"),
  transpilePackages: [
    "@stark/shared-types",
    "@stark/scene-schema",
    "@stark/operation-schema",
  ],
};

export default nextConfig;
