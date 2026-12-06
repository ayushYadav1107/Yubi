import { describe, expect, it } from "vitest";

import { describeError } from "./api";
import { bp, niceBound, parseQuotesCsv, pct, rejectionReason, toCsv } from "./format";

describe("parseQuotesCsv", () => {
  it("reads header, decimal and percent yields, prices, and default settlement", () => {
    const { quotes, problems } = parseQuotesCsv(
      "bond_id,settlement,clean_price,yield\nGS-718-2033,2026-07-07,99.10,\nNBFC,,,7.25%\n# comment\nUST\t2026-07-08\t\t0.05",
      "2026-01-01",
    );
    expect(problems).toEqual([]);
    expect(quotes).toEqual([
      { bond_id: "GS-718-2033", settlement: "2026-07-07", clean_price: 99.1 },
      { bond_id: "NBFC", settlement: "2026-01-01", yield: 0.0725 },
      { bond_id: "UST", settlement: "2026-07-08", yield: 0.05 },
    ]);
  });

  it("skips malformed lines with a reason, keeps the rest", () => {
    const { quotes, problems } = parseQuotesCsv("A,07/07/2026,99,\nB,2026-07-07,abc,\nC,2026-07-07,100,");
    expect(quotes.map((q) => q.bond_id)).toEqual(["C"]);
    expect(problems).toHaveLength(2);
    expect(problems[0]).toMatch(/line 1: settlement/);
    expect(problems[1]).toMatch(/line 2: .*not a number/);
  });

  it("leaves 'both price and yield' to the API, which reports it per row", () => {
    const { quotes } = parseQuotesCsv("A,2026-07-07,99,0.07");
    expect(quotes[0]).toMatchObject({ clean_price: 99, yield: 0.07 });
  });
});

describe("describeError", () => {
  it("passes through a string detail", () => {
    expect(describeError(422, { detail: "unknown curve type 'swap'" })).toBe("unknown curve type 'swap'");
  });
  it("flattens FastAPI validation errors without the 'body' prefix", () => {
    const body = { detail: [{ loc: ["body", "quotes", 0, "clean_price"], msg: "Input should be greater than 0" }] };
    expect(describeError(422, body)).toBe("quotes.0.clean_price: Input should be greater than 0");
  });
  it("falls back to the status code", () => {
    expect(describeError(502, null)).toBe("request failed (HTTP 502)");
  });
});

describe("niceBound", () => {
  it.each([
    [5.45, 8], [-5.45, -8], [365, 500], [1.1, 1.5], [0.07, 0.1], [0, 0],
  ])("%d -> %d", (v, want) => {
    expect(niceBound(v)).toBeCloseTo(want, 12);
  });
  it("always leaves at least 30% headroom", () => {
    for (let v = 0.013; v < 1e6; v *= 1.37) expect(niceBound(v)).toBeGreaterThanOrEqual(v * 1.3 - 1e-9);
  });
});

describe("formatting", () => {
  it("formats percent, bp and missing values", () => {
    expect(pct(0.0734293, 3)).toBe("7.343%");
    expect(bp(-24.36)).toBe("−24.4 bp");
    expect(bp(12)).toBe("+12.0 bp");
    expect(pct(null)).toBe("–");
    expect(pct(Number.NaN)).toBe("–");
  });

  it("toCsv flattens nested objects and quotes awkward cells", () => {
    const csv = toCsv([{ id: "a,b", krd: { "2y": 1.5 }, note: 'say "hi"' }, { id: "c", extra: null }]);
    expect(csv.split("\n")).toEqual(['id,krd.2y,note,extra', '"a,b",1.5,"say ""hi""",', "c,,,"]);
  });
});

describe("rejectionReason", () => {
  it("maps engine messages to plain categories, with a fallback", () => {
    expect(rejectionReason("unknown bond_id 'X'")).toBe("Unknown bond");
    expect(rejectionReason("GS-718-2033: settlement 2040-01-01 is on/after redemption")).toBe("Settles after maturity");
    expect(rejectionReason("price 5 implies a yield above 10")).toBe("Price out of range");
    expect(rejectionReason("something new")).toBe("Rejected");
  });
});
