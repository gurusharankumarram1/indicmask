// Building blocks: validators (shared vectors), Python string rules, regex
// widths, normalization offsets, overlaps, recognizers and word scans.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { defaultContextIndex, triePattern } from "../src/context.js";
import { SpecValidationError } from "../src/errors.js";
import { OffsetMap, normalizeDetailed, normalize } from "../src/normalize.js";
import { resolveOverlaps } from "../src/overlaps.js";
import {
  asciiLower,
  charCount,
  codePointCount,
  escapeClass,
  escapeRegex,
  hasSurrogates,
  isLower,
  isSeparator,
  isSpace,
  isUpper,
  round2,
  splitWords,
} from "../src/pyText.js";
import { CompiledRecognizer } from "../src/recognizers.js";
import { maxWidth } from "../src/regexWidth.js";
import { RECOGNIZERS } from "../src/spec.js";
import { TranscriptReader, spokenDigits, type Token } from "../src/transcript.js";
import { VALIDATORS, dateParts, gstinCheckChar, isDate } from "../src/validators.js";

interface Vectors {
  validators: Record<string, { valid: string[]; invalid: string[] }>;
}

const vectors = JSON.parse(
  readFileSync(new URL("../../spec/validators.json", import.meta.url), "utf8"),
) as Vectors;

describe("validators", () => {
  const cases = Object.entries(vectors.validators);

  it("has every validator of the spec", () => {
    expect(Object.keys(VALIDATORS).sort()).toEqual(cases.map(([name]) => name).sort());
  });

  it.each(cases)("%s accepts and rejects the shared vectors", (name, v) => {
    // Vectors are written before normalization, as a reviewer reads them.
    // Numbers written as words ("nau aath ...") are read as digits first, as transcript mode does.
    const check = VALIDATORS[name]!;
    const words = ["mobile", "aadhaar_verhoeff", "luhn"].includes(name);
    const input = (value: string): string => {
      const text = normalize(value, "strict")[0];
      return words && /\p{L}/u.test(text) ? (spokenDigits(text) ?? "") : text;
    };
    for (const value of v.valid) expect(check(input(value)), value).toBe(true);
    for (const value of v.invalid) expect(check(input(value)), value).toBe(false);
  });
});

describe("validator details", () => {
  it("computes the GSTIN check character", () => {
    expect(gstinCheckChar("27AAPFU0939F1Z")).toBe("V");
  });

  it("reads dates in every order", () => {
    expect(dateParts("24/11/1990")).toEqual([1990, 11, 24]);
    expect(dateParts("1990-11-24")).toEqual([1990, 11, 24]);
    expect(dateParts("24th Nov 1990")).toEqual([1990, 11, 24]);
    expect(dateParts("1990 Nov 24")).toEqual([1990, 11, 24]);
    expect(dateParts("Nov Dec 1990")).toBeNull();
    expect(dateParts("24 Xyz 1990")).toBeNull();
    expect(dateParts("24/11")).toBeNull();
    expect(isDate(2024, 2, 29)).toBe(true);
    expect(isDate(1900, 2, 29)).toBe(false);
    expect(isDate(2000, 2, 29)).toBe(true);
    expect(isDate(2023, 13, 1)).toBe(false);
    expect(isDate(0, 1, 1)).toBe(false);
  });

  it("rejects dates in the future and before 1900", () => {
    const next = new Date().getFullYear() + 1;
    expect(VALIDATORS.real_date!(`01/01/${String(next)}`)).toBe(false);
    expect(VALIDATORS.real_date!("01/01/1899")).toBe(false);
    expect(VALIDATORS.real_date!("31/02/1990")).toBe(false);
    expect(VALIDATORS.real_date!("01/01/0990")).toBe(false);
  });

  it("rejects a UPI value without '@' and a non-digit Verhoeff input", () => {
    expect(VALIDATORS.upi_handle!("ramesh")).toBe(false);
    expect(VALIDATORS.gstin_checksum!("27AAPFU0939F1Z!")).toBe(false);
    expect(VALIDATORS.dl_region_year!("XX")).toBe(false);
  });
});

