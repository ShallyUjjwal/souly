import { describe, expect, it } from "vitest";

import { executedSql } from "./types";

describe("executedSql", () => {
  it("returns the validator-normalized SQL that actually ran", () => {
    expect(
      executedSql({ query: "select 1 from t", validated: true, executed_query: "SELECT 1 FROM t" }),
    ).toBe("SELECT 1 FROM t");
  });

  it("falls back to the proposal for older validated analyses without executed_query", () => {
    expect(executedSql({ query: "SELECT 1 FROM t", validated: true })).toBe("SELECT 1 FROM t");
  });

  it("never presents a rejected proposal as executed", () => {
    expect(
      executedSql({ query: "DELETE FROM t", validated: false, rejection_reasons: ["NON_READ_ONLY"] }),
    ).toBeNull();
    expect(executedSql(null)).toBeNull();
  });
});
