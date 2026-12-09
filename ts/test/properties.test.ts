// Property tests: valid identifiers in random text are found, unmask undoes
// mask, fakes are valid and differ, text outside findings is unchanged,
// offsets are valid, and streaming equals whole-text analysis.
import fc from "fast-check";
import { expect, it } from "vitest";
import { Analyzer, Masker, Session } from "../src/index.js";
import { canonical } from "../src/canonical.js";
import { VALIDATORS, gstinCheckChar, luhnValid, verhoeffValid } from "../src/validators.js";

const SECRET = "property-tests-secret-key-0123456789abcdef";
const analyzer = new Analyzer();
const digit = fc.constantFrom(...Array.from("0123456789"));
const upper = fc.constantFrom(...Array.from("ABCDEFGHIJKLMNOPQRSTUVWXYZ"));
const digits = (n: number): fc.Arbitrary<string> =>
  fc.array(digit, { minLength: n, maxLength: n }).map((d) => d.join(""));
const letters = (n: number): fc.Arbitrary<string> =>
  fc.array(upper, { minLength: n, maxLength: n }).map((d) => d.join(""));

function withCheck(body: string, valid: (s: string) => boolean): string {
  return body + Array.from("0123456789").find((d) => valid(body + d))!;
}

const IDS: Record<string, fc.Arbitrary<string>> = {
  AADHAAR: fc
    .tuple(fc.constantFrom(...Array.from("23456789")), digits(10))
    .map(([a, b]) => withCheck(a + b, verhoeffValid))
    .filter((v) => VALIDATORS.aadhaar_verhoeff!(v)),
  PAN: fc
    .tuple(
      letters(3),
      fc.constantFrom(...Array.from("ABCFGHLJPT")),
      letters(1),
      digits(4),
      letters(1),
    )
    .map((p) => p.join("")),
  PHONE: fc
    .tuple(fc.constantFrom(...Array.from("6789")), digits(9))
    .map(([a, b]) => a + b)
    .filter((v) => VALIDATORS.mobile!(v)),
  CARD: fc
    .tuple(fc.constantFrom(...Array.from("3456")), digits(14))
    .map(([a, b]) => withCheck(a + b, luhnValid))
    .filter((v) => VALIDATORS.luhn!(v)),
  GSTIN: fc
    .tuple(
      fc.constantFrom("27", "29", "07"),
      letters(3),
      fc.constantFrom(...Array.from("ABCFGHLJPT")),
      letters(1),
      digits(4),
      letters(1),
      fc.constantFrom(...Array.from("123456789")),
    )
    .map((p) => p.join("") + "Z")
    .map((first) => first + gstinCheckChar(first)),
};
const words = fc.array(
  fc.constantFrom("hello", "bhai", "kal", "milte", "hain", "ok", "the", "and", "नमस्ते", "😀"),
  {
    maxLength: 6,
  },
);

it("valid identifiers inside ordinary words are found exactly", () => {
  const entity = fc.constantFrom(...Object.keys(IDS));
  fc.assert(
    fc.property(
      entity.chain((e) => fc.tuple(fc.constant(e), IDS[e]!, words, words)),
      ([e, value, before, after]) => {
        const left = before.length ? `${before.join(" ")} ` : "";
        const text = `${left}${value}${after.length ? ` ${after.join(" ")}` : ""}`;
        const found = analyzer
          .analyze(text)
          .filter((f) => f.start === left.length && f.end === left.length + value.length);
        expect(found.map((f) => f.entity)).toEqual([e]);
      },
    ),
    { numRuns: 500 },
  );
});

const texts = fc
  .array(
    fc.oneof(
      fc.string({ unit: "grapheme", maxLength: 20 }),
      ...Object.values(IDS),
      words.map((w) => w.join(" ")),
    ),
    {
      maxLength: 8,
    },
  )
  .map((parts) => parts.join(" "));

it("unmask undoes pseudonym masking, and text outside findings is unchanged", () => {
  const masker = new Masker({ strategy: "pseudonym" });
  const redact = new Masker({ strategy: "redact" });
  fc.assert(
    fc.property(texts, (text) => {
      const session = new Session();
      expect(session.unmask(masker.mask(text, { session }).text)).toBe(text);
      const result = redact.mask(text);
      let rebuilt = "";
      let last = 0;
      for (const f of result.findings) {
        rebuilt += `${text.slice(last, f.start)}[${f.entity}]`;
        last = f.end;
      }
      expect(rebuilt + text.slice(last)).toBe(result.text);
    }),
    { numRuns: 300 },
  );
});

it("offsets are valid, sorted and do not overlap, for any text and profile", () => {
  const profile = fc.constantFrom("strict" as const, "balanced" as const, "paranoid" as const);
  fc.assert(
    fc.property(
      fc.oneof(texts, fc.string({ unit: "binary", maxLength: 200 })),
      profile,
      (text, p) => {
        let last = 0;
        for (const f of new Analyzer({ profile: p }).analyze(text)) {
          expect(f.start).toBeGreaterThanOrEqual(last);
          expect(f.end).toBeGreaterThan(f.start);
          expect(f.end).toBeLessThanOrEqual(text.length);
          last = f.end;
        }
      },
    ),
    { numRuns: 300 },
  );
});

it("streaming gives the same findings as one call, for any chunking", () => {
  fc.assert(
    fc.property(texts, fc.array(fc.nat(), { maxLength: 5 }), (text, cuts) => {
      const points = [...new Set(cuts.map((c) => c % (text.length + 1)))].sort((a, b) => a - b);
      const chunks = [0, ...points].map((start, i) => text.slice(start, points[i] ?? text.length));
      const streamed = [...analyzer.analyzeStream(chunks)].map((f) => f.toDict());
      expect(streamed).toEqual(analyzer.analyze(text).map((f) => f.toDict()));
    }),
    { numRuns: 200 },
  );
});

it("fakes are valid identifiers that differ from the input", async () => {
  const masker = new Masker({ strategy: "fake", secret: SECRET });
  const checks: Record<string, string> = {
    AADHAAR: "aadhaar_verhoeff",
    PAN: "pan_holder_type",
    PHONE: "mobile",
    CARD: "luhn",
    GSTIN: "gstin_checksum",
  };
  const entity = fc.constantFrom(...Object.keys(IDS));
  await fc.assert(
    fc.asyncProperty(
      entity.chain((e) => fc.tuple(fc.constant(e), IDS[e]!)),
      async ([e, value]) => {
        const fake = (await masker.maskAsync(value)).text;
        expect(canonical(e, fake)).not.toBe(canonical(e, value));
        expect(VALIDATORS[checks[e]!]!(canonical(e, fake))).toBe(true);
      },
    ),
    { numRuns: 1000 },
  );
  // Regression: 1,000 Web Crypto fakes take about 3 s, more than vitest's
  // default 5 s on a busy machine.
}, 60_000);
