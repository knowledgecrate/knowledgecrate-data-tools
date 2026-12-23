"""Workflows: step checks, chained runs in the worker, quota per file, plan limits, saved workflows."""
from __future__ import annotations

import io
import json
import uuid
import zipfile

import fitz
import pikepdf
import pytest
from sqlalchemy import select

from app.models import Job, QuotaUsage, Workflow
from app.services import plans, settings_store
from app.services import workflows as wf
from app.tools.registry import TOOLS, WORKFLOW_EXCLUDED, WORKFLOW_IO
from tests.helpers import make_pdf, make_png, make_zip, run_job_inline
from tests.test_admin import login, make_user
from tests.test_plans import pro

PDF = "application/pdf"
STAMP = {"tool": "watermark-pdf", "options": {"text": "DRAFT"}}
NUMBERS = {"tool": "page-numbers-pdf", "options": {"format": "page_n_of"}}


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a, **k: None)


def run(client, steps, files, name="", **extra):
    return client.post("/api/v1/workflows/run", data={"steps": json.dumps(steps), "name": name, **extra}, files=files)


def member(client, db, email="member@example.com"):
    """Workflows need a signed-in account with a verified email."""
    make_user(db, email)
    login(client, email)


def pdfs(n, pages=2):
    return [("files", (f"doc{i}.pdf", make_pdf(pages), PDF)) for i in range(n)]


def finish(client, r):
    assert r.status_code == 201, r.text
    jid = r.json()["job"]["id"]
    run_job_inline(jid)
    return client.get(f"/api/v1/jobs/{jid}").json()


def download(client, j, k=0):
    return client.get(f"/api/v1/jobs/{j['id']}/files/{j['outputs'][k]['id']}").content


def go_pro(db, email):
    u = make_user(db, email)
    plans.grant(db, u, pro(db), "month")
    db.commit()
    return u


def test_every_job_tool_declares_how_it_works_in_a_workflow():
    for t in TOOLS:
        if t.mode == "job":
            assert t.processor in WORKFLOW_IO or t.processor in WORKFLOW_EXCLUDED, t.slug
    assert {"insert-pages", "weblink-to-pdf"}.isdisjoint({t.slug for t in TOOLS if "workflow" in t.public()})


def test_step_checks(client, db):  # client: starts the app, which syncs the tools table
    ent = plans.entitlements(db, None)
    lim = wf.limits(db, ent)
    assert lim == {"enabled": True, "max_steps": 3, "batch_files": 1, "saved": 0, "conditions": False}
    ok = wf.validate_steps(db, [{"tool": "compress-pdf", "options": {}}, STAMP, NUMBERS], 3)
    assert [t.slug for t, _ in ok] == ["compress-pdf", "watermark-pdf", "page-numbers-pdf"]
    bad = [
        ([], "at least one step"),
        ([STAMP] * 4, "up to 3 steps"),
        ([{"tool": "insert-pages", "options": {}}], "can't be used in a workflow"),
        ([{"tool": "qr-code-generator", "options": {}}], "can't be used in a workflow"),
        ([{"tool": "nope", "options": {}}], "can't be used in a workflow"),
        ([{"tool": "pdf-to-text", "options": {}}, STAMP], "can't use what step 1"),
        ([{"tool": "resize-image", "options": {"width": 100}}, STAMP], "can't use what step 1"),
        ([{"tool": "watermark-pdf", "options": {"kind": "image"}}], "must be text"),
        ([{"tool": "compress-pdf", "options": {"level": "huge"}}], r"Step 1 \(Compress PDF\)"),
        ([{"tool": "protect-pdf", "options": {}}], "required"),
        ("x", "at least one step"),
    ]
    for steps, msg in bad:
        with pytest.raises(wf.WorkflowError, match=msg):
            wf.validate_steps(db, steps, 3)
    # a hidden tool is refused like an unknown one
    from app.models import Tool
    db.execute(select(Tool).where(Tool.slug == "compress-pdf")).scalar_one().visible = False
    db.commit()
    with pytest.raises(wf.WorkflowError, match="can't be used"):
        wf.validate_steps(db, [{"tool": "compress-pdf", "options": {}}], 3)


