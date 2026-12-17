"""Serve the single-workspace control center and its same-origin API."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from functools import partial
import json
import logging
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import Lock
from typing import Annotated, TypeVar
from uuid import uuid4

from alembic.util.exc import CommandError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agentnexus.application.operations import RunNotFound, WorkspaceService, provider_summaries
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import Identifier, RunRecord
from agentnexus.memory.markdown import published_handoff
from agentnexus.orchestration.workflow import list_workflows
from agentnexus.providers.config import load_profiles
from agentnexus.workspace.config import load_config
from agentnexus.workspace.git import GitWorkspace, scoped_git_environment
from agentnexus.workspace.lease import WorkspaceBusy


logger = logging.getLogger(__name__)
ASSETS = Path(__file__).with_name("web_assets")
SESSION_HEADER = "x-agentnexus-session"
BODY_LIMIT = 24_576
OUTPUT_LIMIT = 16_000
HISTORY_LIMIT = 50
Payload = TypeVar("Payload", bound=BaseModel)


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartRequest(EmptyRequest):
    goal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    workflow: Identifier
    provider: Identifier


class ResumeRequest(EmptyRequest):
    provider: Identifier | None = None


class ApproveRequest(EmptyRequest):
    checkpoint_id: str = Field(min_length=1, max_length=128)


@dataclass
class Job:
    run_id: str
    running: bool = True
    error: str | None = None


class ExecutionSlot:
    """Track one HTTP-submitted operation while the workspace lease guards all writers."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agentnexus-run")
        self._job: Job | None = None

    def snapshot(self) -> dict | None:
        with self._lock:
            return asdict(self._job) if self._job is not None else None

    def submit(self, run_id: str, operation: Callable[[], RunRecord]) -> dict:
        with self._lock:
            if self._job is not None and self._job.running:
                raise WorkspaceBusy("The control center already has an active operation.")
            job = Job(run_id)
            self._executor.submit(self._execute, job, operation)
            self._job = job
            return asdict(job)

    def close(self) -> None:
        self._executor.shutdown(wait=True)

    def _execute(self, job: Job, operation: Callable[[], RunRecord]) -> None:
        error = None
        try:
            operation()
        except AgentNexusError as exc:
            error = str(exc)
        except Exception:
            logger.exception("The workspace operation failed.")
            error = "The workspace operation failed. Check the server log and saved checkpoints."
        finally:
            with self._lock:
                job.error = error
                job.running = False


class LocalBrowserSession:
    def __init__(self, app: ASGIApp, *, host: str, token: str) -> None:
        self.app, self.host, self.token = app, host, token
        self.origin = f"http://{host}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        headers = request.headers

        async def secured_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []),
                    (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-security-policy", b"default-src 'none'; script-src 'self'; style-src 'self'; "
                     b"connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"),
                ]
            await send(message)

        is_mutation = request.method not in {"GET", "HEAD", "OPTIONS"}
        origins = headers.getlist("origin")
        if headers.getlist("host") != [self.host]:
            response = _json({"error": "Use the loopback address printed by agentnexus ui."}, status=403)
        elif (origins or is_mutation) and origins != [self.origin]:
            response = _json({"error": "The request origin does not match this control center."}, status=403)
        elif scope["path"].startswith("/api/") and not self._has_session(request):
            response = _json({"error": "Reload the control center to start a local session."}, status=403)
        else:
            await self.app(scope, receive, secured_send)
            return
        await response(scope, receive, secured_send)

    def _has_session(self, request: Request) -> bool:
        values = request.headers.getlist(SESSION_HEADER)
        return len(values) == 1 and compare_digest(values[0].encode(), self.token.encode())


