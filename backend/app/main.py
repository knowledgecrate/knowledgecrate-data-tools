from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import admin, admin_content, admin_security, admin_system, apikeys, auth, jobs, mail, mfa, plans, public, webhooks, workflows
from app.config import get_settings
from app.db import get_sessionmaker
from app.deps import check_csrf
from app.security import client_ip, ip_hash
from app.services import iprules, logbuffer
from app.services.catalogue import sync_registry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("kc.api")
NOTIFY_EVERY_S = 300


def _periodic_notifications() -> None:
    """Threshold notifications; one API process per interval wins the Redis lock."""
    from app.services import notify, storage
    from app.services.ratelimit import get_redis

    try:
        r = get_redis()
        if not r.set("kc:notify:periodic_lock", "1", nx=True, ex=NOTIFY_EVERY_S - 20):
            return
        from app.worker.dispatch import queue_length

        queue_len = queue_length(r)
    except Exception:  # noqa: BLE001
        return
    with get_sessionmaker()() as db:
        fired = notify.periodic_check(db, queue_len, storage.free_mb())
    if fired:
        log.info("admin notifications sent: %s", ", ".join(fired))
    from app.services import plans as plan_service

    try:
        with get_sessionmaker()() as db:
            mails = plan_service.periodic(db)
        if mails:
            log.info("plan emails sent: %d", len(mails))
    except Exception:  # noqa: BLE001
        log.exception("plan reminders failed")
    from app.services import fx

    try:
        with get_sessionmaker()() as db:
            fx.refresh_if_stale(db)
    except Exception:  # noqa: BLE001
        log.exception("currency rate refresh failed")


async def _notifier_loop() -> None:
    while True:
        await asyncio.sleep(NOTIFY_EVERY_S)
        try:
            await run_in_threadpool(_periodic_notifications)
        except Exception:  # noqa: BLE001
            log.exception("periodic notification check failed")


WEBHOOK_EVERY_S = 5


async def _webhook_loop() -> None:
    """Send due webhook deliveries (services/webhooks.py) and workflow "email me" notes
    (services/workflow_notices.py). Each API process runs one; rows are locked."""
    from app.services import webhooks as wh
    from app.services import workflow_notices

    while True:
        await asyncio.sleep(WEBHOOK_EVERY_S)
        try:
            await run_in_threadpool(wh.deliver_due, get_sessionmaker())
            await run_in_threadpool(workflow_notices.send_due, get_sessionmaker())
        except Exception:  # noqa: BLE001
            log.exception("webhook delivery loop failed")


MAIL_EVERY_S = 30


async def _mail_loop() -> None:
    """Email automation (services/mail_automation.py): read due mailboxes and send result emails.
    A Redis lock lets one API process at a time do it."""
    from app.services import mail_automation

    while True:
        await asyncio.sleep(MAIL_EVERY_S)
        try:
            await run_in_threadpool(mail_automation.tick, get_sessionmaker())
        except Exception:  # noqa: BLE001
            log.exception("mail automation loop failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with get_sessionmaker()() as db:
        sync_registry(db)
    tasks = [asyncio.create_task(_notifier_loop()), asyncio.create_task(_webhook_loop()), asyncio.create_task(_mail_loop())]
    yield
    for t in tasks:
        t.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    docs = s.env == "development"
    app = FastAPI(title="KnowledgeCrate API", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs" if docs else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if docs else None)
    csrf = [Depends(check_csrf)]
    for r in (public.router, jobs.router, auth.router, mfa.router, admin.router, admin_security.router,
              admin_system.router, admin_content.router, plans.router, plans.admin_router, apikeys.router, workflows.router,
              webhooks.router, mail.router):
        app.include_router(r, dependencies=csrf)
    logbuffer.install("api")
    # uvicorn's access log would otherwise record ?t=<retrieval token> from download URLs
    logging.getLogger("uvicorn.access").addFilter(logbuffer.RedactQueryFilter())

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # do not echo submitted values (could contain passwords)
        msgs = [f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
        return JSONResponse({"detail": "; ".join(msgs)[:500]}, status_code=422)

    @app.middleware("http")
    async def _ip_rules(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/v1/health"):
            ip = client_ip(request)
            if await run_in_threadpool(iprules.decide_request, ip, ip_hash(ip)) == "block":
                return JSONResponse({"detail": "Access from your network has been blocked. If you think this is a mistake, "
                                               "contact the site's grievance email shown in the Privacy Policy."}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("Cache-Control", "no-store")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    return app


app = create_app()
