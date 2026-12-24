"""Invoices for paid passes.

GST-registered (Admin → Plans → GST): a tax invoice with the supplier's GSTIN, the SAC code, place of
supply (the buyer's state) and CGST + SGST (same state) or IGST (other state). Not registered: a receipt
without tax. The amount received is the total; the taxable value is worked back from it at the GST rate.

Numbers are {prefix}/{financial year}/{serial}, e.g. KC/26-27/0001, at most 16 characters, running on
without gaps within each financial year (April to March, India time): the counter row is updated in the
same transaction as the invoice, so a failed grant doesn't use up a number.

Everything printed is frozen in Invoice.data when issued. This module checks the details are complete
and does the sums; it makes no tax ruling (the owner confirms rate, SAC and wording with their CA).
"""
from __future__ import annotations

import os
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Invoice, Plan, PlanGrant, User
from app.services import gst, settings_store

IST = ZoneInfo("Asia/Kolkata")
PREFIX_RE = re.compile(r"[A-Z0-9]{1,4}")
PERIOD_TEXT = {"month": "1 month", "year": "1 year"}


class InvoiceError(ValueError):
    pass


def financial_year(d: datetime) -> str:
    """26-27 for any date from 1 April 2026 to 31 March 2027 (India time)."""
    local = d.astimezone(IST)
    start = local.year if local.month >= 4 else local.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def next_number(db: Session, prefix: str, fy: str) -> str:
    """Take the next serial for the financial year. The row stays locked until the transaction ends."""
    seq = db.execute(text("INSERT INTO invoice_counters (fy, last) VALUES (:fy, 1) "
                          "ON CONFLICT (fy) DO UPDATE SET last = invoice_counters.last + 1 RETURNING last"), {"fy": fy}).scalar_one()
    return f"{prefix}/{fy}/{seq:04d}"