describe("Python string rules", () => {
  it.each([
    [0.125, 0.12],
    [0.375, 0.38],
    [0.625, 0.62],
    [0.875, 0.88],
    [1.125, 1.12],
    [0.3 + 0.35, 0.65],
    [0.2 + 0.35, 0.55],
    [0.4 + 0.35, 0.75],
    [1, 1],
  ])("round2(%f) is %f", (x, rounded) => {
    expect(round2(x)).toBe(rounded);
  });
});

describe("Python string predicates", () => {
  it("matches str.isupper and str.islower", () => {
    expect(isUpper("RAVI KUMAR")).toBe(true);
    expect(isUpper("Ravi")).toBe(false);
    expect(isUpper("राम")).toBe(false);
    expect(isLower("ravi kumar")).toBe(true);
    expect(isLower("Ravi")).toBe(false);
    expect(isLower("123")).toBe(false);
    expect(isUpper("ǅ")).toBe(false);
  });

  it("treats Python's whitespace as whitespace", () => {
    for (const ch of ["\t", "\n", "\x1c", "\x85", " ", " ", "　"]) {
      expect(isSpace(ch), JSON.stringify(ch)).toBe(true);
    }
    expect(isSpace("﻿")).toBe(false);
    expect(splitWords("  a b\x1fc  ")).toEqual(["a", "b", "c"]);
    expect(isSeparator("-")).toBe(true);
    expect(isSeparator("a")).toBe(false);
    expect(isSeparator("é")).toBe(false);
  });

  it("lowercases ASCII letters only, keeping offsets", () => {
    expect(asciiLower("ABC")).toBe("abc");
    expect(asciiLower("İSTANBUL Ü")).toBe("İstanbul Ü");
  });

  it("counts code points as Python's len does", () => {
    expect(charCount("a😀b")).toBe(3);
    expect(codePointCount("a😀b", 2, 4)).toBe(2);
    expect(charCount("\ud83d")).toBe(1);
    expect(hasSurrogates("a😀")).toBe(true);
    expect(hasSurrogates("abc")).toBe(false);
  });

  it("escapes regex syntax", () => {
    expect(new RegExp(escapeRegex("a.b*c(d)/"), "u").test("a.b*c(d)/")).toBe(true);
    expect(new RegExp(`[${escapeClass("-]^")}]`, "u").test("]")).toBe(true);
  });
});

describe("regex widths", () => {
  it.each([
    ["[0-9]{1,12}", 12],
    ["a|bcd", 3],
    ["(?:ab){2,3}c?", 7],
    ["(?=x)\\u{1F600}\\u0900\\.", 3],
    ["(?<![a-z])x(?!y)", 1],
    ["a{3}", 3],
    ["a+", Infinity],
    ["[\\]x]{2}", 2],
  ])("%s is at most %i characters", (pattern, width) => {
    expect(maxWidth(pattern)).toBe(width);
  });
});

