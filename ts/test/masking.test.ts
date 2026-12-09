// Masker options and strategies, keys and the byte stream.
import { createHmac } from "node:crypto";
import { inspect } from "node:util";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Analyzer, ConfigurationError, IndicMaskError, Masker, Session } from "../src/index.js";
import { partial } from "../src/canonical.js";
import { fakeValue } from "../src/fakes.js";
import { ByteStream, Key, hex, resolveSecret } from "../src/keys.js";
import { keyedHash } from "../src/masking.js";

const SECRET = "masking-tests-secret-key-0123456789abcdef";
const TEXT = "Call +91 98765 43210, PAN ABCPE1234F, mail ramesh@example.com";

afterEach(() => {
  vi.restoreAllMocks();
});

function hmacHex(message: string): string {
  return createHmac("sha256", SECRET).update(message, "utf8").digest("hex");
}

describe("keys", () => {
  it("compute the same HMAC-SHA256 as Node", async () => {
    const key = resolveSecret(SECRET);
    expect(hex(await key.digest("hash:PAN:ABCPE1234F"))).toBe(hmacHex("hash:PAN:ABCPE1234F"));
    expect(hex(await key.digest("नमस्ते"))).toBe(hmacHex("नमस्ते"));
    expect(await keyedHash(key, "PAN", "ABCPE1234F")).toBe(
      `PAN_${hmacHex("hash:PAN:ABCPE1234F").slice(0, 12)}`,
    );
  });

  it("accept bytes and hide the secret", async () => {
    const bytes = new TextEncoder().encode(SECRET);
    const key = resolveSecret(bytes);
    bytes.fill(0);
    expect(hex(await key.digest("x"))).toBe(hmacHex("x"));
    expect(String(key)).toBe("Key(<hidden>)");
    expect(JSON.stringify({ key })).toBe('{"key":"Key(<hidden>)"}');
    expect(inspect(key)).not.toContain(SECRET);
  });

  it.each([
    ["short", "at least 32 bytes"],
    ["env", "browsers do not have"],
    [42, "must be a string or a Uint8Array"],
  ])("reject the secret %j", (secret, message) => {
    expect(() => resolveSecret(secret)).toThrow(message);
  });
});

describe("byte stream", () => {
  it("use one random key per page when none is given", () => {
    const key = resolveSecret(undefined);
    expect(key.random).toBe(true);
    expect(resolveSecret(null)).toBe(key);
  });

  it("draw the byte stream from counter blocks, skipping biased bytes", async () => {
    const stream = new ByteStream(resolveSecret(SECRET), "fake:PAN:X");
    const expected = Buffer.concat(
      [0, 1].map((n) =>
        createHmac("sha256", SECRET)
          .update(`fake:PAN:X:${String(n)}`)
          .digest(),
      ),
    );
    const bytes: number[] = [];
    for (let i = 0; i < 40; i++) bytes.push(await stream.byte());
    expect(bytes).toEqual([...expected.subarray(0, 40)]);
    const choices = new ByteStream(resolveSecret(SECRET), "fake:PAN:X");
    const firsts = [...expected].filter((b) => b < 255).map((b) => b % 3);
    for (const want of firsts.slice(0, 20)) expect(await choices.below(3)).toBe(want);
    expect(await new ByteStream(new Key(new Uint8Array(32)), "l").choice("abc")).toMatch(
      /^[abc]$/u,
    );
    await expect(stream.below(0)).rejects.toThrow(RangeError);
    await expect(stream.below(257)).rejects.toThrow(RangeError);
  });
});

