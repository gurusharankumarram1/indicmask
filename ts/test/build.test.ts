// The minified bundle keeps the public names of the error classes.
import { mkdtempSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { build } from "tsup";
import { afterAll, describe, expect, it } from "vitest";

const SOURCE = fileURLToPath(new URL("../src/index.ts", import.meta.url));
const ERRORS = [
  "IndicMaskError",
  "InputTooLargeError",
  "ConfigurationError",
  "SpecValidationError",
];
const folder = mkdtempSync(join(tmpdir(), "indicmask-build-"));

afterAll(() => {
  rmSync(folder, { recursive: true, force: true });
});

describe("minified bundle", { timeout: 60_000 }, () => {
  it("keeps the names of the error classes", async () => {
    await build({
      entry: { indicmask: SOURCE },
      format: ["esm"],
      platform: "neutral",
      target: "es2022",
      minify: true,
      outDir: folder,
      dts: false,
      silent: true,
      config: false,
    });
    const file = readdirSync(folder).find((name) => /^indicmask\.m?js$/u.test(name));
    const bundle = (await import(pathToFileURL(join(folder, file!)).href)) as Record<
      string,
      new (message: string) => Error
    >;
    for (const name of ERRORS) {
      expect(new bundle[name]!("x").name).toBe(name);
    }
  });
});