_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _under_100(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _under_1000(n: int) -> str:
    h, r = divmod(n, 100)
    return " ".join(x for x in ((_ONES[h] + " Hundred") if h else "", _under_100(r) if r else "") if x)


def words(n: int) -> str:
    """Indian numbering in words: 117882 → One Lakh Seventeen Thousand Eight Hundred Eighty Two."""
    if n == 0:
        return "Zero"
    parts = []
    for name, size in (("Crore", 10_000_000), ("Lakh", 100_000), ("Thousand", 1000)):
        q, n = divmod(n, size)
        if q:
            parts.append(f"{words(q) if q >= 100 else _under_100(q)} {name}")
    if n:
        parts.append(_under_1000(n))
    return " ".join(parts)


def amount_in_words(paise: int) -> str:
    r, p = divmod(paise, 100)
    return f"Rupees {words(r)}" + (f" and {_under_100(p)} Paise" if p else "") + " Only"


def clean_buyer(b: dict, registered: bool) -> dict:
    """Billing details from a request or the grant form. Raises InvoiceError."""
    name = (b.get("name") or "").strip()[:200]
    address = (b.get("address") or "").strip()[:500]
    state = (b.get("state") or "").strip()
    g = (b.get("gstin") or "").strip().upper()
    if state and state not in gst.STATES:
        raise InvoiceError("Choose the buyer's state.")
    if g:
        problem = gst.gstin_problem(g)
        if problem:
            raise InvoiceError("Buyer's GSTIN: " + problem)
        if state and state != g[:2]:
            raise InvoiceError(f"The buyer's GSTIN is from {gst.STATES[g[:2]]}, but the state chosen is {gst.STATES[state]}.")
        state = g[:2]
        if not name:
            raise InvoiceError("Enter the business name that goes with the buyer's GSTIN.")
    if registered and not state:
        raise InvoiceError("Choose the buyer's state (the place of supply on a GST invoice).")
    return {"name": name, "address": address, "state": state, "gstin": g}


def issue(db: Session, *, user: User, grant: PlanGrant, plan: Plan, total_paise: int, buyer: dict,
          by: uuid.UUID | None) -> Invoice:
    """Create the invoice for a pass in the caller's transaction. Raises InvoiceError when details are missing."""
    tax = settings_store.get(db, "tax")
    legal = settings_store.get(db, "privacy")
    registered = bool(tax.get("gst_registered"))
    if total_paise <= 0:
        raise InvoiceError("Enter the amount received to issue an invoice.")
    if not legal.get("legal_name") or not legal.get("postal_address"):
        raise InvoiceError("Fill in your legal name and postal address in Settings → privacy before issuing invoices.")
    prefix = (tax.get("invoice_prefix") or "KC").upper()
    if registered:
        if not tax.get("gstin") or not tax.get("state_code"):
            raise InvoiceError("Fill in your GSTIN and state in Plans → GST before issuing invoices.")
        if not tax.get("sac_code"):
            raise InvoiceError("Add your SAC code in Plans → GST before issuing GST invoices.")
    b = clean_buyer(buyer, registered)
    b["email"] = user.email
    issued = datetime.now(IST)
    fy = financial_year(issued)
    number = next_number(db, prefix, fy)
    start, end = grant.starts_at.astimezone(IST), grant.ends_at.astimezone(IST)
    period = PERIOD_TEXT.get(grant.period, f"{(grant.ends_at - grant.starts_at).days} days")
    line = {"description": f"KnowledgeCrate {plan.name} plan, {period} ({start:%d %b %Y} to {end:%d %b %Y})", "qty": 1}
    seller = {"name": legal["legal_name"], "address": legal["postal_address"], "site": "knowledgecrate.in"}
    data: dict = {"seller": seller, "buyer": b, "line": line, "issued_on": issued.strftime("%d %b %Y"),
                  "total": total_paise, "words": amount_in_words(total_paise), "reference": grant.reference or ""}
    if registered:
        rate = int(tax["gst_rate_percent"])
        s = gst.split(total_paise, rate, inclusive=True)
        seller |= {"gstin": tax["gstin"], "state": tax["state_code"], "state_name": gst.STATES[tax["state_code"]]}
        b["state_name"] = gst.STATES[b["state"]]
        line |= {"sac": tax["sac_code"], "taxable": s["base"]}
        same = b["state"] == tax["state_code"]
        half = rate / 2
        if same:
            cgst = (s["gst"] + 1) // 2
            data["taxes"] = [{"name": "CGST", "rate": half, "amount": cgst}, {"name": "SGST" if tax["state_code"] not in _UT else "UTGST", "rate": half, "amount": s["gst"] - cgst}]
        else:
            data["taxes"] = [{"name": "IGST", "rate": rate, "amount": s["gst"]}]
        data |= {"taxable": s["base"], "gst": s["gst"], "rate": rate, "place_of_supply": f"{b['state']} - {b['state_name']}",
                 "reverse_charge": False}
    else:
        if b.get("state"):
            b["state_name"] = gst.STATES[b["state"]]
        line["amount"] = total_paise
    inv = Invoice(number=number, fy=fy, kind="tax_invoice" if registered else "receipt", user_id=user.id, grant_id=grant.id,
                  issued_at=issued, total_paise=total_paise, data=data, issued_by=by)
    db.add(inv)
    db.flush()
    return inv


# Union territories without a legislature charge UTGST instead of SGST.
_UT = {"04", "26", "31", "35", "38", "97"}


def view(inv: Invoice, with_email: bool = False) -> dict:
    d = {"id": str(inv.id), "number": inv.number, "kind": inv.kind, "issued_at": inv.issued_at.isoformat(),
         "total_paise": inv.total_paise, "cancelled": inv.cancelled_at is not None,
         "cancel_reason": inv.cancel_reason, "grant_id": str(inv.grant_id) if inv.grant_id else None}
    if with_email:
        d["email"] = inv.data.get("buyer", {}).get("email", "")
        d["buyer_name"] = inv.data.get("buyer", {}).get("name", "")
    return d


def file_name(inv: Invoice) -> str:
    return "invoice-" + inv.number.replace("/", "-") + ".pdf"


# ------------------------------------------------------------------ PDF
_FONT_DIRS = ("/usr/share/fonts/truetype/dejavu",)


def _font_dir() -> str | None:
    return next((d for d in _FONT_DIRS if os.path.exists(os.path.join(d, "DejaVuSans.ttf"))), None)


def _money(paise: int, rupee: str) -> str:
    r, p = divmod(paise, 100)
    s = str(r)
    if len(s) > 3:  # Indian grouping: 1,17,882
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}(?=(?:\d{2})*$)", head))
        s = f"{head},{tail}"
    return f"{rupee}{s}.{p:02d}"