describe("Masker", () => {
  it("defaults to pseudonyms and shares a session across calls", () => {
    const masker = new Masker();
    const session = new Session();
    const first = masker.mask(TEXT, { session });
    expect(first.text).toBe("Call <PHONE_1>, PAN <PAN_1>, mail <EMAIL_1>");
    expect(first.stats).toEqual({ PHONE: 1, PAN: 1, EMAIL: 1 });
    expect(masker.mask("again 9876543210", { session }).text).toBe("again <PHONE_1>");
    expect(session.unmask(first.text)).toBe(TEXT);
    expect(Object.isFrozen(first)).toBe(true);
  });

  it("applies per-entity strategies and labels", () => {
    const masker = new Masker({
      strategy: "redact",
      perEntity: { PHONE: "partial" },
      label: "<<{entity}>>",
    });
    expect(masker.strategyFor("PHONE")).toBe("partial");
    expect(masker.strategyFor("PAN")).toBe("redact");
    expect(masker.mask(TEXT).text).toBe("Call +XX XXXXX X3210, PAN <<PAN>>, mail <<EMAIL>>");
    expect(String(masker)).toBe(
      `Masker(strategy='redact', perEntity={"PHONE":"partial"}, secret=null)`,
    );
  });

  it("needs maskAsync for hash and fake", async () => {
    const masker = new Masker({ strategy: "redact", perEntity: { PAN: "hash" }, secret: SECRET });
    expect(() => masker.mask(TEXT)).toThrow("call maskAsync");
    const masked = await masker.maskAsync(TEXT);
    expect(masked.text).toContain(`PAN PAN_${hmacHex("hash:PAN:ABCPE1234F").slice(0, 12)}`);
    expect(JSON.stringify(masker)).toContain("secret=given");
    const keep = new Masker({ strategy: "fake", secret: SECRET, keepCategories: true });
    expect(String(keep)).toContain("keepCategories=true");
  });

  it("warns when hash or fake would use a random key", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const masker = new Masker({ strategy: "hash" });
    expect(warn).toHaveBeenCalledOnce();
    expect(String(masker)).toContain("secret=random");
    expect((await masker.maskAsync(TEXT)).text).toMatch(/PAN_[0-9a-f]{12}/u);
    new Masker({ strategy: "redact" });
    expect(warn).toHaveBeenCalledOnce();
  });
});

describe("Masker options", () => {
  it.each([
    [{ strategy: "blur" }, "strategy must be one of: redact, partial, pseudonym, hash, fake"],
    [{ perEntity: { SSN: "redact" } }, "perEntity: unknown entity 'SSN'"],
    [{ perEntity: { PAN: "blur" } }, "strategy must be one of"],
    [{ perEntity: "PAN=redact" }, "perEntity must map entity names to strategies"],
    [{ label: "x".repeat(101) }, "label must be text of at most 100 characters"],
    [{ label: 5 }, "label must be text"],
    [{ keepCategories: "yes" }, "keepCategories must be true or false"],
    [{ analyzer: {} }, "analyzer must be an Analyzer"],
    [{ secret: "short" }, "at least 32 bytes"],
  ])("rejects %j", (options, message) => {
    expect(() => new Masker(options as never)).toThrow(ConfigurationError);
    expect(() => new Masker(options as never)).toThrow(message);
  });

  it("rejects wrong argument types", async () => {
    const masker = new Masker();
    expect(() => masker.mask(5 as unknown as string)).toThrow(TypeError);
    expect(() => masker.mask("x", { session: {} as unknown as Session })).toThrow(
      "session must be a Session",
    );
    await expect(masker.maskAsync(5 as unknown as string)).rejects.toThrow(TypeError);
  });

  it("uses only the entities of its analyzer", () => {
    const analyzer = new Analyzer({ entities: ["PAN"] });
    expect(() => new Masker({ analyzer, perEntity: { PHONE: "redact" } })).toThrow(
      "unknown entity",
    );
    expect(new Masker({ analyzer, strategy: "redact" }).mask(TEXT).text).toBe(
      "Call +91 98765 43210, PAN [PAN], mail ramesh@example.com",
    );
  });
});

describe("partial masking and fakes", () => {
  it("keeps initials, email domains and the tail of numbers", () => {
    expect(partial("NAME", "Ravi Kumar")).toBe("R. K.");
    expect(partial("EMAIL", "ramesh@example.com")).toBe("r***@example.com");
    expect(partial("EMAIL", "no-at-sign-here")).toBe("XX-XX-XXXX-here");
    expect(partial("PHONE", "nau aath saat chhe paanch chaar teen do ek shunya", true)).toBe(
      "XXXXXX3210",
    );
    expect(partial("PINCODE", "5​60001")).toBe("XXXX01");
  });

  it("replaces every letter and digit of an entity without its own generator", async () => {
    const key = resolveSecret(SECRET);
    const fake = await fakeValue(
      { entity: "EMPLOYEE_ID", value: "Ab-12", canon: "AB-12", spoken: false },
      key,
      (value) => value.toUpperCase(),
    );
    expect(fake).toMatch(/^[A-Z][a-z]-[0-9]{2}$/u);
  });

  it("gives up when no fake can differ from the input", async () => {
    const key = resolveSecret(SECRET);
    const same = fakeValue(
      { entity: "PAN", value: "X", canon: "X", spoken: false },
      key,
      () => "X",
    );
    await expect(same).rejects.toThrow(IndicMaskError);
  });
});
