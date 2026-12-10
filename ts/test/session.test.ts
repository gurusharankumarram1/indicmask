// Sessions: numbering, collision defense, isolation, limits, streaming restore,
// and the privacy proxy built on them.
import { inspect } from "node:util";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ConfigurationError,
  IndicMaskError,
  Masker,
  PLACEHOLDER_INSTRUCTION,
  PrivacyProxy,
  Session,
} from "../src/index.js";
import { RestoringStream, issue, reserve } from "../src/session.js";

afterEach(() => {
  vi.useRealTimers();
});

const PROMPT = "Mera number 98765 43210 hai, PAN ABCPE1234F. Call 91234-56789 kal.";

describe("Session", () => {
  it("numbers placeholders per entity and reuses them per value", () => {
    const session = new Session();
    expect(issue(session, "PHONE", "9876543210", "98765 43210")).toBe("<PHONE_1>");
    expect(issue(session, "PHONE", "9123456789", "9123456789")).toBe("<PHONE_2>");
    expect(issue(session, "PHONE", "9876543210", "+91 98765 43210")).toBe("<PHONE_1>");
    expect(issue(session, "AADHAAR_VID", "1", "1")).toBe("<AADHAAR_VID_1>");
    expect(session.size).toBe(3);
    expect(session.unmask("<PHONE_1> <AADHAAR_VID_1>")).toBe("98765 43210 1");
  });

  it("leaves unknown placeholders and reports each once", () => {
    const session = new Session();
    issue(session, "PAN", "ABCPE1234F", "ABCPE1234F");
    expect(session.unmask("<PAN_1> <PAN_2> <PAN_2> <EMAIL_1>")).toBe(
      "ABCPE1234F <PAN_2> <PAN_2> <EMAIL_1>",
    );
    expect(session.unresolvedTokens).toEqual(["<PAN_2>", "<EMAIL_1>"]);
    expect(() => session.unmask(5 as unknown as string)).toThrow(TypeError);
  });

  it("never issues placeholders that appear in the input", () => {
    const session = new Session();
    reserve(session, "see <PHONE_3> and <PHONE_1>");
    expect(issue(session, "PHONE", "9876543210", "x")).toBe("<PHONE_2>");
    reserve(session, "<PHONE_2>");
    expect(issue(session, "PHONE", "9123456789", "y")).toBe("<PHONE_4>");
    const masked = new Masker().mask("<PHONE_1> is not 98765 43210", { session: new Session() });
    expect(masked.text).toBe("<PHONE_1> is not <PHONE_2>");
  });

  it("resolves placeholders only in the issuing session", () => {
    const masker = new Masker();
    const alice = new Session();
    const bob = new Session();
    const masked = masker.mask(PROMPT, { session: alice }).text;
    expect(bob.unmask(masked)).toBe(masked);
    expect(alice.unmask(masked)).toBe(PROMPT);
  });
});

describe("Session reservations", () => {
  it("a huge placeholder number does not use up the session", () => {
    const session = new Session();
    reserve(session, "<PHONE_999999999>");
    session.clear();
    expect(issue(session, "PHONE", "9876543210", "x")).toBe("<PHONE_1>");
  });

  it("too many placeholder-shaped tokens fail closed once", () => {
    const session = new Session();
    const flood = Array.from({ length: 100_001 }, (_, i) => `<PHONE_${String(i + 2)}>`).join(" ");
    expect(() => {
      reserve(session, flood);
    }).toThrow(IndicMaskError);
    reserve(session, "<PHONE_1>");
    expect(issue(session, "PHONE", "9876543210", "x")).toBe("<PHONE_2>");
  });
});

describe("Session limits", () => {
  it("evicts the least recently used values", () => {
    const session = new Session({ maxEntries: 2 });
    issue(session, "PAN", "A", "A");
    issue(session, "PAN", "B", "B");
    issue(session, "PAN", "A", "A");
    issue(session, "PAN", "C", "C");
    expect(session.unmask("<PAN_1> <PAN_2> <PAN_3>")).toBe("A <PAN_2> C");
    expect(issue(session, "PAN", "B", "B")).toBe("<PAN_4>");
  });

  it("expires values after their last use", () => {
    vi.useFakeTimers({ toFake: ["performance"] });
    const session = new Session({ ttlSeconds: 10 });
    issue(session, "PAN", "A", "A");
    vi.advanceTimersByTime(6000);
    issue(session, "PAN", "B", "B");
    vi.advanceTimersByTime(6000);
    expect(session.unmask("<PAN_1> <PAN_2>")).toBe("<PAN_1> B");
    vi.advanceTimersByTime(20_000);
    expect(session.unmask("<PAN_2>")).toBe("<PAN_2>");
    expect(issue(session, "PAN", "A", "A")).toBe("<PAN_3>");
  });

  it("forgets values on clear but never reuses numbers", () => {
    const session = new Session();
    issue(session, "PAN", "A", "A");
    session.clear();
    expect(session.size).toBe(0);
    expect(issue(session, "PAN", "A", "A")).toBe("<PAN_2>");
  });

  it.each([
    [{ maxEntries: 0 }, "maxEntries must be a positive whole number"],
    [{ maxEntries: 1.5 }, "maxEntries"],
    [{ ttlSeconds: 0 }, "ttlSeconds must be a positive number or null"],
    [{ ttlSeconds: "5" }, "ttlSeconds"],
  ])("rejects %j", (options, message) => {
    expect(() => new Session(options as never)).toThrow(ConfigurationError);
    expect(() => new Session(options as never)).toThrow(message);
  });
});

