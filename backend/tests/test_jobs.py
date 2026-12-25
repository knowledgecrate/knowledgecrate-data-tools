"""Upload → validate → queue → process → download, with ownership, quotas, cleanup."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.models import FileRole, Job, JobFile, JobState
from app.services import storage
from tests.conftest import Client
from tests.helpers import make_pdf, make_png, run_job_inline


def upload(client, tool="merge-pdf", files=None, options=None):
    files = files or [("files", ("a.pdf", make_pdf(1), "application/pdf")), ("files", ("b.pdf", make_pdf(2), "application/pdf"))]
    return client.post("/api/v1/jobs", data={"tool": tool, "options": json.dumps(options or {})}, files=files)


def test_full_lifecycle_and_secure_download(client, db, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client)
    assert r.status_code == 201, r.text
    job_id, token = r.json()["job"]["id"], r.json()["retrieval_token"]
    assert r.json()["job"]["state"] == "QUEUED"
    run_job_inline(job_id)
    j = client.get(f"/api/v1/jobs/{job_id}").json()  # same browser (anon cookie) can read
    assert j["state"] == "COMPLETED" and j["outputs"][0]["name"] == "merged.pdf"
    out = j["outputs"][0]["id"]
    d = client.get(f"/api/v1/jobs/{job_id}/files/{out}")
    assert d.status_code == 200 and d.content.startswith(b"%PDF")
    assert "attachment" in d.headers["content-disposition"]
    # inputs deleted after processing
    assert not (storage.root() / "uploads" / job_id).exists()

    from app.main import app
    with Client(app) as stranger:
        # job id alone is not enough
        assert stranger.get(f"/api/v1/jobs/{job_id}").status_code == 404
        assert stranger.get(f"/api/v1/jobs/{job_id}/files/{out}").status_code == 404
        assert stranger.get(f"/api/v1/jobs/{job_id}/files/{out}?t=wrong").status_code == 404
        # high-entropy retrieval token works
        assert stranger.get(f"/api/v1/jobs/{job_id}/files/{out}?t={token}").status_code == 200
        assert stranger.get(f"/api/v1/jobs/{job_id}", headers={"X-Retrieval-Token": token}).status_code == 200
        # result previews fetch with the token in a header, never in the URL
        assert stranger.get(f"/api/v1/jobs/{job_id}/files/{out}", headers={"X-Retrieval-Token": token}).status_code == 200


def test_validation_rejects_spoofed_type(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, files=[("files", ("a.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")), ("files", ("b.pdf", make_pdf(1), "application/pdf"))])
    assert r.status_code == 400
    r = upload(client, tool="compress-pdf", files=[("files", ("x.pdf", make_png(), "application/pdf"))])
    assert r.status_code == 400 and "does not accept" in r.json()["detail"]
    r = upload(client, tool="compress-pdf", files=[("files", ("x.exe", make_pdf(1), "application/pdf"))])
    assert r.status_code == 400


def test_validation_failure_does_not_consume_quota(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    for _ in range(3):
        upload(client, tool="compress-pdf", files=[("files", ("x.pdf", b"garbage", "application/pdf"))])
    assert client.get("/api/v1/quota").json()["remaining"] == 2


def test_anonymous_quota_and_ip_binding(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    assert upload(client).status_code == 201
    assert upload(client).status_code == 201
    r = upload(client)
    assert r.status_code == 429
    # clearing cookies does not reset the quota (same IP)
    client.cookies.clear()
    assert upload(client).status_code == 429


def test_options_validated_server_side(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    one = [("files", ("a.pdf", make_pdf(2), "application/pdf"))]
    assert upload(client, "compress-pdf", one, {"level": "../../etc"}).status_code == 400
    assert upload(client, "compress-pdf", one, {"evil": 1}).status_code == 400
    assert upload(client, "extract-pages", one, {}).status_code == 400  # required


def test_password_scrubbed_after_processing(client, db, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, "protect-pdf", [("files", ("a.pdf", make_pdf(1), "application/pdf"))], {"password": "topsecret1"})
    assert r.status_code == 201 and r.json()["job"]["options"]["password"] == "***"
    run_job_inline(r.json()["job"]["id"])
    job = db.get(Job, __import__("uuid").UUID(r.json()["job"]["id"]))
    db.refresh(job)
    assert "password" not in job.options and job.state == JobState.COMPLETED


def test_user_error_fails_job_with_message(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, "extract-pages", [("files", ("a.pdf", make_pdf(2), "application/pdf"))], {"pages": "9"})
    jid = r.json()["job"]["id"]
    run_job_inline(jid)
    j = client.get(f"/api/v1/jobs/{jid}").json()
    assert j["state"] == "FAILED" and "does not exist" in j["error"]


def test_restart_redelivery_and_cancel(client, db, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, "rotate-pdf", [("files", ("a.pdf", make_pdf(1), "application/pdf"))], {"angle": "90"})
    jid = r.json()["job"]["id"]
    # simulate a worker crash mid-processing: state stuck in PROCESSING, task redelivered
    db.execute(update(Job).where(Job.id == __import__("uuid").UUID(jid)).values(state=JobState.PROCESSING, attempts=1))
    db.commit()
    run_job_inline(jid)
    assert client.get(f"/api/v1/jobs/{jid}").json()["state"] == "COMPLETED"
    # cancel: a queued job is never processed
    r = upload(client, "rotate-pdf", [("files", ("a.pdf", make_pdf(1), "application/pdf"))], {"angle": "90"})
    jid2 = r.json()["job"]["id"]
    assert client.post(f"/api/v1/jobs/{jid2}/cancel").json()["state"] == "CANCELLED"
    run_job_inline(jid2)
    assert client.get(f"/api/v1/jobs/{jid2}").json()["state"] == "CANCELLED"


def test_cleanup_respects_leases_and_expiry(client, db, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    from app.worker.tasks import cleanup
    import uuid as _u

    r = upload(client, "rotate-pdf", [("files", ("a.pdf", make_pdf(1), "application/pdf"))], {"angle": "90"})
    jid = _u.UUID(r.json()["job"]["id"])
    run_job_inline(str(jid))
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.execute(update(Job).where(Job.id == jid).values(expires_at=past))
    db.execute(update(JobFile).where(JobFile.job_id == jid, JobFile.role == FileRole.OUTPUT)
               .values(lease_until=datetime.now(timezone.utc) + timedelta(minutes=5)))
    db.commit()
    cleanup.run()
    db.expire_all()
    assert db.get(Job, jid).state == JobState.COMPLETED  # leased: kept
    assert (storage.root() / "outputs" / str(jid)).exists()
    db.execute(update(JobFile).where(JobFile.job_id == jid).values(lease_until=None))
    db.commit()
    cleanup.run()
    db.expire_all()
    assert db.get(Job, jid).state == JobState.EXPIRED
    assert not (storage.root() / "outputs" / str(jid)).exists()
    assert client.get(f"/api/v1/jobs/{jid}").json()["outputs"] == []


def test_active_jobs_never_cleaned(client, db, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    from app.worker.tasks import cleanup
    r = upload(client, "rotate-pdf", [("files", ("a.pdf", make_pdf(1), "application/pdf"))], {"angle": "90"})
    jid = r.json()["job"]["id"]
    db.execute(update(Job).where(Job.id == __import__("uuid").UUID(jid)).values(expires_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    db.commit()
    cleanup.run()
    assert client.get(f"/api/v1/jobs/{jid}").json()["state"] == "QUEUED"
    assert (storage.root() / "uploads" / jid).exists()


def test_user_delete_now(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, "rotate-pdf", [("files", ("a.pdf", make_pdf(1), "application/pdf"))], {"angle": "90"})
    jid = r.json()["job"]["id"]
    run_job_inline(jid)
    assert client.delete(f"/api/v1/jobs/{jid}").status_code == 204
    assert not (storage.root() / "outputs" / jid).exists()


def test_image_job(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, "png-to-jpg", [("files", ("p.png", make_png(), "image/png"))])
    jid = r.json()["job"]["id"]
    run_job_inline(jid)
    j = client.get(f"/api/v1/jobs/{jid}").json()
    assert j["state"] == "COMPLETED" and j["outputs"][0]["name"] == "p.jpg"


def test_compress_to_target_reports_note_and_sizes(client, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    src = make_pdf(2)
    r = upload(client, "compress-pdf", [("files", ("a.pdf", src, "application/pdf"))], {"level": "target", "target_kb": 300})
    assert r.status_code == 201, r.text
    job_id = r.json()["job"]["id"]
    assert r.json()["job"]["note"] is None and r.json()["job"]["input_bytes"] == len(src)
    run_job_inline(job_id)
    j = client.get(f"/api/v1/jobs/{job_id}").json()
    assert j["state"] == "COMPLETED" and j["options"] == {"level": "target", "target_kb": 300}
    assert j["note"].startswith("Your PDF was already under 300 KB") and j["input_bytes"] == len(src)


def test_extract_rar_end_to_end(client, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    data = (Path(__file__).parent / "fixtures" / "archives" / "rar5_multiple_files.rar").read_bytes()
    assert upload(client, "extract-zip", [("files", ("x.rar", data, "application/zip"))]).status_code == 400  # wrong tool
    r = upload(client, "extract-rar", [("files", ("x.rar", data, "application/octet-stream"))])
    assert r.status_code == 201, r.text
    job_id = r.json()["job"]["id"]
    run_job_inline(job_id)
    j = client.get(f"/api/v1/jobs/{job_id}").json()
    assert j["state"] == "COMPLETED" and sorted(o["name"] for o in j["outputs"]) == [f"test{i}.bin" for i in range(1, 5)]


def _nothing_personal_left(db, jid):
    from app.models import JobEvent

    db.expire_all()
    job = db.get(Job, jid)
    assert job.state == JobState.EXPIRED
    names = {f.original_name for f in job.files}
    assert names <= {"file.pdf"}, names
    assert all(f.sha256 is None for f in job.files)
    assert job.options == {} and job.error_message is None and job.result_note is None
    events = db.execute(select(JobEvent).where(JobEvent.job_id == jid)).scalars().all()
    assert all(e.message in (None, "retention", "deleted by user") for e in events)


def test_file_names_and_options_erased_with_the_files(client, db, monkeypatch):
    """The homepage promises deletion after 60 minutes: the record kept for history must not keep the names."""
    import uuid as _u

    from app.worker.tasks import cleanup

    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    files = [("files", ("Ravi Kumar salary slip.pdf", make_pdf(1), "application/pdf"))]
    # deleted by the person
    r = upload(client, "redact-pdf", files, {"words": "Ravi Kumar, 98765 43210"})
    jid = _u.UUID(r.json()["job"]["id"])
    run_job_inline(str(jid))
    assert client.delete(f"/api/v1/jobs/{jid}").status_code == 204
    _nothing_personal_left(db, jid)
    # expired after the retention time
    r = upload(client, "redact-pdf", files, {"words": "Ravi Kumar"})
    jid = _u.UUID(r.json()["job"]["id"])
    run_job_inline(str(jid))
    db.execute(update(Job).where(Job.id == jid).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    db.commit()
    cleanup.run()
    _nothing_personal_left(db, jid)
    assert client.get(f"/api/v1/jobs/{jid}").json()["state"] == "EXPIRED"  # the record itself still works
