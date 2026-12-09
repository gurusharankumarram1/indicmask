// Vitest reporter that fails the run when any test is skipped or marked todo.
// Skipped tests hide missing coverage, so a run that skips anything has failed.
import type { Reporter, TestModule } from "vitest/node";

export default class NoSkipReporter implements Reporter {
  onTestRunEnd(testModules: readonly TestModule[]): void {
    const offenders: string[] = [];
    for (const testModule of testModules) {
      for (const test of testModule.children.allTests()) {
        if (test.result().state === "skipped") {
          offenders.push(`${testModule.moduleId} > ${test.fullName} (${test.options.mode})`);
        }
      }
    }
    if (offenders.length === 0) {
      return;
    }
    console.error("\nskipped tests are not allowed:");
    for (const offender of offenders) {
      console.error(`  ${offender}`);
    }
    process.exitCode = 1;
  }
}