describe("Session string form", () => {
  it("shows counts only", () => {
    const session = new Session({ maxEntries: 5, ttlSeconds: 60 });
    issue(session, "PAN", "ABCPE1234F", "ABCPE1234F");
    const shown = [
      String(session),
      JSON.stringify(session),
      inspect(session, { showHidden: true }),
    ];
    for (const text of shown) expect(text).not.toContain("ABCPE1234F");
    expect(String(session)).toBe("Session(entries=1, maxEntries=5, ttlSeconds=60)");
  });
});

describe("RestoringStream", () => {
  const session = new Session();
  const masked = new Masker().mask(PROMPT, { session }).text;

  it("restores a placeholder split at every position", () => {
    for (let cut = 0; cut <= masked.length; cut++) {
      const stream = new RestoringStream(session);
      const out =
        stream.feed(masked.slice(0, cut)) + stream.feed(masked.slice(cut)) + stream.finish();
      expect(out, String(cut)).toBe(PROMPT);
    }
  });

  it("restores text fed one character at a time", () => {
    const stream = new RestoringStream(session);
    const out =
      Array.from(masked)
        .map((ch) => stream.feed(ch))
        .join("") + stream.finish();
    expect(out).toBe(PROMPT);
  });

  it("releases text that cannot become a placeholder", () => {
    const stream = new RestoringStream(session);
    expect(stream.feed("a < b")).toBe("a < b");
    expect(stream.feed("<PHO")).toBe("");
    expect(stream.feed(`<${"A".repeat(43)}`)).toBe(`<PHO<${"A".repeat(43)}`);
    expect(stream.feed("<PAN_9> x")).toBe("<PAN_9> x");
    expect(stream.finish()).toBe("");
    expect(stream.unresolvedTokens).toEqual(["<PAN_9>"]);
    expect(session.unresolvedTokens).toEqual(["<PAN_9>"]);
  });
});

describe("PrivacyProxy", () => {
  it("masks the prompt, calls the model and restores the answer", async () => {
    const seen: string[] = [];
    const result = await new PrivacyProxy().ask(PROMPT, (prompt, instruction) => {
      seen.push(prompt, instruction);
      return `${prompt} <EMAIL_7>`;
    });
    expect(seen).toEqual([result.maskedPrompt, PLACEHOLDER_INSTRUCTION]);
    expect(result.maskedPrompt).not.toContain("98765");
    expect(result.answer).toBe(`${PROMPT} <EMAIL_7>`);
    expect(result.maskedAnswer).toBe(`${result.maskedPrompt} <EMAIL_7>`);
    expect(result.unresolvedTokens).toEqual(["<EMAIL_7>"]);
    expect(result.findings.map((f) => f.entity)).toEqual(["PHONE", "PAN", "PHONE"]);
    for (const text of [JSON.stringify(result), inspect(result)]) {
      expect(text).not.toContain("98765");
    }
  });

  it("awaits async model functions and keeps a passed session", async () => {
    const session = new Session();
    const proxy = new PrivacyProxy();
    await proxy.ask(PROMPT, async (prompt) => Promise.resolve(prompt), { session });
    const second = await proxy.ask("aur 99887 76655 bhi", () => "<PHONE_1>, <PHONE_3>", {
      session,
    });
    expect(second.maskedPrompt).toBe("aur <PHONE_3> bhi");
    expect(second.answer).toBe("98765 43210, 99887 76655");
  });
});

describe("PrivacyProxy streams", () => {
  it("streams restored answers from sync and async iterables", async () => {
    const proxy = new PrivacyProxy();
    for (const size of [1, 2, 3, 7, 50]) {
      const chunks = (prompt: string): string[] => {
        const out: string[] = [];
        for (let i = 0; i < prompt.length; i += size) out.push(prompt.slice(i, i + size));
        return out;
      };
      let joined = "";
      for await (const part of proxy.stream(PROMPT, chunks)) joined += part;
      expect(joined, String(size)).toBe(PROMPT);
    }
    async function* slow(prompt: string): AsyncGenerator<string> {
      yield prompt.slice(0, 15);
      yield await Promise.resolve(prompt.slice(15));
    }
    let joined = "";
    for await (const part of proxy.stream(PROMPT, slow)) joined += part;
    expect(joined).toBe(PROMPT);
  });
});

describe("PrivacyProxy streaming and errors", () => {
  const echo = (prompt: string): string => prompt;

  it("masks the prompt before the stream is read", () => {
    let calls = 0;
    new PrivacyProxy().stream(PROMPT, () => {
      calls++;
      return [];
    });
    expect(calls).toBe(1);
  });

  it("rejects bad input", async () => {
    const proxy = new PrivacyProxy();
    await expect(proxy.ask(PROMPT, () => 5 as unknown as string)).rejects.toThrow(
      "the model function must return a string",
    );
    const bad = proxy.stream(PROMPT, () => [5 as unknown as string]);
    await expect(bad.next()).rejects.toThrow("streamed chunks must be strings");
    await expect(proxy.ask(5 as unknown as string, echo)).rejects.toThrow(
      "prompt must be a string",
    );
    await expect(proxy.ask("x", echo, { session: {} as unknown as Session })).rejects.toThrow(
      "session must be a Session",
    );
    expect(() => new PrivacyProxy(new Masker({ strategy: "redact" }))).toThrow(ConfigurationError);
    const mixed = new Masker({ perEntity: { PAN: "partial" } });
    expect(() => new PrivacyProxy(mixed)).toThrow("needs the pseudonym strategy");
    expect(() => new PrivacyProxy({} as unknown as Masker)).toThrow("masker must be a Masker");
  });
});