def _rate(r: float) -> str:
    return f"{r:g}%"


class _Pen:
    """Draws text on a PyMuPDF page with DejaVu Sans (or Helvetica and "Rs." when that font is missing)."""

    def __init__(self, page, fonts: str | None):
        import fitz

        self.page = page
        if fonts:
            self.reg = fitz.Font(fontfile=os.path.join(fonts, "DejaVuSans.ttf"))
            self.bold = fitz.Font(fontfile=os.path.join(fonts, "DejaVuSans-Bold.ttf"))
            page.insert_font(fontname="kc", fontbuffer=self.reg.buffer)
            page.insert_font(fontname="kcb", fontbuffer=self.bold.buffer)
            self.names = ("kc", "kcb")
            self.rupee = "\u20b9"
        else:
            self.reg, self.bold = fitz.Font("helv"), fitz.Font("hebo")
            self.names = ("helv", "hebo")
            self.rupee = "Rs. "

    def width(self, t: str, size: float, bold=False) -> float:
        return (self.bold if bold else self.reg).text_length(t, fontsize=size)

    def text(self, x: float, y: float, t: str, size=9.5, bold=False, colour=(0.07, 0.07, 0.07), right: float | None = None):
        if right is not None:
            x = right - self.width(t, size, bold)
        self.page.insert_text((x, y), t, fontname=self.names[bold], fontsize=size, color=colour)

    def wrap(self, t: str, w: float, size=9.5, bold=False) -> list[str]:
        out: list[str] = []
        for para in str(t or "").splitlines() or [""]:
            line = ""
            for word in para.split():
                trial = f"{line} {word}".strip()
                if line and self.width(trial, size, bold) > w:
                    out.append(line)
                    line = word
                else:
                    line = trial
            if line:
                out.append(line)
        return out

    def block(self, x: float, y: float, lines: list[tuple[str, bool]], w: float, size=9.5, lead=13.0) -> float:
        """Lines of (text, bold), each wrapped to width w; returns the y below the block."""
        for t, b in lines:
            for ln in self.wrap(t, w, size, b):
                self.text(x, y, ln, size, b)
                y += lead
        return y


GREY = (0.33, 0.33, 0.33)
RULE = (0.6, 0.6, 0.6)


