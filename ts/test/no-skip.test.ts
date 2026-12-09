import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const tsRoot = fileURLToPath(new URL("..", import.meta.url));
const vitestCli = fileURLToPath(new URL("../node_modules/vitest/vitest.mjs", import.meta.url));
const fixtureConfig = "test/fixtures/vitest.fixtures.config.ts";

interface RunResult {
  status: number | null;
  output: string;
}

function runFixture(name: string): RunResult {
  const proc = spawnSync(
    process.execPath,
    [vitestCli, "run", "--config", fixtureConfig, `test/fixtures/${name}.fixture.ts`],
    { cwd: tsRoot, encoding: "utf8", env: { ...process.env, NO_COLOR: "1" } },
  );
  return { status: proc.status, output: `${proc.stdout}${proc.stderr}` };
}

describe("no-skip reporter", { timeout: 60_000 }, () => {
  it("passes a run without skipped tests", () => {
    const result = runFixture("clean");
    expect(result.status, result.output).toBe(0);
  });

  it.each(["skipped", "todo", "skipped-suite"])("fails a run with %s tests", (name) => {
    const result = runFixture(name);
    expect(result.status, result.output).not.toBe(0);
    expect(result.output).toContain("skipped tests are not allowed");
  });

  it("fails a run that uses .only", () => {
    const result = runFixture("only");
    expect(result.status, result.output).not.toBe(0);
  });
});
