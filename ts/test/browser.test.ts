// The package runs in a real browser: a browser bundle of the library is
// inlined into a page together with golden cases, and a headless Chromium-based
// browser (Edge or Chrome) runs it. The page checks findings, every masking
// strategy (hash and fake through the browser's Web Crypto) and streaming
// restore, and writes a summary into the page, which the browser prints.
//
// The browser is found by support/browser.ts.
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { build } from "tsup";
import { afterAll, describe, expect, it } from "vitest";
import { browser } from "./support/browser.js";
import { GOLDEN_KEY, goldenCases, utf16Index } from "./support/cases.js";

const folder = mkdtempSync(join(tmpdir(), "indicmask-browser-"));

afterAll(() => {
  rmSync(folder, { recursive: true, force: true });
});

async function bundle(): Promise<string> {
  await build({
    entry: {
      indicmask: new URL("../src/index.ts", import.meta.url).pathname.replace(
        /^\/([A-Za-z]:)/u,
        "$1",
      ),
    },
    format: ["iife"],
    globalName: "indicmask",
    platform: "browser",
    target: "es2022",
    outDir: folder,
    dts: false,
    silent: true,
    config: false,
  });
  return readFileSync(join(folder, "indicmask.global.js"), "utf8");
}

function cases(): unknown[] {
  return goldenCases()
    .filter((c) => c.masked !== undefined || c.id.endsWith("1"))
    .map((c) => ({
      id: c.id,
      text: c.text,
      options: { profile: c.options?.profile, transcript: c.options?.transcript },
      expect: c.expect.map((e) => [
        e.entity,
        utf16Index(c.text, e.start),
        utf16Index(c.text, e.end),
      ]),
      masked: c.masked,
      keep: c.masker?.keep_categories ?? false,
    }));
}

// Runs inside the page; plain JavaScript, no imports.
const PAGE_SCRIPT = `
(async () => {
  const { Analyzer, Masker, PrivacyProxy, Session } = window.indicmask;
  const out = { cases: 0, failures: [], secure: window.isSecureContext, node: typeof process };
  for (const c of CASES) {
    const options = {};
    if (c.options.profile) options.profile = c.options.profile;
    if (c.options.transcript) options.transcript = c.options.transcript;
    const analyzer = new Analyzer(options);
    const found = analyzer.analyze(c.text).map((f) => [f.entity, f.start, f.end]);
    if (JSON.stringify(found) !== JSON.stringify(c.expect)) out.failures.push(c.id);
    for (const [strategy, expected] of Object.entries(c.masked || {})) {
      const masker = new Masker({ analyzer, strategy, secret: KEY, keepCategories: c.keep });
      if ((await masker.maskAsync(c.text)).text !== expected) out.failures.push(c.id + ":" + strategy);
    }
    out.cases += 1;
  }
  const prompt = "Mera number 98765 43210 hai, PAN ABCPE1234F.";
  let streamed = "";
  for await (const part of new PrivacyProxy().stream(prompt, (p) => p.split(""))) streamed += part;
  if (streamed !== prompt) out.failures.push("stream");
  const session = new Session();
  new Masker().mask(prompt, { session });
  if (session.size !== 2) out.failures.push("session");
  document.getElementById("result").textContent = "RESULT" + JSON.stringify(out) + "END";
})().catch((error) => {
  document.getElementById("result").textContent = "RESULT" + JSON.stringify({ error: String(error) }) + "END";
});
`;

describe("browser", () => {
  it("runs golden cases, every strategy and streaming in a headless browser", async () => {
    const executable = browser();
    const code = (await bundle()).replaceAll("</script", "<\\/script");
    const data = `const CASES = ${JSON.stringify(cases()).replaceAll("</", "<\\/")};\nconst KEY = ${JSON.stringify(GOLDEN_KEY)};`;
    const html = `<!doctype html><meta charset="utf-8"><pre id="result">pending</pre>\n<script>${code}</script>\n<script>${data}\n${PAGE_SCRIPT}</script>\n`;
    const page = join(folder, "page.html");
    writeFileSync(page, html, "utf8");
    const run = spawnSync(
      executable,
      [
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        `--user-data-dir=${join(folder, "profile")}`,
        "--virtual-time-budget=60000",
        "--dump-dom",
        pathToFileURL(page).href,
      ],
      { encoding: "utf8", timeout: 120_000 },
    );
    // The dumped page holds the scripts too; the result is the text of the <pre>.
    const match = /id="result">RESULT(.*?)END</su.exec(run.stdout);
    expect(match, run.stderr.slice(0, 500)).not.toBeNull();
    const json = match![1]!
      .replaceAll("&lt;", "<")
      .replaceAll("&gt;", ">")
      .replaceAll("&amp;", "&");
    const result = JSON.parse(json) as {
      cases?: number;
      failures?: string[];
      secure?: boolean;
      node?: string;
      error?: string;
    };
    expect(result.error).toBeUndefined();
    expect(result.failures).toEqual([]);
    expect(result.cases).toBeGreaterThan(80);
    expect(result.secure).toBe(true);
    expect(result.node).toBe("undefined");
  }, 180_000);
});
