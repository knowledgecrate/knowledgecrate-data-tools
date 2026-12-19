import { describe, expect, it } from "vitest";
import { convert, fmt } from "@/lib/units";
import { CFT_PER_CBM, cartonCbm, totals } from "@/lib/cbm";
import { emailPayload, qrMatrix, qrSvg, upiPayload, vcardPayload, wifiPayload, UPI_ID, lowContrast } from "@/lib/qr";
import { open, seal, WrongPassword } from "@/lib/secureqr";
import { fxConvert } from "@/tools/client/calc";
import { cspSafe } from "@/tools/client/codes";

describe("unit converter", () => {
  it("converts length, area, volume, weight and temperature", () => {
    expect(convert(10, "length", "mm", "cm")).toBeCloseTo(1);
    expect(convert(1, "length", "in", "cm")).toBeCloseTo(2.54);
    expect(convert(1, "area", "m2", "ft2")).toBeCloseTo(10.7639, 3);
    expect(convert(1, "area", "acre", "cent")).toBeCloseTo(100);
    expect(convert(1, "area", "guntha", "yd2")).toBeCloseTo(121);
    expect(convert(1, "volume", "m3", "ft3")).toBeCloseTo(35.3147, 3);
    expect(convert(1, "weight", "quintal", "kg")).toBe(100);
    expect(convert(1, "weight", "kg", "lb")).toBeCloseTo(2.20462, 4);
    expect(convert(100, "temperature", "c", "f")).toBeCloseTo(212);
    expect(convert(32, "temperature", "f", "k")).toBeCloseTo(273.15);
    expect(convert(1, "data", "GiB", "MB")).toBeCloseTo(1073.741824);
  });
  it("formats numbers readably", () => {
    expect(fmt(1234567.891)).toBe("1,234,567.9");
    expect(fmt(0.000123456)).toBe("0.000123456");
    expect(fmt(NaN)).toBe("–");
  });
});

describe("CBM calculator", () => {
  it("computes CBM, CFT and chargeable weight", () => {
    expect(cartonCbm({ l: 100, w: 100, h: 100, qty: 2 }, "cm")).toBeCloseTo(2);
    const t = totals([{ l: 60, w: 40, h: 40, qty: 10, kg: 12 }], "cm", 5000);
    expect(t.cbm).toBeCloseTo(0.96);
    expect(t.cft).toBeCloseTo(0.96 * CFT_PER_CBM);
    expect(t.volKg).toBeCloseTo(192);
    expect(t.grossKg).toBe(120);
    expect(t.chargeableKg).toBeCloseTo(192);
    expect(cartonCbm({ l: 1, w: 1, h: 1, qty: 1 }, "ft")).toBeCloseTo(1 / CFT_PER_CBM);
  });
});

describe("QR payloads", () => {
  it("escapes Wi-Fi fields", () => {
    expect(wifiPayload('My;Net', 'p:a"ss\\', "WPA")).toBe('WIFI:T:WPA;S:My\\;Net;P:p\\:a\\"ss\\\\;;');
    expect(wifiPayload("Open", "ignored", "nopass", true)).toBe("WIFI:T:nopass;S:Open;H:true;;");
  });
  it("builds email, vCard and UPI payloads", () => {
    expect(emailPayload("a@b.in", "Hi there", "")).toBe("mailto:a@b.in?subject=Hi%20there");
    const v = vcardPayload({ first: "Asha", last: "Rao", org: "A, B; C", phone: "+91 98765-43210" });
    expect(v).toContain("N:Rao;Asha;;;");
    expect(v).toContain("ORG:A\\, B\\; C");
    expect(v).toContain("TEL;TYPE=CELL:+919876543210");
    expect(upiPayload("shop@okbank", "My Shop", "150", "Order 7")).toBe("upi://pay?pa=shop%40okbank&pn=My%20Shop&am=150.00&cu=INR&tn=Order%207");
    expect(UPI_ID.test("shop@okbank")).toBe(true);
    expect(UPI_ID.test("not a upi")).toBe(false);
  });
  it("encodes UTF-8 and renders SVG", () => {
    const m = qrMatrix("नमस्ते https://knowledgecrate.in", "M");
    expect(m.length).toBeGreaterThanOrEqual(21);
    const svg = qrSvg(m, "#112233", "#ffffff");
    expect(svg).toContain('fill="#112233"');
    expect(() => qrSvg(m, "red", "#fff")).toThrow();
    expect(() => qrMatrix("x".repeat(4000), "H")).toThrow(/too much data/);
    expect(lowContrast("#ffffff", "#000000")).toBe(true);
    expect(lowContrast("#000000", "#ffffff")).toBe(false);
  });
});

describe("password-protected QR", () => {
  const c = globalThis.crypto;
  it("round-trips and rejects a wrong password", async () => {
    const frag = await seal("vault code 4417 ✓", "correct horse", c, 1000);
    expect(frag).toMatch(/^v1\.[\w-]{22}\.[\w-]{16}\.[\w-]+$/);
    expect(await open(frag, "correct horse", c, 1000)).toBe("vault code 4417 ✓");
    await expect(open(frag, "wrong", c, 1000)).rejects.toBeInstanceOf(WrongPassword);
    const parts = frag.split(".");
    parts[3] = parts[3].slice(0, -2) + (parts[3].endsWith("A") ? "BB" : "AA");
    await expect(open(parts.join("."), "correct horse", c, 1000)).rejects.toBeInstanceOf(WrongPassword);
    await expect(open("v2.x.y.z", "p", c, 1000)).rejects.toThrow(/not a KnowledgeCrate/);
    await expect(open("v1.@@.y.z", "p", c, 1000)).rejects.toThrow(/damaged/);
  });
});

describe("currency and barcode helpers", () => {
  it("cross-converts through EUR", () => {
    const rates = { EUR: 1, USD: 1.1, INR: 92.4 };
    expect(fxConvert(1, "USD", "INR", rates)).toBeCloseTo(84);
    expect(fxConvert(1, "EUR", "XYZ", rates)).toBeNaN();
  });
  it("moves JsBarcode inline styles to presentation attributes (CSP)", () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("style", "transform: translate(0,0)");
    svg.innerHTML = '<rect style="fill:#ffffff;"/><g style="fill:#000000;"><text style="font: 20px monospace">1</text></g>';
    cspSafe(svg);
    expect(svg.querySelector("[style]")).toBeNull();
    expect(svg.querySelector("rect")!.getAttribute("fill")).toBe("#ffffff");
    expect(svg.querySelector("g")!.getAttribute("fill")).toBe("#000000");
    expect(svg.querySelector("text")!.getAttribute("font-family")).toBe("monospace");
  });
});
