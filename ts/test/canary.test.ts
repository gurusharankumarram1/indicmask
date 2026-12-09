// Canary values planted in input must never show up in string forms, JSON,
// inspected objects, errors or warnings: only valueIn, toDict with
// includeValue, Session.unmask and ProxyResult.answer may return them.
import { inspect } from "node:util";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Analyzer, Masker, PrivacyProxy, Session } from "../src/index.js";
import { resolveSecret } from "../src/keys.js";

const CANARIES = ["98765 43210", "ABCPE1234F", "canary.user@example.com", "2345 6789 0124"];
const TEXT = `Mr Canary Kumar ka number ${CANARIES[0]!}, PAN ${CANARIES[1]!}, mail ${CANARIES[2]!}, aadhaar ${CANARIES[3]!}`;
const SECRET = "canary-secret-key-that-must-never-leak-0123";

afterEach(() => {
  vi.restoreAllMocks();
});

function shown(value: unknown): string[] {
  return [
    String(value),
    JSON.stringify(value),
    inspect(value, { showHidden: true, depth: 10, getters: false }),
  ];
}

function expectClean(value: unknown): void {
  for (const text of shown(value)) {
    for (const canary of [...CANARIES, "Canary Kumar", SECRET]) expect(text).not.toContain(canary);
  }
}

describe("canary values", () => {
  it("never appear in findings, maskers, sessions or results", async () => {
    const analyzer = new Analyzer();
    const findings = analyzer.analyze(TEXT);
    expect(findings.length).toBe(5);
    expectClean(findings);
    expectClean(analyzer);
    const session = new Session();
    const masker = new Masker({ analyzer, secret: SECRET });
    const result = masker.mask(TEXT, { session });
    expectClean(result);
    expectClean(session);
    expectClean(masker);
    expectClean(resolveSecret(SECRET));
    for (const strategy of ["redact", "partial", "hash", "fake"] as const) {
      expectClean(await new Masker({ analyzer, strategy, secret: SECRET }).maskAsync(TEXT));
    }
    const proxy = await new PrivacyProxy().ask(TEXT, (prompt) => prompt);
    expect(proxy.answer).toBe(TEXT);
    expectClean(proxy);
    expectClean([...analyzer.analyzeStream([TEXT.slice(0, 30), TEXT.slice(30)])]);
  });
});

describe("canary values in errors", () => {
  it("never appear in errors", async () => {
    const finding = new Analyzer().analyze(TEXT)[0]!;
    const errors: unknown[] = [];
    const attempt = async (fn: () => unknown): Promise<void> => {
      try {
        await fn();
      } catch (error) {
        errors.push(error);
      }
    };
    await attempt(() => finding.valueIn(TEXT.slice(0, finding.start + 2)));
    await attempt(() => finding.toDict({ includeValue: true }));
    await attempt(() => new Analyzer({ maxInputChars: 10 }).analyze(TEXT));
    await attempt(() => new Masker({ strategy: "hash", secret: SECRET }).mask(TEXT));
    await attempt(() => new Masker({ secret: SECRET.slice(0, 20) }));
    await attempt(() => new Analyzer({ entities: [CANARIES[1]!] }));
    await attempt(() => new PrivacyProxy().ask(TEXT, () => 5 as unknown as string));
    expect(errors).toHaveLength(7);
    for (const error of errors) {
      const text = `${String(error)} ${inspect(error)}`;
      for (const canary of [CANARIES[0]!, SECRET, SECRET.slice(0, 20)])
        expect(text).not.toContain(canary);
    }
  });

  it("never appear in the random-key warning", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    new Masker({ strategy: "fake" });
    const text = warn.mock.calls.flat().join(" ");
    expect(text).toContain("no secret given");
    for (const canary of CANARIES) expect(text).not.toContain(canary);
  });
});