def create_app(service: WorkspaceService, port: int) -> Starlette:
    token = token_urlsafe(32)
    page = (ASSETS / "index.html").read_text(encoding="utf-8").replace("__SESSION_TOKEN__", token)

    @asynccontextmanager
    async def lifespan(app: Starlette):
        jobs = ExecutionSlot()
        app.state.jobs = jobs
        try:
            yield
        finally:
            await run_in_threadpool(jobs.close)

    def index(request: Request) -> HTMLResponse:
        return HTMLResponse(page)

    def metadata(request: Request) -> Response:
        target = service.workspace
        config = load_config(target)
        profiles = provider_summaries(target)
        for profile in profiles:
            probe = service.store.latest_probe(profile["kind"], profile["id"])
            if probe:
                profile["probe"] = probe
        return _json({"workspace": {"name": target.root.name, "path": str(target.root)},
                      "max_tokens": config.budget.max_tokens, "test_configured": bool(config.tests.command),
                      "providers": profiles,
                      "workflows": [{"id": recipe.id, "goals": recipe.goals,
                                     "roles": sorted({recipe.orchestrator, *(getattr(s, "agent", "harness") for s in recipe.steps)}),
                                     "paths": sorted({p for s in recipe.steps for p in getattr(s, "writable_paths", [])}),
                                     "steps": [s.id for s in recipe.steps], "tests": any(s.kind == "test" for s in recipe.steps)} for recipe in list_workflows(target)]})

    def history(request: Request) -> Response:
        return _json({"runs": service.history(HISTORY_LIMIT), "job": request.app.state.jobs.snapshot()})

    def detail(request: Request) -> Response:
        record = service.status(request.path_params["run_id"])
        view = _record_view(record, pause_requested=service.store.control(record.run.id).pause_requested)
        package = service.store.latest_handoff(record.run.id)
        view["handoff"] = package.model_dump(mode="json", include={
            "id", "checkpoint_id", "provider_id", "status", "created_at", "next_step", "fingerprint",
        }) if package else None
        return _json(view)

    def review(request: Request) -> Response:
        view = service.review(request.path_params["run_id"])
        del view["test_run"], view["delta"]
        return _json(view)

    def handoff(request: Request) -> Response:
        run_id = request.path_params["run_id"]
        service.status(run_id)
        package = service.store.latest_handoff(run_id)
        path = published_handoff(service.workspace, package) if package else None
        if package is None or path is None:
            return _json({"path": None, "prompt": None})
        return _json({"path": str(path), "prompt": package.continuation_prompt(
            path.relative_to(service.workspace.root).as_posix())})

    async def start(request: Request) -> Response:
        body = await _read_body(request, StartRequest)
        await run_in_threadpool(_check_provider, service.workspace, body.provider)
        run_id = uuid4().hex
        operation = partial(service.run, body.goal, body.workflow, body.provider, run_id=run_id)
        return _json(request.app.state.jobs.submit(run_id, operation), status=202)

    async def action(request: Request) -> Response:
        run_id = request.path_params["run_id"]
        name = request.path_params["action"]
        if name == "resume":
            body = await _read_body(request, ResumeRequest)
            await run_in_threadpool(service.status, run_id)
            if body.provider is not None:
                await run_in_threadpool(_check_provider, service.workspace, body.provider)
            return _json(request.app.state.jobs.submit(run_id, partial(service.resume, run_id, body.provider)), status=202)
        if name == "approve":
            body = await _read_body(request, ApproveRequest)
            try:
                record = await run_in_threadpool(service.approve, run_id, expected_checkpoint=body.checkpoint_id)
            except (RunNotFound, WorkspaceBusy):
                raise
            except AgentNexusError as exc:
                raise HTTPException(409, str(exc)) from exc
            return _json(_record_view(record))
        if name == "pause":
            await _read_body(request, EmptyRequest)
            result = await run_in_threadpool(service.pause, run_id)
            return _json(_record_view(result) if isinstance(result, RunRecord) else result)
        if name == "handoff":
            await _read_body(request, EmptyRequest)
            result = await run_in_threadpool(service.handoff, run_id)
            return _json({key: result[key] for key in ("path", "prompt")})
        raise HTTPException(404, "Unknown run action.")

    routes = [
        Route("/", index),
        Route("/assets/control.css", lambda request: FileResponse(ASSETS / "control.css", media_type="text/css")),
        Route("/assets/control.js", lambda request: FileResponse(ASSETS / "control.js", media_type="text/javascript")),
        Route("/api/workspace", metadata),
        Route("/api/runs", history),
        Route("/api/runs", start, methods=["POST"]),
        Route("/api/runs/{run_id}", detail),
        Route("/api/runs/{run_id}/review", review),
        Route("/api/runs/{run_id}/handoff", handoff),
        Route("/api/runs/{run_id}/{action}", action, methods=["POST"]),
    ]
    return Starlette(routes=routes, lifespan=lifespan,
                     middleware=[Middleware(LocalBrowserSession, host=f"127.0.0.1:{port}", token=token)],
                     exception_handlers={HTTPException: _http_error, AgentNexusError: _operation_error,
                                         SQLAlchemyError: _storage_error, CommandError: _storage_error,
                                         OSError: _storage_error})


def serve(path: Path, port: int) -> None:
    import uvicorn

    workspace = GitWorkspace.discover(path.resolve(), env=scoped_git_environment())
    app = create_app(WorkspaceService(workspace), port)
    uvicorn.run(app, host="127.0.0.1", port=port, workers=1, proxy_headers=False, ws="none", access_log=False)


def _check_provider(workspace: GitWorkspace, provider: str) -> None:
    if provider not in load_profiles(workspace):
        raise AgentNexusError("Select a configured provider profile.")


async def _read_body(request: Request, contract: type[Payload]) -> Payload:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send an application/json body.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > BODY_LIMIT:
            raise HTTPException(413, "The request is too large.")
        body.extend(chunk)
    try:
        return contract.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(422, "The request fields are invalid.") from exc


def _record_view(record: RunRecord, *, pause_requested: bool = False) -> dict:
    run = record.run.model_dump(mode="json", include={
        "id", "provider_id", "result", "workflow", "error", "approved_at", "started_at", "tokens_used",
    })
    test = record.test_run.model_dump(mode="json", exclude={"verified_digest", "started_digest"}) if record.test_run else None
    if test is not None:
        for stream in ("stdout", "stderr"):
            if len(test[stream]) > OUTPUT_LIMIT:
                test[stream] = test[stream][:OUTPUT_LIMIT] + "\n[Output excerpt. Full output is in the saved run.]"
    attempts = [attempt.model_dump(mode="json", include={
        "sequence", "provider_id", "started_at", "finished_at", "status", "model", "usage", "error_code",
    }) for attempt in record.provider_attempts]
    return {"task": record.task.model_dump(mode="json"), "run": run, "test_run": test, "provider_attempts": attempts,
            "checkpoint_id": record.checkpoint.id, "pause_requested": pause_requested}


def _json(content: object, *, status: int = 200, headers: dict | None = None) -> Response:
    return Response(json.dumps(content, ensure_ascii=True), status_code=status, headers=headers, media_type="application/json")


async def _http_error(request: Request, error: HTTPException) -> Response:
    return _json({"error": error.detail}, status=error.status_code, headers=error.headers)


async def _operation_error(request: Request, error: AgentNexusError) -> Response:
    status = 404 if isinstance(error, RunNotFound) else 409 if isinstance(error, WorkspaceBusy) else 400
    return _json({"error": str(error)}, status=status)


async def _storage_error(request: Request, error: Exception) -> Response:
    logger.error("Could not read or update workspace state.", exc_info=error)
    return _json({"error": "Could not read or update workspace state. Check the server log."}, status=500)
