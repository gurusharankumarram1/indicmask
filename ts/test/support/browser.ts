// The headless browser for the browser tests: the one named by
// INDICMASK_BROWSER, or the first installed Edge, Chrome or Chromium found in
// the usual places. A missing browser fails the test; it is never skipped.
import { existsSync } from "node:fs";

const CANDIDATES = [
  process.env.INDICMASK_BROWSER,
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
  "/usr/bin/microsoft-edge",
];

export function browser(): string {
  const found = CANDIDATES.find((path) => path !== undefined && path !== "" && existsSync(path));
  if (found === undefined) {
    throw new Error("no Chromium-based browser found: set INDICMASK_BROWSER to its executable");
  }
  return found;
}

// Prints the page's text between RESULT and END, decoded from the dumped DOM.
export function pageResult(dom: string, id: string): unknown {
  const match = new RegExp(`id="${id}">RESULT(.*?)END<`, "su").exec(dom);
  if (match === null) throw new Error(`no result in the page: ${dom.slice(0, 300)}`);
  const json = match[1]!.replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");
  return JSON.parse(json) as unknown;
}
