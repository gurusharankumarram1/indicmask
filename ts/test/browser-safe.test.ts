// The library source must run in browsers, so it may not use Node.js modules or
// globals. These tests prove the lint rules catch that and apply to src/ only.
import { fileURLToPath } from "node:url";
import { ESLint, type Linter } from "eslint";
import tseslint from "typescript-eslint";
import { describe, expect, it } from "vitest";
import browserSafeRules from "../eslint.browser-safe.json" with { type: "json" };

const tsRoot = fileURLToPath(new URL("..", import.meta.url));

function probe(): ESLint {
  return new ESLint({
    cwd: tsRoot,
    overrideConfigFile: true,
    overrideConfig: [
      {
        files: ["**/*.ts"],
        languageOptions: { parser: tseslint.parser },
        rules: browserSafeRules as unknown as Linter.RulesRecord,
      },
    ],
  });
}

async function ruleIds(code: string): Promise<string[]> {
  const [result] = await probe().lintText(code, { filePath: "src/probe.ts" });
  return (result?.messages ?? []).map((m) => m.ruleId ?? "fatal");
}

describe("browser-safe source rules", () => {
  it.each([
    ['import { readFileSync } from "node:fs";\nexport const r = readFileSync;', "imports"],
    ['import path from "path";\nexport const p = path;', "imports"],
    ['export { join } from "node:path";', "imports"],
    ["export const env = process.env;", "globals"],
    ['export const b = Buffer.from("x");', "globals"],
    ["export const d = __dirname;", "globals"],
    ['export const m = require("x") as unknown;', "globals"],
    ['export const m = import("node:fs");', "syntax"],
  ])("rejects %j", async (code, kind) => {
    expect(await ruleIds(code)).toContain(`no-restricted-${kind}`);
  });

  it("accepts web-standard code", async () => {
    const code = "export const c = globalThis.crypto;\nexport const t = new TextEncoder();";
    expect(await ruleIds(code)).toEqual([]);
  });

  // Loading the full ESLint configuration can take several seconds on a busy machine.
  it("applies to library source but not to tests", { timeout: 30_000 }, async () => {
    const eslint = new ESLint({ cwd: tsRoot });
    const src = (await eslint.calculateConfigForFile("src/index.ts")) as {
      rules: Record<string, unknown>;
    };
    const test = (await eslint.calculateConfigForFile("test/version.test.ts")) as {
      rules: Record<string, unknown>;
    };
    for (const rule of Object.keys(browserSafeRules)) {
      expect(src.rules[rule], rule).toBeDefined();
      expect(test.rules[rule], rule).toBeUndefined();
    }
  });
});
