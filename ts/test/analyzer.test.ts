// Analyzer options, errors, findings and streaming.
import { describe, expect, it } from "vitest";
import { Analyzer, ConfigurationError, Finding, InputTooLargeError } from "../src/index.js";
import { STREAM_WINDOW } from "../src/analyzer.js";

const TEXT = "Call 98765 43210 or mail ramesh.kumar@example.com, PAN ABCPE1234F.";

it.each([
  ["234123412346", "AADHAAR"],
  ["4012888888881881", "CARD"],
] as const)("resolves bank account checksum collisions %#", (value, entity) => {
  const text = `account number ${value}`;
  const analyzer = new Analyzer();
  expect(analyzer.analyze(text).map((f) => [f.entity, f.score])).toEqual([["BANK_ACCOUNT", 0.55]]);
  expect(analyzer.analyze(`${entity} ${value}`)[0]?.entity).toBe(entity);
  expect(new Analyzer({ threshold: 0.7 }).analyze(text)[0]?.entity).toBe(entity);
  expect(new Analyzer({ exclude: ["BANK_ACCOUNT"] }).analyze(text)[0]?.entity).toBe(entity);
});

it.each(["\n", "\r\n", ", ", "; ", " | ", "\t", "। ", "\u2028"])(
  "keeps bank priority within a field %#",
  (separator) => {
    const analyzer = new Analyzer();
    for (const [value, entity] of [
      ["234123412346", "AADHAAR"],
      ["4012888888881881", "CARD"],
    ] as const) {
      const account = `account number: ${value}`;
      for (const left of [value, `${entity}: ${value}`]) {
        for (const [a, b, expected] of [
          [left, account, [entity, "BANK_ACCOUNT"]],
          [account, left, ["BANK_ACCOUNT", entity]],
        ] as const) {
          const parts = [a, separator, b];
          expect(analyzer.analyze(parts.join("")).map((f) => f.entity)).toEqual(expected);
          expect([...analyzer.analyzeStream(parts)].map((f) => f.entity)).toEqual(expected);
        }
      }
    }
  },
);

it("does not carry a bank cue over another number", () => {
  const text = "Account number 234123412347 and 4012888888881881";
  expect(new Analyzer().analyze(text).map((f) => f.entity)).toEqual(["BANK_ACCOUNT", "CARD"]);
});

it.each(["epic", "epic number", "epic no"])("recognizes the %s cue", (cue) => {
  const [finding] = new Analyzer().analyze(`${cue.toUpperCase()} ABC1234567`);
  expect(finding?.entity).toBe("VOTER_ID");
  expect(finding?.reasons).toContain(`context:${cue}`);
});

describe("Analyzer options", () => {
  it("has defaults", () => {
    const analyzer = new Analyzer();
    expect([analyzer.threshold, analyzer.profile, analyzer.transcript]).toEqual([
      0.5,
      "balanced",
      "auto",
    ]);
    expect(analyzer.maxInputChars).toBe(10_000_000);
    expect(analyzer.supportedEntities).toContain("NAME");
    expect(String(analyzer)).toBe(
      "Analyzer(profile='balanced', threshold=0.5, transcript='auto', entities=18)",
    );
    expect(Object.isFrozen(analyzer)).toBe(true);
  });

  it.each([
    [{ threshold: 1.5 }, "threshold must be a number between 0 and 1"],
    [{ threshold: Number.NaN }, "threshold"],
    [{ threshold: "0.5" }, "threshold"],
    [{ profile: "loose" }, "unknown profile"],
    [{ transcript: "maybe" }, "transcript must be one of: auto, on, off"],
    [{ maxInputChars: 0 }, "maxInputChars must be a positive integer"],
    [{ maxInputChars: 1.5 }, "maxInputChars"],
    [{ entities: "PHONE" }, "entities must be a collection of entity names"],
    [{ entities: 5 }, "entities must be a collection"],
    [{ entities: ["PHONE", "SSN"] }, "entities: unknown entity 'SSN'"],
    [{ exclude: [1] }, "exclude: unknown entity '1'"],
    [{ requireContext: ["NOPE"] }, "requireContext: unknown entity 'NOPE'"],
  ])("rejects %j", (options, message) => {
    expect(() => new Analyzer(options as never)).toThrow(ConfigurationError);
    expect(() => new Analyzer(options as never)).toThrow(message);
  });

  it("limits, excludes and requires context per entity", () => {
    expect(new Analyzer({ entities: ["PAN"] }).analyze(TEXT).map((f) => f.entity)).toEqual(["PAN"]);
    expect(new Analyzer({ exclude: ["PAN"] }).analyze(TEXT).map((f) => f.entity)).toEqual([
      "PHONE",
      "EMAIL",
    ]);
    expect(new Analyzer({ entities: null }).supportedEntities.length).toBe(18);
    expect(new Analyzer({ requireContext: ["PAN"] }).analyze("ABCPE1234F")).toEqual([]);
    expect(new Analyzer({ requireContext: ["PAN"] }).analyze("PAN ABCPE1234F")).toHaveLength(1);
    const spoken = "mera aadhaar hai do teen chaar paanch chhe saat aath nau shunya ek do chaar";
    expect(new Analyzer({ requireContext: ["AADHAAR"] }).analyze(spoken)).toHaveLength(1);
  });
});

