// The documentation demo works in a real browser and keeps the text private.
//
// The demo page from docs/demo-app and a freshly built package are served from
// a local HTTP server that records every request. A headless Chromium-based
// browser opens the page; a test driver script (served next to it, so the
// page's Content-Security-Policy allows it) clicks every sample and strategy,
// types text, and writes what the page shows into the page, which the browser
// prints. Host names other than 127.0.0.1 do not resolve in that browser.
import { execFile } from "node:child_process";
import {
  copyFileSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "tsup";
import { afterAll, describe, expect, it } from "vitest";
import { browser, pageResult } from "./support/browser.js";

const DEMO = fileURLToPath(new URL("../../docs/demo-app/", import.meta.url));
const SOURCE = fileURLToPath(new URL("../src/index.ts", import.meta.url));
const ALLOWED = new Set([
  "/index.html",
  "/demo.js",
  "/demo.css",
  "/favicon.svg",
  "/indicmask.js",
  "/test-driver.js",
]);
const TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
};
const folder = mkdtempSync(join(tmpdir(), "indicmask-demo-"));
const site = join(folder, "site");
const requests: string[] = [];
let server: Server | undefined;

afterAll(() => {
  server?.close();
  rmSync(folder, { recursive: true, force: true });
});

// Runs inside the page after the demo; plain JavaScript.
const DRIVER = `
const out = { samples: {}, strategies: {}, violations: [], errors: [] };
document.addEventListener("securitypolicyviolation", (e) => out.violations.push(e.violatedDirective));
window.addEventListener("error", (e) => out.errors.push(String(e.message)));
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const updates = () => Number(document.body.dataset.updates || 0);
async function after(action) {
  const before = updates();
  action();
  for (let i = 0; i < 400 && updates() === before; i += 1) await wait(25);
  if (updates() === before) throw new Error("the page did not update");
}
function shown() {
  return {
    rows: [...document.querySelectorAll("#findings tr")].map((tr) => [...tr.cells].map((td) => td.textContent)),
    output: document.getElementById("output").textContent,
  };
}
(async () => {
  for (let i = 0; i < 400 && document.body.dataset.ready !== "true"; i += 1) await wait(25);
  const address = location.href;
  const input = document.getElementById("input");
  const select = document.getElementById("strategy");
  for (const button of document.querySelectorAll("button[data-sample]")) {
    await after(() => button.click());
    out.samples[button.dataset.sample] = { ...shown(), text: input.value };
  }
  await after(() => document.querySelector('button[data-sample="hinglish"]').click());
  for (const option of select.options) {
    await after(() => { select.value = option.value; select.dispatchEvent(new Event("change")); });
    out.strategies[option.value] = shown().output;
  }
  await after(() => { input.value = "Mera PAN ABCPE1234F hai"; input.dispatchEvent(new Event("input")); });
  out.typed = shown();
  out.version = document.getElementById("version").textContent;
  out.stored = { local: localStorage.length, session: sessionStorage.length, cookie: document.cookie };
  out.sameAddress = location.href === address;
  out.resources = performance.getEntriesByType("resource").map((entry) => entry.name);
  out.origin = location.origin;
  return out;
})().then(
  (result) => { document.getElementById("test-result").textContent = "RESULT" + JSON.stringify(result) + "END"; },
  (error) => { document.getElementById("test-result").textContent = "RESULT" + JSON.stringify({ error: String(error) }) + "END"; },
);
`;

async function prepareSite(): Promise<void> {
  await build({
    entry: { indicmask: SOURCE },
    format: ["esm"],
    platform: "neutral",
    target: "es2022",
    minify: true,
    outDir: site,
    dts: false,
    silent: true,
    config: false,
  });
  const built = readdirSync(site).find((name) => /^indicmask\.m?js$/u.test(name));
  if (built !== "indicmask.js") copyFileSync(join(site, built!), join(site, "indicmask.js"));
  for (const name of ["demo.js", "demo.css", "favicon.svg"]) {
    copyFileSync(join(DEMO, name), join(site, name));
  }
  const page = readFileSync(join(DEMO, "index.html"), "utf8").replace(
    "</body>",
    '<pre id="test-result">pending</pre><script type="module" src="test-driver.js"></script></body>',
  );
  writeFileSync(join(site, "index.html"), page, "utf8");
  writeFileSync(join(site, "test-driver.js"), DRIVER, "utf8");
}

