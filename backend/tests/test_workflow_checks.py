"""Workflow checks: one check that sends each file down a "yes" or "no" branch, with "email me" notices."""
from __future__ import annotations

import io
import json
import uuid
import zipfile

import fitz
import pytest
from sqlalchemy import select

from app.models import Workflow, WorkflowNotice
from app.services import settings_store, workflow_notices
from app.services import workflows as wf
from tests.helpers import make_pdf, make_png
from tests.test_admin import login, make_user
from tests.test_workflows import NUMBERS, PDF, STAMP, download, finish, go_pro

TEXT = "text/plain"
BIG = {"type": "pages", "pages": 2}


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a, **k: None)


def arm(steps=(), email=False, keep=True):
    return {"steps": list(steps), "email": email, "keep": keep}


def run(client, steps, branch, files, name=""):
    return client.post("/api/v1/workflows/run", files=files,
                       data={"steps": json.dumps(steps), "branch": json.dumps(branch), "name": name})


def pdf(name, pages=2, text="Page"):
    return ("files", (name, make_pdf(pages, text), PDF))


def test_checks_are_validated(client, db):
    lim = {"max_steps": 4, "conditions": True}
    ok = wf.validate_workflow(db, [STAMP], {"check": {"type": "words", "words": " Invoice ,\nOVERDUE  notice,", "match": "all"},
                                           "yes": arm([NUMBERS], email=True), "no": arm(keep=False)}, lim)
    assert ok["branch"]["check"] == {"type": "words", "words": "Invoice, OVERDUE notice", "match": "all"}
    assert [t.slug for t, _ in ok["yes"]] == ["page-numbers-pdf"] and ok["no"] == []
    assert ok["branch"]["no"] == {"steps": [], "email": False, "keep": False}
    assert wf.describe_check(ok["branch"]["check"]) == "contains all of your words"  # never the words themselves
    bad = [
        ({"conditions": False, "max_steps": 9}, [STAMP], {"check": BIG}, "paid plans"),
        (lim, [STAMP], {"check": {"type": "colour"}}, "what the check looks at"),
        (lim, [STAMP], {"check": {"type": "words", "words": " , "}}, "at least one word"),
        (lim, [STAMP], {"check": {"type": "words", "words": ",".join("w" * 3 for _ in range(21))}}, "up to 20"),
        (lim, [STAMP], {"check": {"type": "size", "mb": "lots"}}, "enter a number"),
        (lim, [STAMP], {"check": {"type": "size", "mb": 0}}, "between 0.01 and 1000"),
        (lim, [STAMP], {"check": {"type": "pages", "pages": 0}}, "between 1 and 10000"),
        (lim, [STAMP, NUMBERS], {"check": BIG, "yes": arm([STAMP]), "no": arm([NUMBERS, STAMP])}, "counting both branches"),
        (lim, [{"tool": "pdf-to-text", "options": {}}], {"check": BIG}, "can't look at what step 1"),
        (lim, [STAMP], {"check": BIG, "yes": arm([{"tool": "resize-image", "options": {"width": 100}}])}, r"Step 2 \(Resize image, If yes\)"),
        (lim, [STAMP], {"check": BIG, "no": arm([NUMBERS], keep=False)}, "keeps its results"),
        (lim, [], {"check": BIG}, "Add a step"),
    ]
    for limits, steps, branch, msg in bad:
        with pytest.raises(wf.WorkflowError, match=msg):
            wf.validate_workflow(db, steps, branch, limits)
    # with no step before the check, uploads are what the check and each branch's first step can use
    plan = wf.validate_workflow(db, [], {"check": BIG, "yes": arm([{"tool": "split-pdf", "options": {"mode": "each"}}])}, lim)
    assert wf.first_takes(plan)[0] == [PDF] and wf.plan_units(plan, 3) == 3
    # step numbers (for saved passwords) run on through both branches
    raw = [STAMP]
    branch = {"yes": {"steps": [NUMBERS]}, "no": {"steps": [{"tool": "protect-pdf", "options": {}}]}}
    assert [s["tool"] for s in wf.numbered_steps(raw, branch)] == ["watermark-pdf", "page-numbers-pdf", "protect-pdf"]