describe("normalization", () => {
  it("maps offsets back over removed characters", () => {
    const map = OffsetMap.fromRemoved([
      [2, 3],
      [5, 7],
    ]);
    expect([0, 1, 2, 3, 4].map((i) => map.toOriginal(i))).toEqual([0, 1, 3, 4, 7]);
    expect(map.spanToOriginal(1, 3)).toEqual([1, 4]);
    expect(map.spanToOriginal(2, 2)).toEqual([3, 3]);
  });

  it("records what each step changed", () => {
    const result = normalizeDetailed("९८७६५​४३२१० x", "balanced");
    expect(result.text).toBe("9876543210 x");
    expect(new Set(result.edits.map((e) => e[2]))).toEqual(
      new Set(["digits", "spaces", "zero_width"]),
    );
    expect(normalizeDetailed("98O65432l0", "paranoid").text).toBe("9806543210");
    expect(normalizeDetailed("1.2.3.4", "balanced").text).toBe("1.2.3.4");
  });

  it("keeps field separators and converts digit look-alikes inside a run", () => {
    const text = "memo | 98O65432l0 | Bank";
    const result = normalizeDetailed(text, "paranoid");
    expect(result.text).toBe("memo | 9806543210 | Bank");
    expect(result.edits).toEqual([[7, 17, "homoglyphs"]]);
    expect(normalize("9 8 7 6 5 4 3 2 | 0", "paranoid")[0]).toBe("9876543210");
    expect(normalize("98765 4321|", "paranoid")[0]).toBe("98765 43211");
  });

  it("keeps a digit look-alike at the end of individually separated digits", () => {
    expect(normalize("9 8 7 6 5 4 3 2 1 |", "paranoid")[0]).toBe("9876543211");
    expect(normalize("9-8-7-6-5-4-3-2-1-|", "paranoid")[0]).toBe("9876543211");
    expect(normalize("| 2 3 4 5 6 7 8 9 0", "paranoid")[0]).toBe("1234567890");
    expect(normalize("9 8 7 6 5 4 3 2 1 0 | memo", "paranoid")[0]).toBe("9876543210 | memo");
  });

  it("rejects an unknown profile", () => {
    expect(() => normalize("x", "loose" as "strict")).toThrow("unknown profile");
  });
});

describe("overlaps", () => {
  it("keeps the higher score, then the longer span, then the earlier start", () => {
    const kept = resolveOverlaps([
      { start: 0, end: 10, score: 0.5, order: 0 },
      { start: 2, end: 6, score: 0.9, order: 1 },
      { start: 5, end: 12, score: 0.9, order: 2 },
      { start: 12, end: 14, score: 0.1, order: 3 },
    ]);
    expect(kept.map((k) => k.order)).toEqual([2, 3]);
  });
});

describe("recognizers", () => {
  const spec = RECOGNIZERS[0]!;

  it("reports a capture group when the spec names one", () => {
    const grouped = new CompiledRecognizer(
      { ...spec, pattern: "id:([0-9]{3})|x()", group: 1, validator: null },
      0,
    );
    expect(grouped.find("id:123 x")).toEqual([[3, 6]]);
  });

  it("rejects an unknown validator", () => {
    expect(() => new CompiledRecognizer({ ...spec, validator: "nope" }, 0)).toThrow(
      SpecValidationError,
    );
  });
});

describe("word scans and transcripts", () => {
  it("builds one prefix-tree pattern", () => {
    expect(triePattern(["ab", "abc", "b"])).toBe("(?:ab(?:c)?|b)");
    expect(triePattern(["a", "ab", "ac"])).toBe("a(?:b|c)?");
  });

  it("finds words of every script, whole tokens only", () => {
    const hits = defaultContextIndex().scan("Mobile: 98765, मोबाइल नंबर; mobilephone");
    const words = hits.items().map((h) => h.word);
    expect(words).toContain("mobile");
    expect(words).toContain("मोबाइल नंबर");
    expect(words).not.toContain("mobilephone");
  });

  it("reads spoken digits", () => {
    expect(spokenDigits("nau aath saat chhe paanch chaar teen do ek shunya")).toBe("9876543210");
    expect(spokenDigits("hello")).toBeNull();
  });

  it("rejects misplaced multipliers", () => {
    const token = (kind: string, digits: string, times = 0): Token => ({
      start: 0,
      end: 0,
      kind,
      digits,
      times,
      ambiguous: false,
    });
    expect(TranscriptReader.digits([token("mul", "", 2), token("mul", "", 3)])).toBeNull();
    expect(TranscriptReader.digits([token("mul", "", 2), token("group", "98")])).toBeNull();
    expect(TranscriptReader.digits([token("digit", "9"), token("mul", "", 2)])).toBeNull();
    expect(TranscriptReader.digits([token("mul", "", 3), token("digit", "4")])).toBe("444");
  });
});
