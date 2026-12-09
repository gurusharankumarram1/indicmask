// Config used only by no-skip.test.ts to run the deliberately bad fixture suites.
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["test/fixtures/**/*.fixture.ts"],
    allowOnly: false,
    reporters: ["default", "./test/support/no-skip-reporter.ts"],
  },
});
