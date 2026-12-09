// Shared test data: the golden corpus and the parity cases written by Python.
// Python counts offsets in code points; JavaScript strings index UTF-16 code
// units, so offsets are converted before comparing.
import { readdirSync, readFileSync } from "node:fs";
import type { AnalyzerOptions, Profile, TranscriptMode } from "../../src/index.js";

export const GOLDEN_KEY = "indicmask-golden-corpus-secret-not-for-real-data";
export const STRATEGIES = ["redact", "partial", "pseudonym", "hash", "fake"] as const;

export interface PyOptions {
  profile?: string;
  transcript?: string;
  threshold?: number;
  entities?: string[];
  exclude?: string[];
  require_context?: string[];
}

export interface GoldenItem {
  entity: string;
  start: number;
  end: number;
  value: string;
}

export interface GoldenCase {
  id: string;
  tags: string[];
  options?: PyOptions;
  text: string;
  expect: GoldenItem[];
  masker?: { keep_categories?: boolean };
  masked?: Record<string, string>;
}

/** [entity, start, end, score, reasons, recognizerId], offsets in code points. */
export type PyFinding = [string, number, number, number, string[], string];

export interface ParityCase {
  id: string;
  options: PyOptions;
  text: string;
  findings: PyFinding[];
  masked?: Record<string, string>;
}

export interface ParityMeta {
  id: "meta";
  overlap: number;
  entities: string[];
}

const repo = new URL("../../../", import.meta.url);

function jsonLines<T>(url: URL): T[] {
  return readFileSync(url, "utf8")
    .split("\n")
    .filter((line) => line !== "")
    .map((line) => JSON.parse(line) as T);
}

export function goldenCases(): GoldenCase[] {
  const folder = new URL("spec/golden/", repo);
  return readdirSync(folder)
    .filter((name) => name.endsWith(".jsonl"))
    .sort()
    .flatMap((name) => jsonLines<GoldenCase>(new URL(name, folder)));
}

export function parityData(): { meta: ParityMeta; cases: ParityCase[] } {
  const [meta, ...cases] = jsonLines<ParityMeta | ParityCase>(
    new URL("ts/test/parity/cases.jsonl", repo),
  );
  return { meta: meta as ParityMeta, cases: cases as ParityCase[] };
}

/** UTF-16 index of the code point index `index` in `text`. */
export function utf16Index(text: string, index: number): number {
  let units = 0;
  let points = 0;
  while (points < index) {
    const code = text.codePointAt(units) ?? 0;
    units += code > 0xffff ? 2 : 1;
    points += 1;
  }
  return units;
}

export function analyzerOptions(options: PyOptions = {}): AnalyzerOptions {
  const out: AnalyzerOptions = {};
  if (options.profile !== undefined) out.profile = options.profile as Profile;
  if (options.transcript !== undefined) out.transcript = options.transcript as TranscriptMode;
  if (options.threshold !== undefined) out.threshold = options.threshold;
  if (options.entities !== undefined) out.entities = options.entities;
  if (options.exclude !== undefined) out.exclude = options.exclude;
  if (options.require_context !== undefined) out.requireContext = options.require_context;
  return out;
}
