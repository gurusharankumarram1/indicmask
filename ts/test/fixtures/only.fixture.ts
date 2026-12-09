import { expect, it } from "vitest";

it.only("focused", () => {
  expect(true).toBe(true);
});

it("ignored because of only", () => {
  expect(true).toBe(true);
});