def test_workflows_need_a_verified_account(client, db):
    from app.models import User, UserStatus
    steps = [{"tool": "compress-pdf", "options": {}}]
    r = run(client, steps, pdfs(1))
    assert r.status_code == 401 and "free account" in r.json()["detail"]
    make_user(db, "new@example.com")
    login(client, "new@example.com")
    u = db.execute(select(User).where(User.email == "new@example.com")).scalar_one()
    u.status = UserStatus.PENDING
    db.commit()
    assert run(client, steps, pdfs(1)).status_code in (401, 403)
    u.status = UserStatus.ACTIVE
    db.commit()
    assert run(client, steps, pdfs(1)).status_code == 201


def test_pdf_chain_with_password_and_progress(client, db):
    member(client, db)
    steps = [STAMP, NUMBERS, {"tool": "protect-pdf", "options": {"password": "s3cret-pass"}}]
    r = run(client, steps, pdfs(1, 3), name="  Send to  client ")
    j0 = r.json()["job"]
    assert j0["tool"] == "workflow" and j0["tool_name"] == "Send to client"
    assert [s["tool_name"] for s in j0["options"]["steps"]] == ["Add watermark to PDF", "Add page numbers to PDF", "Protect PDF"]
    assert "s3cret" not in json.dumps(j0)
    j = finish(client, r)
    assert j["state"] == "COMPLETED", j["error"]
    assert j["outputs"][0]["name"] == "doc0-watermarked-numbered-protected.pdf"
    with pikepdf.open(io.BytesIO(download(client, j)), password="s3cret-pass") as p:
        buf = io.BytesIO(); p.save(buf)
    doc = fitz.open(stream=buf.getvalue())
    assert "DRAFT" in doc[0].get_text() and "Page 3 of 3" in doc[2].get_text()
    job = db.get(Job, uuid.UUID(j["id"]))
    db.refresh(job)
    assert "password" not in job.options["steps"][2]["options"]  # scrubbed once processed
    assert job.progress == "Step 3 of 3: Protect PDF"


def test_split_is_unpacked_for_the_next_step_and_failures_name_the_step(client, db):
    member(client, db)
    j = finish(client, run(client, [{"tool": "split-pdf", "options": {"mode": "each"}}, NUMBERS], pdfs(1, 3)))
    assert j["state"] == "COMPLETED", j["error"]
    assert j["outputs"][0]["name"] == "workflow-results.zip" and "3 files" in j["note"]
    with zipfile.ZipFile(io.BytesIO(download(client, j))) as z:
        names = sorted(z.namelist())
        assert len(names) == 3 and all(n.endswith("-numbered.pdf") for n in names)
        assert "Page 1 of 1" in fitz.open(stream=z.read(names[0]))[0].get_text()
    # a step that fails tells which step
    j = finish(client, run(client, [{"tool": "extract-pages", "options": {"pages": "9"}}], pdfs(1, 2)))
    assert j["state"] == "FAILED" and j["error"].startswith("Step 1 (Extract pages)")


def test_combine_steps_count_once_each_steps_once_per_file(client, db):
    member(client, db)
    # images → one PDF → numbers: first step combines, so 3 images count as 1 job
    imgs = [("files", (f"i{k}.png", make_png(), "image/png")) for k in range(3)]
    j = finish(client, run(client, [{"tool": "images-to-pdf", "options": {"page_size": "a4"}}, NUMBERS], imgs))
    assert j["state"] == "COMPLETED", j["error"]
    assert len(fitz.open(stream=download(client, j))) == 3
    used = db.execute(select(QuotaUsage.accepted_jobs).where(QuotaUsage.subject_type == "user")).scalar_one()
    assert used == 1
    # free: a one-file-at-a-time chain takes one file per run
    r = run(client, [STAMP], pdfs(2))
    assert r.status_code == 400 and "one file at a time" in r.json()["detail"]


