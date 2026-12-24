"""Invoices for paid passes: GST tax invoices and receipts, numbering, billing details, PDF, access."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import fitz
from sqlalchemy import select

from app.models import Invoice, User
from app.services import invoices, settings_store
from tests.test_admin import admin_login, login, make_user
from tests.test_plans import pricing_on

IST = ZoneInfo("Asia/Kolkata")
SELLER = {"legal_name": "Asha Traders", "postal_address": "12 MG Road\nBengaluru 560001"}
GST_ON = {"gst_registered": True, "gstin": "29ABCDE1234F1ZW", "state_code": "29", "sac_code": "998314"}


def setup_seller(db, registered=True):
    settings_store.put(db, "privacy", SELLER)
    if registered:
        settings_store.put(db, "tax", GST_ON)
    db.commit()


def test_words_years_and_money():
    assert invoices.words(117882) == "One Lakh Seventeen Thousand Eight Hundred Eighty Two"
    assert invoices.words(12_34_56_789) == "Twelve Crore Thirty Four Lakh Fifty Six Thousand Seven Hundred Eighty Nine"
    assert invoices.amount_in_words(11682) == "Rupees One Hundred Sixteen and Eighty Two Paise Only"
    assert invoices.amount_in_words(99900) == "Rupees Nine Hundred Ninety Nine Only"
    assert invoices.financial_year(datetime(2027, 3, 31, 23, 0, tzinfo=IST)) == "26-27"
    assert invoices.financial_year(datetime(2027, 4, 1, 0, 30, tzinfo=IST)) == "27-28"
    assert invoices._money(117882, "₹") == "₹1,178.82" and invoices._money(1234567800, "₹") == "₹1,23,45,678.00"


def test_billing_details_checked():
    assert invoices.clean_buyer({"gstin": "27abcde1234f1z0", "name": "B Ltd"}, True)["state"] == "27"
    for bad, msg in (({}, "place of supply"), ({"state": "XX"}, "state"), ({"gstin": "29ABCDE1234F1ZX", "name": "x"}, "GSTIN"),
                     ({"gstin": "27ABCDE1234F1Z0", "state": "29", "name": "x"}, "Maharashtra"), ({"gstin": "27ABCDE1234F1Z0"}, "business name")):
        try:
            invoices.clean_buyer(bad, True)
        except invoices.InvoiceError as e:
            assert msg in str(e), (bad, e)
        else:
            raise AssertionError(bad)
    assert invoices.clean_buyer({}, False)["state"] == ""  # receipts don't need a state


def _request_and_grant(client, db, bill, period="year", amount=117882, outbox=None):
    make_user(db, "root@example.com", super_admin=True)
    make_user(db, "buyer@example.com")
    pricing_on(db)
    login(client, "buyer@example.com")
    r = client.post("/api/v1/plans/requests", json={"plan": "pro", "period": period, "bill": bill})
    assert r.status_code == 201, r.text
    client.cookies.clear()
    admin_login(client, "root@example.com")
    req = client.get("/api/v1/admin/plans/requests").json()[0]
    g = client.post("/api/v1/admin/plans/grants", json={"email": "buyer@example.com", "plan": "pro", "period": period,
                                                         "amount_paise": amount, "reference": "UPI 42", "invoice": True, "bill": req["bill"]})
    return req, g


def test_same_state_gst_invoice_end_to_end(client, db, outbox):
    setup_seller(db)
    req, g = _request_and_grant(client, db, {"name": "Ravi Kumar", "state": "29", "address": "4 Park St"})
    assert req["bill"]["state"] == "29" and req["bill"]["name"] == "Ravi Kumar"
    assert g.status_code == 201, g.text
    inv = g.json()["invoice"]
    assert inv["number"].startswith("KC/") and inv["number"].endswith("/0001") and len(inv["number"]) <= 16
    row = db.get(Invoice, inv["id"])
    d = row.data
    assert row.kind == "tax_invoice" and d["taxable"] == 99900 and d["gst"] == 17982 and row.total_paise == 117882
    assert [(t["name"], t["rate"], t["amount"]) for t in d["taxes"]] == [("CGST", 9, 8991), ("SGST", 9, 8991)]
    assert d["place_of_supply"] == "29 - Karnataka" and d["line"]["sac"] == "998314"
    # the confirmation email carries the PDF
    mail = [m for m in outbox if m[0] == "buyer@example.com" and "is confirmed" in m[1]][-1]
    assert inv["number"] in mail[2] and mail[3][0][0] == invoices.file_name(row) and mail[3][0][1][:4] == b"%PDF"
    text = " ".join(fitz.open("pdf", mail[3][0][1])[0].get_text().split())
    for want in ("TAX INVOICE", "29ABCDE1234F1ZW", "998314", "Ravi Kumar", "CGST @ 9%", "₹1,178.82", "Karnataka",
                 "One Thousand One Hundred Seventy Eight and Eighty Two Paise", "Asha Traders", "UPI 42"):
        assert want in text, want
    # admin list and PDF; passes table links the invoice
    assert client.get("/api/v1/admin/plans/invoices?q=buyer@").json()[0]["number"] == inv["number"]
    assert client.get("/api/v1/admin/plans/grants").json()[0]["invoice"]["number"] == inv["number"]
    pdf = client.get(f"/api/v1/admin/plans/invoices/{inv['id']}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    # the buyer sees and downloads it; nobody else can
    client.cookies.clear()
    login(client, "buyer@example.com")
    assert client.get("/api/v1/me/plan").json()["invoices"][0]["number"] == inv["number"]
    assert client.get(f"/api/v1/me/invoices/{inv['id']}/pdf").status_code == 200
    assert client.get("/api/v1/auth/export").json()["invoices"][0]["details"]["buyer"]["name"] == "Ravi Kumar"
    client.cookies.clear()
    make_user(db, "other@example.com")
    login(client, "other@example.com")
    assert client.get(f"/api/v1/me/invoices/{inv['id']}/pdf").status_code == 404


def test_other_state_igst_cancel_and_numbering(client, db):
    setup_seller(db)
    _, g = _request_and_grant(client, db, {"name": "B Ltd", "gstin": "27ABCDE1234F1Z0"}, period="month", amount=11682)
    assert g.status_code == 201, g.text
    row = db.get(Invoice, g.json()["invoice"]["id"])
    assert [(t["name"], t["amount"]) for t in row.data["taxes"]] == [("IGST", 1782)] and row.data["taxable"] == 9900
    assert row.data["buyer"]["gstin"] == "27ABCDE1234F1Z0"
    # a second pass gets the next number; a failed one uses none
    bad = client.post("/api/v1/admin/plans/grants", json={"email": "buyer@example.com", "plan": "pro", "period": "month",
                                                           "amount_paise": 11682, "invoice": True, "bill": {}})
    assert bad.status_code == 400 and "place of supply" in bad.json()["detail"]
    nxt = client.post("/api/v1/admin/plans/grants", json={"email": "buyer@example.com", "plan": "pro", "period": "month",
                                                           "amount_paise": 11682, "invoice": True, "bill": {"state": "07"}})
    assert nxt.json()["invoice"]["number"].endswith("/0002")
    assert len(client.get("/api/v1/admin/plans/grants").json()) == 2  # the refused grant was not kept
    c = client.post(f"/api/v1/admin/plans/invoices/{row.id}/cancel", json={"reason": "refunded"})
    assert c.json()["cancelled"] is True
    assert client.post(f"/api/v1/admin/plans/invoices/{row.id}/cancel", json={"reason": "again"}).status_code == 409
    text = fitz.open("pdf", client.get(f"/api/v1/admin/plans/invoices/{row.id}/pdf").content)[0].get_text()
    assert "CANCELLED" in text and "refunded" in text and "IGST @ 18%" in text


def test_receipt_when_not_registered_and_missing_details(client, db):
    make_user(db, "root@example.com", super_admin=True)
    make_user(db, "buyer@example.com")
    admin_login(client, "root@example.com")
    grant = lambda **kw: client.post("/api/v1/admin/plans/grants", json={"email": "buyer@example.com", "plan": "pro", "period": "year", **kw})  # noqa: E731
    r = grant(amount_paise=99900, invoice=True)
    assert r.status_code == 400 and "legal name" in r.json()["detail"]
    settings_store.put(db, "privacy", SELLER)
    db.commit()
    assert grant(invoice=True).status_code == 400  # no amount
    r = grant(amount_paise=99900, invoice=True)
    assert r.status_code == 201, r.text
    row = db.get(Invoice, r.json()["invoice"]["id"])
    assert row.kind == "receipt" and "taxes" not in row.data
    text = fitz.open("pdf", invoices.pdf(row))[0].get_text()
    assert "RECEIPT" in text and "not registered under GST" in text and "GSTIN" not in text
    # GST on but no SAC yet: refused with a clear message
    settings_store.put(db, "tax", {**GST_ON, "sac_code": ""})
    db.commit()
    assert "SAC" in grant(amount_paise=117882, invoice=True, bill={"state": "29"}).json()["detail"]
    # an invoice for a pass granted without one
    settings_store.put(db, "tax", GST_ON)
    db.commit()
    plain = grant(amount_paise=117882)
    assert plain.json()["invoice"] is None
    late = client.post(f"/api/v1/admin/plans/grants/{plain.json()['id']}/invoice", json={"bill": {"state": "29"}})
    assert late.status_code == 201 and late.json()["total_paise"] == 117882
    assert client.post(f"/api/v1/admin/plans/grants/{plain.json()['id']}/invoice", json={"bill": {"state": "29"}}).status_code == 409
    # invoices survive account deletion, without the link to the account
    buyer = db.execute(select(User).where(User.email == "buyer@example.com")).scalar_one()
    db.delete(buyer)
    db.commit()
    db.expire_all()
    assert db.get(Invoice, row.id).user_id is None


def test_editor_cannot_see_invoices(client, db):
    make_user(db, "ed@example.com", role="editor")
    admin_login(client, "ed@example.com")
    assert client.get("/api/v1/admin/plans/invoices").status_code == 403


def test_invoice_prefix_setting(client, db):
    make_user(db, "boss@example.com", role="admin")
    admin_login(client, "boss@example.com")
    assert client.put("/api/v1/admin/settings/tax", json={"invoice_prefix": "TOOLONG"}).status_code == 400
    assert client.put("/api/v1/admin/settings/tax", json={"invoice_prefix": "kcx"}).json()["invoice_prefix"] == "KCX"
