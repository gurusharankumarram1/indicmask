// The package has no runtime dependencies, and its source imports nothing but
// its own modules and the compiled-in spec.
import { readFileSync, readdirSync } from "node:fs";
import { describe, expect, it } from "vitest";
import * as api from "../src/index.js";

const pkg = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8")) as Record<
  string,
  unknown
>;

describe("package", () => {
  it("has zero runtime dependencies", () => {
    for (const field of [
      "dependencies",
      "peerDependencies",
      "optionalDependencies",
      "bundleDependencies",
    ]) {
      expect(pkg[field], field).toBeUndefined();
    }
  });

  it("imports only its own modules", () => {
    const folder = new URL("../src/", import.meta.url);
    for (const name of readdirSync(folder).filter((n) => n.endsWith(".ts"))) {
      const source = readFileSync(new URL(name, folder), "utf8");
      for (const match of source.matchAll(/^import[^"]*"([^"]+)"/gmu)) {
        expect(match[1], name).toMatch(/^\.\//u);
      }
    }
  });

  it("exports the documented API", () => {
    expect(Object.keys(api).sort()).toEqual([
      "Analyzer",
      "ConfigurationError",
      "Finding",
      "IndicMaskError",
      "InputTooLargeError",
      "Masker",
      "PLACEHOLDER_INSTRUCTION",
      "PrivacyProxy",
      "ProxyResult",
      "Session",
      "SpecValidationError",
      "VERSION",
    ]);
  });
});
