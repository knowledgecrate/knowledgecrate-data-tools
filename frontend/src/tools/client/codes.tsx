import { useEffect, useMemo, useRef, useState } from "react";
import { Download, Lock } from "lucide-react";
import JsBarcode from "jsbarcode";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Switch, Textarea } from "@/components/ui/input";
import { download } from "@/lib/format";
import {
  type Ecc, UPI_ID, drawQr, emailPayload, lowContrast, qrMatrix, qrSvg, smsPayload, telPayload, upiPayload, vcardPayload, wifiPayload,
} from "@/lib/qr";
import { MAX_SECRET_CHARS, OPEN_URL, seal } from "@/lib/secureqr";
import { Err, Toolbar } from "./common";

function Field({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return <div><Label htmlFor={id}>{label}</Label>{children}</div>;
}

/** Preview + PNG/SVG download for any QR payload. */
function QrOutput({ text, name, ecc, fg, bg, px }: { text: string; name: string; ecc: Ecc; fg: string; bg: string; px: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const res = useMemo(() => {
    if (!text) return null;
    try { return { m: qrMatrix(text, ecc) }; } catch (e) { return { error: (e as Error).message }; }
  }, [text, ecc]);
  useEffect(() => { if (res && "m" in res && res.m && canvas.current) drawQr(canvas.current, res.m, px, fg, bg); }, [res, px, fg, bg]);
  if (!res) return <p className="text-sm text-zinc-500">Fill in the fields to see your QR code.</p>;
  if ("error" in res) return <Err msg={res.error ?? null} />;
  const m = res.m!;
  return (
    <div className="space-y-3">
      <div className="inline-block rounded-xl border border-white/10 bg-white p-2">
        <canvas ref={canvas} className="h-auto w-full max-w-[280px]" style={{ imageRendering: "pixelated" }} aria-label="QR code preview" />
      </div>
      {lowContrast(fg, bg) && <p className="text-xs text-amber-200">Low contrast: many phone cameras need a dark code on a light background.</p>}
      <Toolbar>
        <Button size="sm" onClick={() => canvas.current?.toBlob((b) => b && download(b, `${name}.png`, "image/png"))}><Download className="h-4 w-4" />PNG</Button>
        <Button size="sm" variant="secondary" onClick={() => download(qrSvg(m, fg, bg), `${name}.svg`, "image/svg+xml")}><Download className="h-4 w-4" />SVG</Button>
      </Toolbar>
      <p className="text-xs text-zinc-500">{m.length}×{m.length} modules · {new TextEncoder().encode(text).length} bytes. Test-scan it before printing.</p>
    </div>
  );
}

function Look({ ecc, setEcc, fg, setFg, bg, setBg, px, setPx }: {
  ecc: Ecc; setEcc: (v: Ecc) => void; fg: string; setFg: (v: string) => void; bg: string; setBg: (v: string) => void; px: number; setPx: (v: number) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-4">
      <Field id="ecc" label="Error correction">
        <Select id="ecc" value={ecc} onChange={(e) => setEcc(e.target.value as Ecc)}>
          <option value="L">Low (7%)</option><option value="M">Medium (15%)</option><option value="Q">Quartile (25%)</option><option value="H">High (30%)</option>
        </Select>
      </Field>
      <Field id="px" label="PNG size">
        <Select id="px" value={px} onChange={(e) => setPx(Number(e.target.value))}>
          {[256, 512, 1024, 2048].map((s) => <option key={s} value={s}>{s} px</option>)}
        </Select>
      </Field>
      <Field id="fg" label="Code colour"><Input id="fg" type="color" value={fg} onChange={(e) => setFg(e.target.value)} className="h-10 p-1" /></Field>
      <Field id="bg" label="Background"><Input id="bg" type="color" value={bg} onChange={(e) => setBg(e.target.value)} className="h-10 p-1" /></Field>
    </div>
  );
}

type Kind = "text" | "url" | "wifi" | "vcard" | "email" | "phone" | "sms" | "upi";
const KINDS: { id: Kind; label: string }[] = [
  { id: "url", label: "Link" }, { id: "text", label: "Text" }, { id: "wifi", label: "Wi-Fi" }, { id: "vcard", label: "Contact" },
  { id: "email", label: "Email" }, { id: "phone", label: "Phone" }, { id: "sms", label: "SMS" }, { id: "upi", label: "UPI payment" },
];

export function QrGenerator() {
  const [kind, setKind] = useState<Kind>("url");
  const [f, setF] = useState<Record<string, string>>({ url: "https://", security: "WPA" });
  const [hidden, setHidden] = useState(false);
  const [ecc, setEcc] = useState<Ecc>("M");
  const [fg, setFg] = useState("#000000");
  const [bg, setBg] = useState("#ffffff");
  const [px, setPx] = useState(1024);
  const v = (k: string) => f[k] ?? "";
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const inp = (k: string, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <Field id={`qr-${k}`} label={label}><Input id={`qr-${k}`} value={v(k)} onChange={set(k)} autoComplete="off" {...props} /></Field>
  );

  let payload = "", problem: string | null = null;
  switch (kind) {
    case "url": payload = /^https?:\/\/\S+\.\S+/.test(v("url").trim()) ? v("url").trim() : ""; break;
    case "text": payload = v("text"); break;
    case "wifi": payload = v("ssid") ? wifiPayload(v("ssid"), v("password"), v("security") as "WPA", hidden) : ""; break;
    case "vcard": payload = v("first") || v("last") ? vcardPayload({ first: v("first"), last: v("last"), org: v("org"), title: v("title"), phone: v("phone"), email: v("email"), url: v("web"), address: v("address") }) : ""; break;
    case "email": payload = v("to") ? emailPayload(v("to"), v("subject"), v("body")) : ""; break;
    case "phone": payload = v("phone").replace(/[^\d]/g, "").length >= 3 ? telPayload(v("phone")) : ""; break;
    case "sms": payload = v("phone").replace(/[^\d]/g, "").length >= 3 ? smsPayload(v("phone"), v("text")) : ""; break;
    case "upi":
      if (v("vpa") && !UPI_ID.test(v("vpa").trim())) problem = "That doesn't look like a UPI ID (name@bank).";
      else if (v("vpa") && v("pn")) payload = upiPayload(v("vpa"), v("pn"), v("am"), v("tn"));
      break;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="QR code type">
        {KINDS.map((k) => (
          <Button key={k.id} role="tab" aria-selected={kind === k.id} size="sm" variant={kind === k.id ? "default" : "secondary"} onClick={() => setKind(k.id)}>{k.label}</Button>
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <div className="space-y-3">
          {kind === "url" && inp("url", "Web address", { type: "url", placeholder: "https://example.com" })}
          {kind === "text" && <Field id="qr-text" label="Text"><Textarea id="qr-text" rows={6} value={v("text")} onChange={set("text")} maxLength={2900} /></Field>}
          {kind === "wifi" && (<>
            {inp("ssid", "Network name (SSID)")}
            <div className="grid gap-3 sm:grid-cols-2">
              <Field id="qr-security" label="Security">
                <Select id="qr-security" value={v("security")} onChange={set("security")}>
                  <option value="WPA">WPA / WPA2 / WPA3</option><option value="WEP">WEP</option><option value="nopass">None (open)</option>
                </Select>
              </Field>
              {v("security") !== "nopass" && inp("password", "Password", { type: "text" })}
            </div>
            <Switch id="qr-hidden" label="Hidden network" checked={hidden} onChange={setHidden} />
            <p className="text-xs text-zinc-500">Anyone who scans this code can read the Wi-Fi password.</p>
          </>)}
          {kind === "vcard" && (
            <div className="grid gap-3 sm:grid-cols-2">
              {inp("first", "First name")}{inp("last", "Last name")}{inp("org", "Company")}{inp("title", "Job title")}
              {inp("phone", "Mobile", { type: "tel" })}{inp("email", "Email", { type: "email" })}{inp("web", "Website", { type: "url" })}{inp("address", "Address")}
            </div>
          )}
          {kind === "email" && (<>{inp("to", "To", { type: "email" })}{inp("subject", "Subject")}
            <Field id="qr-body" label="Message"><Textarea id="qr-body" rows={4} value={v("body")} onChange={set("body")} /></Field></>)}
          {kind === "phone" && inp("phone", "Phone number (with country code)", { type: "tel", placeholder: "+91 98765 43210" })}
          {kind === "sms" && (<>{inp("phone", "Phone number", { type: "tel" })}
            <Field id="qr-text" label="Message"><Textarea id="qr-text" rows={3} value={v("text")} onChange={set("text")} /></Field></>)}
          {kind === "upi" && (<>
            <div className="grid gap-3 sm:grid-cols-2">{inp("vpa", "UPI ID", { placeholder: "shop@okbank" })}{inp("pn", "Payee name")}
              {inp("am", "Amount in ₹ (optional)", { type: "number", min: 0, step: "0.01" })}{inp("tn", "Note (optional)", { maxLength: 80 })}</div>
            <p className="text-xs text-zinc-500">Check the UPI ID carefully: money sent to a wrong ID usually can't be recovered. Scan it with your own UPI app before sharing.</p>
          </>)}
          <Err msg={problem} />
          <Look {...{ ecc, setEcc, fg, setFg, bg, setBg, px, setPx }} />
        </div>
        <QrOutput text={payload} name={`qr-${kind}`} ecc={ecc} fg={fg} bg={bg} px={px} />
      </div>
    </div>
  );
}

export function SecureQr() {
  const [msg, setMsg] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ecc, setEcc] = useState<Ecc>("M");
  const [fg, setFg] = useState("#000000");
  const [bg, setBg] = useState("#ffffff");
  const [px, setPx] = useState(1024);

  useEffect(() => setLink(""), [msg, pw, pw2]);
  const make = async () => {
    setError(null);
    if (!msg.trim()) return setError("Enter the message to protect.");
    if (pw.length < 8) return setError("Use a password of at least 8 characters.");
    if (pw !== pw2) return setError("The passwords don't match.");
    setBusy(true);
    try { setLink(`${OPEN_URL}#${await seal(msg, pw)}`); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <div className="space-y-3">
        <Field id="sq-msg" label="Secret message (text, link, code…)">
          <Textarea id="sq-msg" rows={5} maxLength={MAX_SECRET_CHARS} value={msg} onChange={(e) => setMsg(e.target.value)} />
        </Field>
        <p className="text-right text-xs text-zinc-500">{msg.length}/{MAX_SECRET_CHARS}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="sq-pw" label="Password"><Input id="sq-pw" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Field id="sq-pw2" label="Repeat password"><Input id="sq-pw2" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
        </div>
        <p className="text-xs text-zinc-500">Encrypted on this device before the code is drawn; the message and password are never sent to us.
          There is no reset: if the password is forgotten, nobody can read the message. Tell people the password separately, not next to the code.</p>
        <Err msg={error} />
        <Button onClick={make} disabled={busy}><Lock className="h-4 w-4" />{busy ? "Encrypting…" : "Create protected QR code"}</Button>
        <Look {...{ ecc, setEcc, fg, setFg, bg, setBg, px, setPx }} />
      </div>
      <div className="space-y-2">
        <QrOutput text={link} name="protected-qr" ecc={ecc} fg={fg} bg={bg} px={px} />
        {link && <p className="text-xs text-zinc-500">Scanning opens knowledgecrate.in/q, which asks for the password and decrypts the message in the browser.</p>}
      </div>
    </div>
  );
}

const FORMATS = [
  { id: "CODE128", label: "Code 128 (any text)", hint: "Letters, digits and symbols (ASCII)." },
  { id: "CODE39", label: "Code 39", hint: "A–Z, 0–9, space and - . $ / + %" },
  { id: "EAN13", label: "EAN-13", hint: "12 digits (check digit added) or 13 digits." },
  { id: "EAN8", label: "EAN-8", hint: "7 digits (check digit added) or 8 digits." },
  { id: "UPC", label: "UPC-A", hint: "11 digits (check digit added) or 12 digits." },
  { id: "ITF14", label: "ITF-14", hint: "13 digits (check digit added) or 14 digits." },
  { id: "ITF", label: "Interleaved 2 of 5", hint: "An even number of digits." },
  { id: "codabar", label: "Codabar", hint: "Digits and - $ : / . + (start/stop A–D optional)." },
  { id: "MSI", label: "MSI", hint: "Digits only." },
  { id: "pharmacode", label: "Pharmacode", hint: "A number from 3 to 131070." },
];

/** JsBarcode colours its SVG with style="" attributes, which our CSP (style-src 'self') ignores, so the
 *  background would turn black. Move them to SVG presentation attributes, which CSP allows. */
export function cspSafe(svg: SVGSVGElement) {
  svg.querySelectorAll("[style]").forEach((el) => {
    const css = el.getAttribute("style") || "";
    const fill = /fill:\s*([^;]+)/.exec(css)?.[1]?.trim();
    if (fill) el.setAttribute("fill", fill);
    if (/^\s*font:/.test(css)) { el.setAttribute("font-family", "monospace"); el.setAttribute("font-size", "20"); }
    el.removeAttribute("style");
  });
  svg.removeAttribute("style");
}

export function BarcodeGenerator() {
  const [format, setFormat] = useState("CODE128");
  const [value, setValue] = useState("KC-12345");
  const [showText, setShowText] = useState(true);
  const [height, setHeight] = useState(100);
  const [width, setWidth] = useState(2);
  const [error, setError] = useState<string | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const hint = FORMATS.find((f) => f.id === format)?.hint;

  useEffect(() => {
    if (!svg.current) return;
    setError(null);
    if (!value) { svg.current.innerHTML = ""; return; }
    try {
      JsBarcode(svg.current, value, {
        format, displayValue: showText, height, width, margin: 10, background: "#ffffff", lineColor: "#000000", font: "monospace",
        valid: (ok: boolean) => { if (!ok) setError(`That value can't be encoded as ${format}. ${hint ?? ""}`); },
      });
      cspSafe(svg.current);
    } catch { setError(`That value can't be encoded as ${format}. ${hint ?? ""}`); }
  }, [format, value, showText, height, width, hint]);

  const svgText = () => new XMLSerializer().serializeToString(svg.current!);
  const png = () => {
    const s = svg.current!;
    const w = s.width.baseVal.value, h = s.height.baseVal.value, scale = 3;
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = w * scale; c.height = h * scale;
      const ctx = c.getContext("2d")!;
      ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(img, 0, 0, c.width, c.height);
      c.toBlob((b) => b && download(b, `barcode-${format.toLowerCase()}.png`, "image/png"));
    };
    img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svgText())}`;
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="bc-format" label="Barcode type">
          <Select id="bc-format" value={format} onChange={(e) => setFormat(e.target.value)}>{FORMATS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}</Select>
        </Field>
        <Field id="bc-value" label="Value"><Input id="bc-value" value={value} maxLength={80} onChange={(e) => setValue(e.target.value)} autoComplete="off" /></Field>
      </div>
      <p className="text-xs text-zinc-500">{hint}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field id="bc-h" label={`Bar height: ${height}px`}><input id="bc-h" type="range" min={30} max={200} value={height} onChange={(e) => setHeight(Number(e.target.value))} className="w-full" /></Field>
        <Field id="bc-w" label={`Bar width: ${width}`}><input id="bc-w" type="range" min={1} max={4} value={width} onChange={(e) => setWidth(Number(e.target.value))} className="w-full" /></Field>
        <div className="pt-6"><Switch id="bc-text" label="Show text" checked={showText} onChange={setShowText} /></div>
      </div>
      <Err msg={error} />
      <div className={`overflow-x-auto rounded-xl border border-white/10 bg-white p-3 ${error || !value ? "hidden" : ""}`}><svg ref={svg} className="mx-auto block" aria-label="Barcode preview" /></div>
      <Toolbar>
        <Button size="sm" disabled={!!error || !value} onClick={png}><Download className="h-4 w-4" />PNG</Button>
        <Button size="sm" variant="secondary" disabled={!!error || !value} onClick={() => download(svgText(), `barcode-${format.toLowerCase()}.svg`, "image/svg+xml")}><Download className="h-4 w-4" />SVG</Button>
      </Toolbar>
      <p className="text-xs text-zinc-500">Retail EAN/UPC numbers must be issued to your company by GS1; making the barcode image doesn't register a number.</p>
    </div>
  );
}
