"""FastAPI app entry point.

Lifespan responsibilities (per aro_pipeline.md + agent_prompts.md §6):
  1. Build + start the APScheduler with persistence callbacks wired in
     (Mode B / Mode C nightly + nightly replan).
  2. Flush Langfuse on shutdown so the last spans aren't lost.

Routers are wired below in `create_app`. Everything heavy (DB, scheduler,
Langfuse) is initialised lazily by the modules they live in — `lifespan`
just kicks the scheduler so the cron triggers fire.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .config import settings
from .rate_limit import limiter
from .routers import (
    admin as admin_router,
)
from .routers import (
    auth as auth_router,
)
from .routers import (
    calendar as calendar_router,
)
from .routers import (
    chat as chat_router,
)
from .routers import (
    checkins as checkins_router,
)
from .routers import (
    constraints as constraints_router,
)
from .routers import (
    goals as goals_router,
)
from .routers import (
    insights as insights_router,
)
from .routers import (
    me as me_router,
)
from .routers import (
    metrics as metrics_router,
)
from .routers import (
    onboarding as onboarding_router,
)
from .routers import (
    plans as plans_router,
)
from .routers import (
    push as push_router,
)
from .routers import (
    rules as rules_router,
)
from .routers import (
    tasks as tasks_router,
)
from .routers import (
    weekly as weekly_router,
)
from .routers._deps import problem_response
from .seed import load_templates
from .services import observability as obs
from .services import persistence
from .services.scheduler import build_scheduler
from .services.weekly_rollup import persist_rollup_for_user

log = logging.getLogger(__name__)


_TZ = "UTC"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # §11 — fail-fast template validation. Bad YAML must stop boot, not get
    # caught at request time.
    templates = load_templates()
    app.state.templates = templates
    log.info("lifespan: validated %d domain templates", len(templates))

    sched = build_scheduler(
        user_iter=persistence.user_iter,
        pattern_inputs=persistence.pattern_inputs,
        pattern_persist=persistence.pattern_persist,
        state_inputs=persistence.state_inputs,
        state_persist=persistence.state_persist,
        replan_fn=persistence.replan_fn,
        rollup_fn=persist_rollup_for_user,
        timezone=_TZ,
    )
    sched.start()
    log.info(
        "lifespan: scheduler started — reflection=%r replan=%r tz=%s",
        settings.reflection_synthesis_cron,
        settings.nightly_replan_cron,
        _TZ,
    )
    app.state.scheduler = sched

    try:
        yield
    finally:
        try:
            sched.shutdown(wait=False)
            log.info("lifespan: scheduler stopped")
        except Exception as exc:  # noqa: BLE001
            log.warning("lifespan: scheduler shutdown error: %s", exc)
        try:
            obs.flush()
        except Exception as exc:  # noqa: BLE001
            log.warning("lifespan: langfuse flush error: %s", exc)


def create_app() -> FastAPI:
    app = FastAPI(
        title="ARO",
        version="0.1.0",
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    # slowapi's handler is typed for RateLimitExceeded specifically, narrower
    # than add_exception_handler's generic Exception signature — sound at
    # runtime (Starlette dispatches by the registered exception type), just
    # not expressible without variance mypy doesn't infer here.
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    # CORS origins come from settings.cors_origins (CORS_ORIGINS env var,
    # comma-separated) — defaults to localhost for dev, set to the real web
    # origin(s) in prod.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, Any]:
        # api_contract.md §9 — checks Postgres + Pinecone. Redis is post-MVP.
        from sqlalchemy import text

        from .db.session import SessionLocal
        from .services import memory as mem

        deps: dict[str, str] = {}
        ok = True
        try:
            with SessionLocal() as s:
                s.execute(text("SELECT 1"))
            deps["postgres"] = "ok"
        except Exception as exc:  # noqa: BLE001
            deps["postgres"] = f"error: {exc.__class__.__name__}"
            ok = False
        try:
            idx = mem._get_index()
            deps["pinecone"] = "ok" if idx is not None else "not_configured"
        except Exception as exc:  # noqa: BLE001
            deps["pinecone"] = f"error: {exc.__class__.__name__}"
            ok = False
        body = {"status": "ok" if ok else "degraded", "deps": deps}
        if not ok:
            return JSONResponse(status_code=503, content=body)
        return body

    # RFC 7807 Problem Details on errors (api_contract.md §0).
    @app.exception_handler(HTTPException)
    async def _http_exc(request: Request, exc: HTTPException):
        title = exc.detail if isinstance(exc.detail, str) else "HTTPException"
        return problem_response(
            status_code=exc.status_code,
            title=title.split("\n", 1)[0][:120],
            detail=str(exc.detail) if not isinstance(exc.detail, str) else None,
            instance=str(request.url.path),
        )

    @app.exception_handler(RequestValidationError)
    async def _val_exc(request: Request, exc: RequestValidationError):
        return problem_response(
            status_code=422,
            title="ValidationError",
            detail="Request body failed validation.",
            instance=str(request.url.path),
            extras={"errors": jsonable_encoder(exc.errors())},
        )

    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(me_router.router, prefix="/api/v1")
    app.include_router(goals_router.router, prefix="/api/v1")
    app.include_router(constraints_router.router, prefix="/api/v1")
    app.include_router(calendar_router.router, prefix="/api/v1")
    app.include_router(metrics_router.router, prefix="/api/v1")
    app.include_router(rules_router.router, prefix="/api/v1")
    app.include_router(plans_router.router, prefix="/api/v1")
    app.include_router(tasks_router.router, prefix="/api/v1")
    app.include_router(checkins_router.router, prefix="/api/v1")
    app.include_router(insights_router.router, prefix="/api/v1")
    app.include_router(weekly_router.router, prefix="/api/v1")
    app.include_router(push_router.router, prefix="/api/v1")
    app.include_router(chat_router.router, prefix="/api/v1")
    app.include_router(admin_router.router, prefix="/api/v1")

    return app


app = create_app()
