// Parity with the Python engine on thousands of generated cases: every detail
// of every finding (span, score, reasons, recognizer) and the masked output of
// every strategy. The cases are written by scripts/gen_parity.py.
import { describe, expect, it } from "vitest";
import { Analyzer, Masker } from "../src/index.js";
import { analyzerOverlap } from "../src/analyzer.js";
import {
  GOLDEN_KEY,
  STRATEGIES,
  analyzerOptions,
  parityData,
  utf16Index,
  type ParityCase,
} from "./support/cases.js";

const { meta, cases } = parityData();

function expectedFindings(c: ParityCase): unknown[] {
  return c.findings.map(([entity, start, end, score, reasons, recognizerId]) => ({
    entity,
    start: utf16Index(c.text, start),
    end: utf16Index(c.text, end),
    score,
    reasons,
    recognizerId,
  }));
}

describe("parity with Python", () => {
  it("shares the engine facts", () => {
    expect(new Analyzer().supportedEntities).toEqual(meta.entities);
    expect(analyzerOverlap()).toBe(meta.overlap);
    expect(cases.length).toBeGreaterThan(2000);
  });

  it.each(cases.map((c) => [c.id, c] as const))("%s", async (_id, c) => {
    const analyzer = new Analyzer(analyzerOptions(c.options));
    const found = analyzer.analyze(c.text).map((f) => ({
      entity: f.entity,
      start: f.start,
      end: f.end,
      score: f.score,
      reasons: [...f.reasons],
      recognizerId: f.recognizerId,
    }));
    expect(found).toEqual(expectedFindings(c));
    if (c.masked === undefined) return;
    for (const strategy of STRATEGIES) {
      const masker = new Masker({ analyzer, strategy, secret: GOLDEN_KEY });
      expect((await masker.maskAsync(c.text)).text, strategy).toBe(c.masked[strategy]);
    }
    const keep = new Masker({
      analyzer,
      strategy: "fake",
      secret: GOLDEN_KEY,
      keepCategories: true,
    });
    expect((await keep.maskAsync(c.text)).text, "fake_keep").toBe(c.masked.fake_keep);
  });
});
