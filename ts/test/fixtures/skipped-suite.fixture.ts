import { describe, expect, it } from "vitest";

describe.skip("whole suite", () => {
  it("never runs", () => {
    expect(true).toBe(true);
  });
});
