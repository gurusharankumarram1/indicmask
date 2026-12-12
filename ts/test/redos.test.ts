// Every recognizer, the word scan, names, transcripts and the normalizer stay
// fast on adversarial 100 KB inputs: a pattern that backtracks would not.
import { describe, expect, it } from "vitest";
import { Analyzer } from "../src/index.js";
import { defaultContextIndex } from "../src/context.js";
import { defaultNameFinder } from "../src/names.js";
import { PROFILES, normalize } from "../src/normalize.js";
import { builtinRecognizers } from "../src/recognizers.js";
import { Session } from "../src/session.js";
import { defaultTranscriptReader } from "../src/transcript.js";

const SIZE = 100_000;
const LIMIT_MS = 50;
const ADVERSARIAL: Record<string, string> = {
  digits: "9".repeat(SIZE),
  spaced_digits: "9 ".repeat(SIZE / 2),
  hyphen_digits: "98-".repeat(SIZE / 3),
  dotted_digits: "1.".repeat(SIZE / 2),
  double_separators: "9--".repeat(SIZE / 3),
  upper: "A".repeat(SIZE),
  upper_digits: "AB1".repeat(SIZE / 3),
  pan_prefix: "ABCPE1234".repeat(SIZE / 9),
  at_signs: "a@".repeat(SIZE / 2),
  local_parts: "a.".repeat(SIZE / 2) + "@",
  no_tld: "a@b.".repeat(SIZE / 4),
  glyphs: "9O".repeat(SIZE / 2),
  zero_width: "9​".repeat(SIZE / 2),
  months: "12 May ".repeat(SIZE / 7),
  plus_prefix: "+91 ".repeat(SIZE / 4),
  honorifics: "Mr ".repeat(SIZE / 3),
  names: "Name: Ravi ".repeat(SIZE / 11),
  number_words: "nau aath ".repeat(SIZE / 9),
  devanagari: "मेरा नाम ".repeat(SIZE / 9),
  placeholders: "<PHONE_".repeat(SIZE / 7),
};
const inputs = Object.entries(ADVERSARIAL);

/** Fastest of up to ten runs, stopping once one is under the limit. */
function bestMs(fn: () => unknown): number {
  let best = Infinity;
  for (let run = 0; run < 10 && best >= LIMIT_MS; run++) {
    const start = performance.now();
    fn();
    best = Math.min(best, performance.now() - start);
  }
  return best;
}

// Regression: several inputs are timed up to ten times each, which can take
// more than vitest's default 5 s per test on a busy machine. The time limit
// below only bounds the work; the timing checks inside the tests decide.
const SUITE_TIMEOUT_MS = 120_000;

describe("adversarial input", { timeout: SUITE_TIMEOUT_MS }, () => {
  it.each(builtinRecognizers().map((r) => [r.spec.id, r] as const))("%s", (_id, recognizer) => {
    for (const [name, text] of inputs) {
      expect(
        bestMs(() => recognizer.find(text)),
        name,
      ).toBeLessThan(LIMIT_MS);
    }
  });

  it("word scan, names and transcripts", () => {
    const index = defaultContextIndex();
    for (const [name, text] of inputs) {
      const hits = index.scan(text);
      expect(
        bestMs(() => index.scan(text)),
        `scan ${name}`,
      ).toBeLessThan(LIMIT_MS * 4);
      const names = bestMs(() => defaultNameFinder().find(text, hits.lowered, hits.items()));
      expect(names, `names ${name}`).toBeLessThan(LIMIT_MS * 4);
      const reader = defaultTranscriptReader();
      const spoken = bestMs(() => reader.find(text, hits.items(), "on", new Set(["PHONE"])));
      expect(spoken, `transcript ${name}`).toBeLessThan(LIMIT_MS * 4);
    }
  });

  it.each(PROFILES)("normalize %s", (profile) => {
    for (const [name, text] of inputs) {
      expect(
        bestMs(() => normalize(text, profile)),
        name,
      ).toBeLessThan(LIMIT_MS * 4);
    }
  });

  it("placeholder scans", () => {
    const session = new Session();
    expect(bestMs(() => session.unmask(ADVERSARIAL.placeholders!))).toBeLessThan(LIMIT_MS);
  });

  it("a whole analysis of every input finishes", () => {
    const analyzer = new Analyzer({ profile: "paranoid", transcript: "on" });
    for (const [name, text] of inputs) {
      expect(
        bestMs(() => analyzer.analyze(text)),
        name,
      ).toBeLessThan(2000);
    }
  });
});

function elapsedMs(fn: () => unknown): number {
  const start = performance.now();
  fn();
  return performance.now() - start;
}

/**
 * Whether `large` repeats of `unit` cost at most twice their share of `small` repeats.
 * Small and large runs alternate, so a busy machine slows both; it takes at least three
 * and at most ten pairs.
 */
function growsLinearly(
  work: (text: string) => unknown,
  unit: string,
  small: number,
  large: number,
): boolean {
  const smallText = unit.repeat(small);
  const largeText = unit.repeat(large);
  let smallMs = Infinity;
  let largeMs = Infinity;
  for (let pair = 0; pair < 10; pair++) {
    smallMs = Math.min(
      smallMs,
      elapsedMs(() => work(smallText)),
    );
    largeMs = Math.min(
      largeMs,
      elapsedMs(() => work(largeText)),
    );
    if (pair >= 2 && largeMs <= 2 * (large / small) * smallMs + 5) return true;
  }
  return false;
}

describe("growth", { timeout: SUITE_TIMEOUT_MS }, () => {
  it.each(["ph 98765.43210 ", "फोन ९८७६५ ४३२१० "])("many normalized findings: %s", (unit) => {
    const analyzer = new Analyzer();
    expect(growsLinearly((text) => analyzer.analyze(text), unit, 1_000, 4_000)).toBe(true);
  });

  it("rejects work that grows quadratically", () => {
    const quadratic = (text: string): number => {
      let count = 0;
      for (let i = 0; i < text.length / 8; i++) for (let j = 0; j < text.length / 8; j++) count++;
      return count;
    };
    expect(growsLinearly(quadratic, "abcd", 8_000, 32_000)).toBe(false);
  });
});