def test_free_accounts_can_not_use_checks_unless_turned_on(client, db):
    make_user(db, "free@example.com")
    login(client, "free@example.com")
    r = run(client, [STAMP], {"check": BIG, "yes": arm([NUMBERS])}, [pdf("a.pdf")])
    assert r.status_code == 400 and "paid plans" in r.json()["detail"]
    settings_store.put(db, "workflows", {"free_conditions": True})
    db.commit()
    assert run(client, [STAMP], {"check": BIG, "yes": arm([NUMBERS])}, [pdf("a.pdf")]).status_code == 201


def test_pages_check_sends_each_file_its_own_way_and_emails(client, db):
    go_pro(db, "pro@example.com")
    login(client, "pro@example.com")
    branch = {"check": BIG, "yes": arm([NUMBERS], email=True), "no": arm()}
    j = finish(client, run(client, [STAMP], branch, [pdf("long.pdf", 4), pdf("short.pdf", 1)], name="Sort by length"))
    assert j["state"] == "COMPLETED", j["error"]
    assert "Check (more than 2 pages): 1 of 2 files matched." in j["note"]
    assert j["options"]["branch"]["check"] == "more than 2 pages"
    assert [s["tool_name"] for s in j["options"]["branch"]["yes"]["steps"]] == ["Add page numbers to PDF"]
    with zipfile.ZipFile(io.BytesIO(download(client, j))) as z:
        names = sorted(z.namelist())
        assert names == ["long-watermarked-numbered.pdf", "short-watermarked.pdf"]
        long = fitz.open(stream=z.read("long-watermarked-numbered.pdf"))
        assert "Page 4 of 4" in long[3].get_text() and "DRAFT" in long[0].get_text()
    n = db.execute(select(WorkflowNotice)).scalar_one()
    assert n.payload == {"check": "more than 2 pages", "total": 2, "yes": 1, "no": 1, "branches": ["yes"], "name": "Sort by length"}
    assert "long" not in json.dumps(n.payload) and "short" not in json.dumps(n.payload)


def test_words_check_can_leave_files_out_and_reports_when_nothing_is_left(client, db):
    go_pro(db, "pro@example.com")
    login(client, "pro@example.com")
    files = [pdf("inv.pdf", 2, "Overdue   INVOICE"), pdf("memo.pdf", 2, "Team memo"),
             ("files", ("note.txt", b"please pay this invoice", TEXT))]
    # text files and PDFs are both read; matching ignores case and spacing
    branch = {"check": {"type": "words", "words": "overdue invoice, pay this", "match": "any"}, "yes": arm(keep=False), "no": arm()}
    plan_takes = wf.first_takes(wf.validate_workflow(db, [], {**branch, "no": arm([NUMBERS])}, {"max_steps": 9, "conditions": True}))
    assert plan_takes[0] == [PDF]  # a page-numbers branch can only take PDFs
    j = finish(client, run(client, [], {**branch, "no": arm([NUMBERS])}, files[:2]))
    assert j["state"] == "COMPLETED", j["error"]
    assert [o["name"] for o in j["outputs"]] == ["memo-numbered.pdf"]
    assert db.execute(select(WorkflowNotice)).first() is None  # nobody asked for an email
    # all words required, everything left out: the result is a short report instead of nothing
    branch = {"check": {"type": "words", "words": "invoice, pay", "match": "all"}, "yes": arm(keep=False, email=True), "no": arm(keep=False)}
    j = finish(client, run(client, [], branch, [files[2], ("files", ("other.txt", b"invoice only", TEXT))]))
    assert j["state"] == "COMPLETED", j["error"]
    assert [o["name"] for o in j["outputs"]] == ["check-report.txt"]
    report = download(client, j).decode()
    assert "yes  note.txt" in report and "no   other.txt" in report
    assert db.execute(select(WorkflowNotice)).scalar_one().payload["yes"] == 1