async function serve(): Promise<string> {
  const created = createServer((request, response) => {
    const path = new URL(request.url ?? "/", "http://127.0.0.1").pathname;
    requests.push(path);
    if (!ALLOWED.has(path)) {
      response.writeHead(404).end();
      return;
    }
    response.writeHead(200, { "content-type": TYPES[extname(path)] ?? "application/octet-stream" });
    response.end(readFileSync(join(site, path.slice(1))));
  });
  server = created;
  const listening = created;
  await new Promise<void>((resolve) => {
    listening.listen(0, "127.0.0.1", resolve);
  });
  const { port } = listening.address() as AddressInfo;
  return `http://127.0.0.1:${String(port)}`;
}

function open(url: string): Promise<string> {
  const args = [
    "--headless=new",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-component-update",
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
    `--user-data-dir=${join(folder, "profile")}`,
    "--virtual-time-budget=60000",
    "--dump-dom",
    url,
  ];
  return new Promise((resolve, reject) => {
    const options = { encoding: "utf8" as const, timeout: 120_000, maxBuffer: 1 << 24 };
    execFile(browser(), args, options, (error, stdout) => {
      if (error === null) resolve(stdout);
      else reject(new Error("the browser failed", { cause: error }));
    });
  });
}

interface Shown {
  rows: string[][];
  output: string;
  text?: string;
}

interface DemoResult {
  error?: string;
  samples: Record<string, Shown>;
  strategies: Record<string, string>;
  typed: Shown;
  version: string;
  stored: { local: number; session: number; cookie: string };
  sameAddress: boolean;
  resources: string[];
  origin: string;
  violations: string[];
  errors: string[];
}

const entities = (shown: Shown): string[] => [...new Set(shown.rows.map((row) => row[0]!))].sort();

function expectSamples(result: DemoResult): void {
  const { samples } = result;
  expect(Object.keys(samples).sort()).toEqual([
    "clean",
    "hindi",
    "hinglish",
    "kyc",
    "log",
    "spoken",
  ]);
  expect(entities(samples.hinglish!)).toEqual(["NAME", "PAN", "PHONE", "UPI"]);
  expect(entities(samples.hindi!)).toEqual(["AADHAAR", "NAME", "PHONE"]);
  expect(entities(samples.log!)).toEqual(["CARD", "EMAIL", "IFSC", "PAN", "UPI"]);
  expect(entities(samples.kyc!)).toEqual(["AADHAAR", "DOB", "NAME", "PAN", "PHONE", "PINCODE"]);
  expect(entities(samples.spoken!)).toEqual(["AADHAAR", "PHONE"]);
  expect(samples.clean!.rows).toEqual([]);
  expect(samples.clean!.output).toBe(samples.clean!.text);

  // Neither the table nor the masked text shows a found value.
  for (const value of ["98765 43210", "ABCPE1234F", "priya.p@okaxis", "Priya Pinto"]) {
    expect(JSON.stringify(samples.hinglish!.rows)).not.toContain(value);
    expect(samples.hinglish!.output).not.toContain(value);
  }
  expect(result.strategies.redact).toContain("[PHONE]");
  expect(result.strategies.partial).toContain("XXXXX X3210");
  expect(result.strategies.pseudonym).toContain("<PHONE_1>");
  expect(result.strategies.hash).toMatch(/PHONE_[0-9a-f]{12}/u);
  expect(result.strategies.fake).not.toContain("98765 43210");
  expect(result.typed.rows).toEqual([["PAN", "XXXXXX234F", "1.00"]]);
}

describe("documentation demo", () => {
  it("finds and masks every sample in a browser without network requests or storage", async () => {
    await prepareSite();
    const origin = await serve();
    const result = pageResult(await open(`${origin}/index.html`), "test-result") as DemoResult;

    expect(result.error).toBeUndefined();
    expect(result.errors).toEqual([]);
    expect(result.violations).toEqual([]);
    expect(result.version).toBe("indicmask 0.1.1");
    expectSamples(result);

    // Nothing stored, the address unchanged, and only the page's own files loaded.
    expect(result.stored).toEqual({ local: 0, session: 0, cookie: "" });
    expect(result.sameAddress).toBe(true);
    expect(result.resources.every((url) => url.startsWith(`${result.origin}/`))).toBe(true);
    expect(requests.length).toBeGreaterThan(0);
    expect(requests.filter((path) => !ALLOWED.has(path))).toEqual([]);
    for (const path of ["/index.html", "/demo.js", "/indicmask.js", "/demo.css"]) {
      expect(requests).toContain(path);
    }
  }, 180_000);
});