def test_pro_batch_counts_per_file_and_respects_quota(client, db):
    u = go_pro(db, "pro@example.com")
    login(client, "pro@example.com")
    lim = client.get("/api/v1/quota").json()["workflows"]
    assert lim["max_steps"] == 10 and lim["batch_files"] == 20 and lim["saved"] == 50
    j = finish(client, run(client, [{"tool": "compress-pdf", "options": {}}, STAMP], pdfs(3)))
    assert j["state"] == "COMPLETED", j["error"]
    with zipfile.ZipFile(io.BytesIO(download(client, j))) as z:
        assert sorted(z.namelist()) == [f"doc{i}-compressed-watermarked.pdf" for i in range(3)]
    used = db.execute(select(QuotaUsage.accepted_jobs).where(QuotaUsage.subject_type == "user")).scalar_one()
    assert used == 3
    # not enough jobs left today for one per file: refused before anything is stored
    ent = plans.entitlements(db, u)
    row = db.execute(select(QuotaUsage).where(QuotaUsage.subject_type == "user")).scalar_one()
    row.accepted_jobs = ent["daily_jobs"] - 2
    db.commit()
    r = run(client, [STAMP], pdfs(3))
    assert r.status_code == 429 and "counts as 3 jobs" in r.json()["detail"]
    # a failed run because of our error gives all its jobs back
    r = run(client, [STAMP], pdfs(2))
    assert r.status_code == 201
    from app.services import quota
    db.expire_all()  # the API changed the row in its own session
    job = db.get(Job, uuid.UUID(r.json()["job"]["id"]))
    quota.release(db, job.id, job.user_id, None, None)
    db.commit()
    db.refresh(row)
    assert row.accepted_jobs == ent["daily_jobs"] - 2


def test_archive_files_are_checked_and_unusable_ones_skipped(client, db):
    go_pro(db, "zip@example.com")
    login(client, "zip@example.com")
    z = make_zip({"a.pdf": make_pdf(1), "b.pdf": make_pdf(2), "notes.txt": b"hello", "fake.pdf": b"not a pdf"})
    j = finish(client, run(client, [{"tool": "extract-zip", "options": {}}, NUMBERS],
                           [("files", ("in.zip", z, "application/zip"))]))
    assert j["state"] == "COMPLETED", j["error"]
    assert "2 files from the archive were skipped" in j["note"]
    with zipfile.ZipFile(io.BytesIO(download(client, j))) as out:
        assert sorted(out.namelist()) == ["a-numbered.pdf", "b-numbered.pdf"]


def test_saved_workflows(client, db):
    make_user(db, "free@example.com")
    login(client, "free@example.com")
    body = {"name": "Client pack", "steps": [STAMP, {"tool": "protect-pdf", "options": {"password": "never-stored"}}]}
    r = client.post("/api/v1/me/workflows", json=body)
    assert r.status_code == 403 and "paid plans" in r.json()["detail"]
    settings_store.put(db, "workflows", {"free_saved": 1})
    db.commit()
    r = client.post("/api/v1/me/workflows", json=body)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    stored = db.get(Workflow, uuid.UUID(wid))
    assert "never-stored" not in json.dumps(stored.steps) and stored.steps[1] == {"tool": "protect-pdf", "options": {}}
    assert client.post("/api/v1/me/workflows", json=body).status_code == 403  # limit of 1
    # a saved preset tool round-trips (its fixed options are not stored)
    r = client.put(f"/api/v1/me/workflows/{wid}", json={"name": "Pages", "steps": [{"tool": "extract-pages", "options": {"pages": "1"}}]})
    assert r.status_code == 200 and r.json()["steps"] == [{"tool": "extract-pages", "options": {"pages": "1"}}]
    assert client.put(f"/api/v1/me/workflows/{wid}", json=r.json()).status_code == 200
    # running it records the last run
    j = finish(client, run(client, r.json()["steps"], pdfs(1), workflow_id=wid))
    assert j["state"] == "COMPLETED", j["error"]
    db.refresh(stored)
    assert stored.last_run_at is not None
    assert client.get("/api/v1/auth/export").json()["workflows"][0]["name"] == "Pages"
    # someone else can't see, change or delete it
    from app.main import app
    from tests.conftest import Client
    make_user(db, "other@example.com")
    with Client(app) as other:
        login(other, "other@example.com")
        assert other.get("/api/v1/me/workflows").json()["workflows"] == []
        assert other.put(f"/api/v1/me/workflows/{wid}", json=body).status_code == 404
        assert other.delete(f"/api/v1/me/workflows/{wid}").status_code == 404
    assert client.delete(f"/api/v1/me/workflows/{wid}").status_code == 204
    assert client.get("/api/v1/me/workflows").json()["workflows"] == []
    # signed out, there is nothing to list
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/me/workflows").status_code == 401


def test_workflows_can_be_switched_off(client, db):
    member(client, db)
    settings_store.put(db, "workflows", {"enabled": False})
    db.commit()
    r = run(client, [STAMP], pdfs(1))
    assert r.status_code == 404 and "turned off" in r.json()["detail"]
