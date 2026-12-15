import { describe, expect, it } from "vitest";
import { buildUpdateBody, formatNumber, validateImageFile, validateRows } from "./utils.js";

describe("validateImageFile (FR-10)", () => {
  it("accepts JPEG and PNG up to 5 MB", () => {
    expect(validateImageFile({ type: "image/jpeg", size: 1000 })).toBeNull();
    expect(validateImageFile({ type: "image/png", size: 5 * 1024 * 1024 })).toBeNull();
  });
  it("rejects other types, large and empty files with a clear message", () => {
    expect(validateImageFile({ type: "image/gif", size: 10 })).toMatch(/JPEG and PNG/);
    expect(validateImageFile({ type: "image/png", size: 5 * 1024 * 1024 + 1 })).toMatch(/5 MB/);
    expect(validateImageFile({ type: "image/png", size: 0 })).toMatch(/empty/);
    expect(validateImageFile(null)).toMatch(/Choose a photo/);
  });
});

describe("helpers", () => {
  it("formats numbers", () => {
    expect(formatNumber(534.7)).toBe("534.7");
    expect(formatNumber(6)).toBe("6");
    expect(formatNumber(undefined)).toBe("-");
  });
  it("builds a full-replacement update body", () => {
    const meal = { title: "Lunch", mealType: "lunch", eatenAt: "2026-11-18T13:00:00Z", imagePath: "uploads/a/b.jpg", notes: null };
    const body = buildUpdateBody(meal, [{ name: " Egg ", grams: "50", confidence: 0.8 }]);
    expect(body.ingredients).toEqual([{ name: "Egg", grams: 50, confidence: 0.8 }]);
    expect(body.notes).toBeUndefined();
  });
  it("validates edited rows", () => {
    expect(validateRows([{ name: "egg", grams: 50 }, { name: "x", grams: 50 }, { name: "rice", grams: 0 }])).toEqual({
      1: "Enter an ingredient name (at least 2 characters).",
      2: "Grams must be between 1 and 2000.",
    });
  });
});