def _draw(page, inv: Invoice, pen: _Pen) -> None:
    import fitz

    d = inv.data
    s, b, ln = d["seller"], d["buyer"], d["line"]
    tax = inv.kind == "tax_invoice"
    m = lambda v: _money(v, pen.rupee)  # noqa: E731
    L, R = 42.0, page.rect.width - 42.0
    W = R - L

    def rule(y, x0=L, x1=R, width=0.6):
        page.draw_line((x0, y), (x1, y), color=RULE, width=width)

    pen.text(L, 64, "TAX INVOICE" if tax else "RECEIPT", 18, True)
    pen.text(L, 64, s.get("site", ""), 9, colour=GREY, right=R)
    y = 84.0
    if inv.cancelled_at:
        top = y
        y = pen.block(L + 6, y + 15, [(f"CANCELLED on {inv.cancelled_at.astimezone(IST):%d %b %Y}: {inv.cancel_reason or ''}", True)], W - 12, 11, 15)
        page.draw_rect(fitz.Rect(L, top, R, y - 4), color=(0.7, 0, 0.1), width=1)
        y += 6
    y += 10
    col = L + W * 0.52
    pen.text(L, y, "SUPPLIER", 7.5, True, GREY)
    pen.text(col, y, "INVOICE DETAILS" if tax else "RECEIPT DETAILS", 7.5, True, GREY)
    sup = [(s["name"], True)] + [(x, False) for x in str(s["address"]).splitlines() if x.strip()]
    if tax:
        sup += [(f"GSTIN: {s['gstin']}", True), (f"State: {s['state_name']} (code {s['state']})", False)]
    det = [(f"{'Invoice' if tax else 'Receipt'} number: {inv.number}", True), (f"Date: {d['issued_on']}", False)]
    if tax:
        det += [(f"Place of supply: {d['place_of_supply']}", False), ("Reverse charge: No", False)]
    if d.get("reference"):
        det.append((f"Payment reference: {d['reference']}", False))
    y = max(pen.block(L, y + 14, sup, col - L - 12), pen.block(col, y + 14, det, R - col)) + 10
    pen.text(L, y, "BILLED TO", 7.5, True, GREY)
    buyer = [(b.get("name") or b.get("email", ""), True)]
    if b.get("name"):
        buyer.append((b.get("email", ""), False))
    buyer += [(x, False) for x in str(b.get("address") or "").splitlines() if x.strip()]
    if b.get("gstin"):
        buyer.append((f"GSTIN: {b['gstin']}", True))
    if b.get("state_name"):
        buyer.append((f"State: {b['state_name']} (code {b['state']})", False))
    y = pen.block(L, y + 14, buyer, W * 0.6) + 14

    # items table: header band, the line item, then the sums on the right
    if tax:
        cols = [("Description", W * 0.46, False), ("SAC", W * 0.12, False), ("Qty", W * 0.07, True),
                ("Rate", W * 0.15, True), ("Taxable value", W * 0.20, True)]
        cells = [ln["description"], ln["sac"], "1", m(ln["taxable"]), m(ln["taxable"])]
    else:
        cols = [("Description", W * 0.68, False), ("Qty", W * 0.10, True), ("Amount", W * 0.22, True)]
        cells = [ln["description"], "1", m(ln["amount"])]
    page.draw_rect(fitz.Rect(L, y, R, y + 20), color=None, fill=(0.93, 0.93, 0.93))
    x = L
    for name, w, right in cols:
        pen.text(x + 6, y + 13.5, name, 8.5, True, right=(x + w - 6) if right else None)
        x += w
    y += 20
    desc = pen.wrap(cells[0], cols[0][1] - 12)
    x = L
    for i, ((_, w, right), cell) in enumerate(zip(cols, cells)):
        if i == 0:
            for k, t in enumerate(desc):
                pen.text(x + 6, y + 15 + k * 13, t)
        else:
            pen.text(x + 6, y + 15, cell, right=(x + w - 6) if right else None)
        x += w
    y += 10 + 13 * len(desc)
    rule(y)
    sums = ([("Taxable value", m(d["taxable"]), False)] + [(f"{t['name']} @ {_rate(t['rate'])}", m(t["amount"]), False) for t in d["taxes"]]
            if tax else [])
    sums.append(("Total", m(d["total"]), True))
    lab = R - W * 0.45
    for name, val, bold in sums:
        if bold:
            rule(y, lab, R, 1.0)
        y += 18
        pen.text(lab + 6, y - 5.5, name, 10 if bold else 9.5, bold)
        pen.text(lab, y - 5.5, val, 10 if bold else 9.5, bold, right=R - 6)
    rule(y, lab, R, 1.0)
    y += 26
    pen.text(L, y, "AMOUNT IN WORDS", 7.5, True, GREY)
    y = pen.block(L, y + 14, [(d["words"], True)], W)
    if not tax:
        y = pen.block(L, y + 4, [("The supplier is not registered under GST, so no GST is charged.", False)], W, 8.5)
    y += 24
    pen.text(L, y, f"For {s['name']}", 9.5, right=R)
    pen.text(L, y + 30, "Authorised signatory", 9.5, colour=GREY, right=R)
    foot = page.rect.height - 40
    rule(foot - 12)
    pen.text(L, foot, f"Computer-generated document from {s.get('site', '')}. Paid in full; prepaid plan, no automatic renewal.", 7.5, colour=GREY)


def pdf(inv: Invoice) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=595.28, height=841.89)  # A4
    _draw(page, inv, _Pen(page, _font_dir()))
    doc.set_metadata({"title": f"{'Tax invoice' if inv.kind == 'tax_invoice' else 'Receipt'} {inv.number}",
                      "author": inv.data["seller"]["name"], "creator": "KnowledgeCrate", "producer": "KnowledgeCrate"})
    return doc.tobytes(garbage=3, deflate=True)