def test_size_check_and_unreadable_files(client, db):
    go_pro(db, "pro@example.com")
    login(client, "pro@example.com")
    big_png = make_png(800, 800, (10, 200, 30))
    branch = {"check": {"type": "size", "mb": round((len(big_png) - 1) / 1024 / 1024, 6) or 0.01},
              "yes": arm([{"tool": "compress-image", "options": {"quality": 40}}]), "no": arm()}
    branch["check"]["mb"] = 0.01  # 10 KB: the big image is over it, the small one isn't
    j = finish(client, run(client, [], branch, [("files", ("big.png", big_png, "image/png")),
                                                ("files", ("small.png", make_png(), "image/png"))]))
    assert j["state"] == "COMPLETED", j["error"]
    with zipfile.ZipFile(io.BytesIO(download(client, j))) as z:
        assert sorted(z.namelist())[1] == "small.png" and sorted(z.namelist())[0].startswith("big")
    # a password-protected PDF can't be read: the run fails with a clear message
    import pikepdf
    buf = io.BytesIO()
    with pikepdf.open(io.BytesIO(make_pdf(1))) as p:
        p.save(buf, encryption=pikepdf.Encryption(owner="o", user="u"))
    j = finish(client, run(client, [], {"check": BIG, "yes": arm([NUMBERS])}, [("files", ("locked.pdf", buf.getvalue(), PDF))]))
    assert j["state"] == "FAILED" and "Unlock PDF" in j["error"]


def test_saved_workflow_with_a_check_and_a_password_in_a_branch(client, db):
    go_pro(db, "pro@example.com")
    login(client, "pro@example.com")
    body = {"name": "Lock long ones", "steps": [STAMP],
            "branch": {"check": BIG, "yes": arm([{"tool": "protect-pdf", "options": {"password": "never-stored"}}]), "no": arm()}}
    r = client.post("/api/v1/me/workflows", json=body)
    assert r.status_code == 201, r.text
    w = db.get(Workflow, uuid.UUID(r.json()["id"]))
    assert "never-stored" not in json.dumps(w.branch) and w.branch["yes"]["steps"] == [{"tool": "protect-pdf", "options": {}}]
    assert client.get("/api/v1/me/workflows").json()["workflows"][0]["branch"]["check"] == BIG
    # step 2 is the first step of "If yes"
    r = client.post(f"/api/v1/workflows/{w.id}/run", data={"passwords": json.dumps({"2": "s3cret-pass"})}, files=[pdf("long.pdf", 3)])
    j = finish(client, r)
    assert j["state"] == "COMPLETED", j["error"]
    import pikepdf
    with pikepdf.open(io.BytesIO(download(client, j)), password="s3cret-pass"):
        pass
    from app.models import Job
    job = db.get(Job, uuid.UUID(j["id"]))
    db.refresh(job)
    assert "s3cret" not in json.dumps(job.options)  # scrubbed from the branch too


def test_notices_are_sent_to_the_account_address_only(client, db, monkeypatch):
    u = go_pro(db, "pro@example.com")
    db.add(WorkflowNotice(user_id=u.id, payload={"check": "more than 2 pages", "total": 3, "yes": 2, "no": 1, "branches": ["yes"], "name": "Sort"}))
    db.commit()
    sent = []
    monkeypatch.setattr("app.services.email.send", lambda to, subject, body: sent.append((to, subject, body)) or True)
    from app.db import get_sessionmaker
    assert workflow_notices.send_due(get_sessionmaker()) == 1
    to, subject, body = sent[0]
    assert to == "pro@example.com" and subject == 'Your workflow "Sort" has finished'
    assert "2 of 3 files matched the check (more than 2 pages) and 1 did not." in body and '"If yes"' in body
    assert "60 minutes" in body
    db.expire_all()
    assert db.execute(select(WorkflowNotice)).scalar_one().status == "sent"
    assert workflow_notices.send_due(get_sessionmaker()) == 0
