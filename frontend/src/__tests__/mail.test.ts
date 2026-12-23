import { describe, expect, it } from "vitest";
import { describeRule, providerFor, ruleTerms } from "@/lib/mail";

describe("email automation helpers", () => {
  it("fills in the mail server for common providers", () => {
    expect(providerFor("@Gmail.com")).toMatchObject({ host: "imap.gmail.com" });
    expect(providerFor("a@zoho.in")).toMatchObject({ host: "imap.zoho.in" });
    expect(providerFor("@yahoo.co.in")).toMatchObject({ host: "imap.mail.yahoo.com" });
    expect(providerFor("a@my-company.example")).toBeNull();
    expect(providerFor("not an address")).toBeNull();
  });
  it("says plainly that Microsoft consumer mailboxes can't be connected", () => {
    const p = providerFor("@hotmail.com");
    expect(p && "unsupported" in p).toBe(true);
  });
  it("describes what a rule matches", () => {
    expect(ruleTerms(" a ,, b  c ,")).toEqual(["a", "b c"]);
    expect(describeRule({ from_contains: "", subject_contains: "" })).toBe("Every new email");
    expect(describeRule({ from_contains: "shop.example", subject_contains: "invoice, receipt" }))
      .toBe('Emails from "shop.example" and subject has "invoice" or "receipt"');
  });
});