describe("analyze", () => {
  it("rejects input that is not a string", () => {
    expect(() => new Analyzer().analyze(5 as unknown as string)).toThrow(TypeError);
  });

  it("counts characters as code points for the size limit", () => {
    const analyzer = new Analyzer({ maxInputChars: 4 });
    expect(analyzer.analyze("😀😀😀😀")).toEqual([]);
    expect(() => analyzer.analyze("12345")).toThrow(InputTooLargeError);
    expect(() => analyzer.analyze("12345")).toThrow(
      "input has 5 characters; the limit is 4. Use analyzeStream for longer input.",
    );
  });

  it("reports UTF-16 offsets after emoji", () => {
    const text = "😀 PAN ABCPE1234F";
    const [finding] = new Analyzer().analyze(text);
    expect(finding?.valueIn(text)).toBe("ABCPE1234F");
    expect(finding?.start).toBe(7);
  });
});

describe("findings", () => {
  const finding = new Finding("PAN", 4, 14, 1, ["recognizer:pan.default"], "pan.default");
  const text = "PAN ABCPE1234F";

  it("give the value only from the analyzed text", () => {
    expect(finding.valueIn(text)).toBe("ABCPE1234F");
    expect(() => finding.valueIn("short")).toThrow("text is shorter than the finding");
    expect(() => finding.valueIn(undefined as unknown as string)).toThrow(ConfigurationError);
  });

  it("serialize without the value unless asked", () => {
    const plain = {
      entity: "PAN",
      start: 4,
      end: 14,
      score: 1,
      reasons: ["recognizer:pan.default"],
      recognizerId: "pan.default",
    };
    expect(finding.toDict()).toEqual(plain);
    expect(JSON.parse(JSON.stringify(finding))).toEqual(plain);
    expect(finding.toDict({ includeValue: true, text })).toEqual({ ...plain, value: "ABCPE1234F" });
    expect(() => finding.toDict({ includeValue: true })).toThrow("needs the analyzed text");
  });

  it("are immutable", () => {
    expect(Object.isFrozen(finding)).toBe(true);
    expect(Object.isFrozen(finding.reasons)).toBe(true);
  });
});

describe("analyzeStream", () => {
  const analyzer = new Analyzer();

  it("gives the same findings as analyze for any chunking", () => {
    const text = `${"x".repeat(STREAM_WINDOW - 8)} ${TEXT} `.repeat(3);
    const whole = analyzer.analyze(text).map((f) => f.toDict());
    for (const size of [1000, 4096, 65_537, 300_000]) {
      const chunks: string[] = [];
      for (let i = 0; i < text.length; i += size) chunks.push(text.slice(i, i + size));
      expect([...analyzer.analyzeStream(chunks)].map((f) => f.toDict())).toEqual(whole);
    }
  });

  it("handles empty input and rejects chunks that are not strings", () => {
    expect([...analyzer.analyzeStream([])]).toEqual([]);
    expect(() => [...analyzer.analyzeStream([5 as unknown as string])]).toThrow(TypeError);
  });

  it("is not limited by maxInputChars", () => {
    const small = new Analyzer({ maxInputChars: 10 });
    expect([...small.analyzeStream(["PAN ", "ABCPE1234F and more"])]).toHaveLength(1);
  });
});
