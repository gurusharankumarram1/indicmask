// The golden corpus: every case must give exactly the expected findings, and
// the masking cases exactly the expected output of every strategy, as in Python.
import { describe, expect, it } from "vitest";
import { Analyzer, Masker } from "../src/index.js";
import {
  GOLDEN_KEY,
  STRATEGIES,
  analyzerOptions,
  goldenCases,
  utf16Index,
  type GoldenCase,
} from "./support/cases.js";

const cases = goldenCases();
const masked = cases.filter((c) => c.masked !== undefined);

function expected(c: GoldenCase): { entity: string; start: number; end: number; value: string }[] {
  return c.expect.map((item) => ({
    entity: item.entity,
    start: utf16Index(c.text, item.start),
    end: utf16Index(c.text, item.end),
    value: item.value,
  }));
}

describe("golden corpus", () => {
  it("has enough cases", () => {
    expect(cases.length).toBeGreaterThanOrEqual(500);
    expect(masked.length).toBeGreaterThanOrEqual(30);
  });

  it.each(cases.map((c) => [c.id, c] as const))("%s", (_id, c) => {
    const analyzer = new Analyzer(analyzerOptions(c.options));
    const found = analyzer.analyze(c.text).map((f) => ({
      entity: f.entity,
      start: f.start,
      end: f.end,
      value: f.valueIn(c.text),
    }));
    expect(found).toEqual(expected(c));
  });
});

describe("golden masked output", () => {
  it.each(masked.map((c) => [c.id, c] as const))("%s", async (_id, c) => {
    const analyzer = new Analyzer(analyzerOptions(c.options));
    const keepCategories = c.masker?.keep_categories ?? false;
    for (const strategy of STRATEGIES) {
      const masker = new Masker({ analyzer, strategy, secret: GOLDEN_KEY, keepCategories });
      const result = await masker.maskAsync(c.text);
      expect(result.text, strategy).toBe(c.masked?.[strategy]);
      if (strategy !== "hash" && strategy !== "fake") {
        expect(masker.mask(c.text).text, strategy).toBe(c.masked?.[strategy]);
      }
    }
  });
});
