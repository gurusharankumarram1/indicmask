import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { VERSION } from "../src/index.js";

interface PackageJson {
  version: string;
}

function readPackageVersion(): string {
  const url = new URL("../package.json", import.meta.url);
  const pkg = JSON.parse(readFileSync(url, "utf8")) as PackageJson;
  return pkg.version;
}

describe("VERSION", () => {
  it("matches package.json", () => {
    expect(VERSION).toBe(readPackageVersion());
  });

  it("is a plain major.minor.patch string", () => {
    expect(VERSION).toMatch(/^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$/);
  });

  it("is the newest release in the changelog", () => {
    const changelog = readFileSync(new URL("../../CHANGELOG.md", import.meta.url), "utf8");
    const newest = /^## \[([0-9.]{5,14})\] - [0-9]{4}-[0-9]{2}-[0-9]{2}$/mu.exec(changelog);
    expect(newest?.[1]).toBe(VERSION);
    expect(VERSION).toBe("0.1.1");
  });
});
