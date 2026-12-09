import { defineConfig } from "tsup";

export default defineConfig({
  entry: ["src/index.ts"],
  format: ["esm"],
  target: "es2022",
  platform: "neutral",
  dts: true,
  minify: true,
  sourcemap: false,
  clean: true,
  treeshake: true,
});
