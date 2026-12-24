import { describe, expect, it } from "vitest";
import { amountDue, gstSplit, gstinProblem, stateName, toPublic } from "@/lib/gst";

describe("GSTIN check", () => {
  it("accepts a well-formed GSTIN in any case", () => {
    expect(gstinProblem("29ABCDE1234F1ZW")).toBeNull();
    expect(gstinProblem(" 29abcde1234f1zw ")).toBeNull();
    expect(stateName("29")).toBe("Karnataka");
  });
  it("explains what is wrong", () => {
    expect(gstinProblem("29ABCDE1234F1ZX")).toMatch(/check digit/);
    expect(gstinProblem("99ABCDE1234F1ZW")).toMatch(/state code/);
    expect(gstinProblem("29ABCD01234F1ZW")).toMatch(/PAN/);
    expect(gstinProblem("29ABCDE1234F1AW")).toMatch(/always Z/);
    expect(gstinProblem("29ABCDE")).toMatch(/15 letters/);
  });
});

describe("GST sums (same as the server)", () => {
  it("adds GST on top", () => {
    expect(gstSplit(9900, 18, false)).toEqual({ base: 9900, gst: 1782, total: 11682 });
    expect(gstSplit(99900, 18, false).total).toBe(117882);
  });
  it("takes GST out of an inclusive price", () => {
    expect(gstSplit(9900, 18, true)).toEqual({ base: 8390, gst: 1510, total: 9900 });
  });
  it("charges the listed price when not registered", () => {
    expect(amountDue(9900, { gst: false, rate: 0, inclusive: true })).toBe(9900);
    expect(amountDue(9900, undefined)).toBe(9900);
    const t = toPublic({ gst_registered: true, gstin: "", state_code: "", sac_code: "", gst_rate_percent: 18, prices_include_gst: false });
    expect(amountDue(9900, t)).toBe(11682);
  });
});

import { EMPTY_BILL, billProblem } from "@/components/BillingFields";

describe("billing details on requests and grants", () => {
  it("needs a state for GST invoices, not for receipts", () => {
    expect(billProblem(EMPTY_BILL, true)).toMatch(/state/);
    expect(billProblem(EMPTY_BILL, false)).toBeNull();
    expect(billProblem({ ...EMPTY_BILL, state: "29" }, true)).toBeNull();
  });
  it("checks a buyer GSTIN and its state", () => {
    expect(billProblem({ ...EMPTY_BILL, gstin: "29ABCDE1234F1ZX", name: "A" }, true)).toMatch(/check digit/);
    expect(billProblem({ ...EMPTY_BILL, gstin: "29ABCDE1234F1ZW", state: "27", name: "A" }, true)).toMatch(/Karnataka/);
    expect(billProblem({ ...EMPTY_BILL, gstin: "29ABCDE1234F1ZW" }, true)).toMatch(/business name/);
    expect(billProblem({ ...EMPTY_BILL, gstin: "29ABCDE1234F1ZW", name: "A" }, true)).toBeNull();
  });
});
