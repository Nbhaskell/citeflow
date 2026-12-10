"""HTTP API (docs/TRD.md section 8).

Every route except status and login needs a session. A run goes on in the background after the
response (202), so the request does not wait for the model; the task page reads its progress.
Email and invoice text is returned as JSON data for the UI to render as text.
"""

import json
import logging
import secrets
import sqlite3
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, Depends, FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from citeflow import __version__
from citeflow.agent.loop import drive
from citeflow.agent.prompts import PROMPT_VERSION
from citeflow.api.auth import (
    SESSION_SECONDS,
    LoginLimiter,
    check_login,
    require_admin,
    session_user,
)
from citeflow.api.errors import (
    ApiError,
    ErrorResponse,
    error_response,
    install_error_handlers,
    new_request_id,
)
from citeflow.api.evidence import evidence
from citeflow.config import Settings
from citeflow.db import connect, migrate, now
from citeflow.db.demo import reset_demo
from citeflow.db.repository import (
    close_task,
    decide_approval,
    get_approval,
    get_run,
    get_task,
    start_run,
)
from citeflow.export import export_queued
from citeflow.models import ApprovalStatus, TaskStatus
from citeflow.providers import make_provider
from citeflow.providers.base import ModelProvider
from citeflow.traces.cost import MICRO, spent_microusd

log = logging.getLogger("citeflow.api")

# Local only until the deployment phase.
HOST = "127.0.0.1"
DEPLOYED_HOST = "0.0.0.0"  # inside the container; the host proxy is the only way in
PORT = 8400
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# The built web UI (`npm --prefix web run build`); served by the API only when deployed (D-060).
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
RESET = 0  # a claim that no task id can have: the demo reset holds it


# Response and request shapes


class Status(BaseModel):
    """What the service can say about itself. `model_reachable` is None: the model is not
    called to answer a status request."""

    service: str
    version: str
    provider: str
    model: str | None
    allow_hosted: bool
    synthetic_data: bool
    model_reachable: bool | None
    database: str | None
    mcp_server: str | None
    spend_usd_today: str | None


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: int
    username: str
    role: str


class TaskOut(BaseModel):
    id: int
    email_id: str
    status: str
    stop_reason: str | None
    created_at: str
    updated_at: str


class TaskSummary(TaskOut):
    from_name: str
    subject: str


class EmailOut(BaseModel):
    id: str
    from_name: str
    from_address: str
    to_address: str
    subject: str
    body: str
    received_at: str


class AttachmentOut(BaseModel):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str


class StepOut(BaseModel):
    id: int
    seq: int
    kind: str
    tool_name: str | None
    reason: str | None
    arguments: Any
    result: Any
    error: str | None
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    cost_microusd: int
    started_at: str
    duration_ms: int


class RunOut(BaseModel):
    id: int
    provider: str
    model: str | None
    prompt_version: str
    started_at: str
    ended_at: str | None
    outcome: str | None
    fail_reason: str | None
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    cost_microusd: int
    steps: list[StepOut]


class ApprovalOut(BaseModel):
    id: int
    task_id: int
    run_id: int
    step_id: int
    kind: str
    status: str
    proposed: dict[str, Any]
    final: dict[str, Any] | None
    reason: str | None
    decided_by: int | None
    created_at: str
    decided_at: str | None


class ReplyDraftOut(BaseModel):
    id: int
    approval_id: int
    to_address: str
    subject: str
    body: str
    created_at: str


class PaymentEntryOut(BaseModel):
    id: int
    approval_id: int
    vendor_id: str
    invoice_number: str
    amount_cents: int
    due_date: str
    status: str
    export_id: int | None
    created_at: str


class TaskEventOut(BaseModel):
    from_status: str | None
    to_status: str
    user_id: int | None
    at: str


class InvoiceLineOut(BaseModel):
    description: str
    qty: int
    unit_price_cents: int
    amount_cents: int


class BankOut(BaseModel):
    bank_name: str
    account_name: str
    routing: str
    account: str


class InvoiceOut(BaseModel):
    number: str
    date: str
    due_date: str
    po_number: str | None
    vendor_name: str
    vendor_email: str
    vendor_phone: str
    lines: list[InvoiceLineOut]
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    bank: BankOut
    notes: str


class VendorOut(BaseModel):
    vendor_id: str
    name: str
    aliases: list[str]
    email: str
    phone: str
    terms_days: int
    bank_on_file: BankOut


class PoLineOut(BaseModel):
    line_no: int
    sku: str
    description: str
    qty: int
    unit_price_cents: int


class PurchaseOrderOut(BaseModel):
    po_number: str
    vendor_id: str
    po_date: str
    status: str
    lines: list[PoLineOut]


class FindingOut(BaseModel):
    """`found` and `expected` are cents for money codes, otherwise text (for example a date)."""

    code: str
    line: int | None
    found: int | str | None
    expected: int | str | None


class EvidenceOut(BaseModel):
    """Computed in code from the email and the invoice, not taken from the model."""

    invoice: InvoiceOut | None
    vendor: VendorOut | None
    purchase_order: PurchaseOrderOut | None
    findings: list[FindingOut]
    not_checked: list[str]


class TaskDetail(TaskOut):
    email: EmailOut
    attachments: list[AttachmentOut]
    runs: list[RunOut]
    approvals: list[ApprovalOut]
    reply_drafts: list[ReplyDraftOut]
    payment_entries: list[PaymentEntryOut]
    events: list[TaskEventOut]
    evidence: EvidenceOut
    running_now: bool


class RunStarted(BaseModel):
    task_id: int
    run_id: int


class Decision(BaseModel):
    """approve: apply the proposal. edit: apply `edited` instead. reject: apply nothing; a
    reason is required."""

    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "edit", "reject"]
    edited: dict[str, Any] | None = None
    reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def fields_fit_the_decision(self) -> "Decision":
        if (self.decision == "edit") != (self.edited is not None):
            raise ValueError("`edited` is given exactly when the decision is edit.")
        if self.decision == "reject" and not (self.reason and self.reason.strip()):
            raise ValueError("A rejection needs a reason.")
        return self


DECISIONS = {
    "approve": ApprovalStatus.APPROVED,
    "edit": ApprovalStatus.EDITED,
    "reject": ApprovalStatus.REJECTED,
}


class ExportOut(BaseModel):
    id: int
    created_by: int | None
    entry_count: int
    total_cents: int
    sha256: str
    created_at: str


class Metrics(BaseModel):
    tasks_by_status: dict[str, int]
    decisions_by_status: dict[str, int]
    pending_approvals: int
    runs_by_outcome: dict[str, int]
    average_run_active_ms: int | None
    input_tokens: int
    output_tokens: int
    hosted_spend_usd_total: str
    payment_entries_by_status: dict[str, int]
    exports: int


class ResetDone(BaseModel):
    tasks: int


def _usd(microusd: int) -> str:
    return f"{Decimal(microusd) / MICRO:.4f}"


def _counts(conn: sqlite3.Connection, sql: str) -> dict[str, int]:
    return {row[0]: row[1] for row in conn.execute(sql)}


def _approval_out(row: sqlite3.Row) -> ApprovalOut:
    data = dict(row)
    data["proposed"] = json.loads(data.pop("proposed_json"))
    final = data.pop("final_json")
    data["final"] = None if final is None else json.loads(final)
    return ApprovalOut.model_validate(data)


def _step_out(row: sqlite3.Row) -> StepOut:
    data = dict(row)
    for name in ("arguments", "result"):
        text = data.pop(f"{name}_json")
        data[name] = None if text is None else json.loads(text)
    return StepOut.model_validate(data)


# The app


class Runner:
    """Drives runs in the background, one at a time per task.

    shortcut: in memory and per process; several API workers would need the claim in the
    database.
    """

    def __init__(self, settings: Settings, provider: ModelProvider | None) -> None:
        self.settings = settings
        self._provider = provider
        self.active: set[int] = set()  # task ids
        self._lock = threading.Lock()

    @property
    def provider(self) -> ModelProvider:
        if self._provider is None:
            self._provider = make_provider(self.settings)
        return self._provider

    def claim(self, task_id: int) -> None:
        with self._lock:
            if task_id in self.active or RESET in self.active:
                raise ApiError(409, "run_in_progress", "A run on this task is going on now.")
            self.active.add(task_id)

    def claim_all(self) -> None:
        """For the demo reset: refused while any run goes on, and no run starts until
        `release(RESET)`."""
        with self._lock:
            if self.active:
                raise ApiError(409, "run_in_progress", "Wait until no run is going on.")
            self.active.add(RESET)

    def check_provider(self, conn: sqlite3.Connection, run_id: int) -> None:
        """A run goes on only with the provider and model it started with (the loop refuses
        otherwise); refuse before anything changes."""
        run = get_run(conn, run_id)
        if (run["provider"], run["model"]) != (self.provider.name, self.provider.model):
            raise ApiError(
                409,
                "provider_changed",
                "The run started with another provider or model than the API now uses.",
            )

    def release(self, task_id: int) -> None:
        with self._lock:
            self.active.discard(task_id)

    async def drive(self, task_id: int, run_id: int) -> None:
        conn = connect(self.settings.db_path)
        try:
            await drive(conn, run_id, self.provider, self.settings)
        except Exception as error:  # the run is already ended as failed by the loop
            log.warning("run %d: drive stopped (%s)", run_id, type(error).__name__)
        finally:
            conn.close()
            self.release(task_id)


def create_app(settings: Settings, provider: ModelProvider | None = None) -> FastAPI:
    """`provider` is for tests; without it the provider that CITEFLOW_PROVIDER names is made at
    the first run."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = connect(settings.db_path)
        try:
            migrate(conn)
        finally:
            conn.close()
        yield

    app = FastAPI(
        title="CiteFlow API",
        version=__version__,
        lifespan=lifespan,
        responses={"default": {"model": ErrorResponse}},
    )
    runner = app.state.runner = Runner(settings, provider)
    limiter = LoginLimiter()
    secret = (
        settings.session_secret.get_secret_value()
        if settings.session_secret
        else secrets.token_urlsafe(32)
    )

    @app.middleware("http")
    async def request_id_and_origin(request: Request, call_next: Any) -> Response:
        request.state.request_id = new_request_id(request.headers.get("x-request-id"))
        origin = request.headers.get("origin")
        # A page of another site (or another local port) cannot make a change with the cookie.
        if (
            request.method in UNSAFE_METHODS
            and origin is not None
            and urlsplit(origin).netloc != request.headers.get("host")
        ):
            return error_response(
                request, 403, "bad_origin", "Requests from other sites are refused."
            )
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    # Added after the middleware above, so it runs first and the session is set for it.
    app.add_middleware(
        SessionMiddleware,
        secret_key=secret,
        session_cookie="citeflow_session",
        max_age=SESSION_SECONDS,
        same_site="lax",
        https_only=settings.deployed,
    )
    install_error_handlers(app)

    def db() -> Iterator[sqlite3.Connection]:
        conn = connect(settings.db_path, any_thread=True)
        try:
            yield conn
        finally:
            conn.close()

    Conn = Annotated[sqlite3.Connection, Depends(db)]

    def user(request: Request, conn: Conn) -> sqlite3.Row:
        return session_user(request, conn)

    User = Annotated[sqlite3.Row, Depends(user)]

    @app.get("/api/status")
    def status() -> Status:
        try:
            conn = connect(settings.db_path)
            try:
                spend = _usd(spent_microusd(conn, now()[:10] + "T00:00:00.000Z"))
            finally:
                conn.close()
            database = "ok"
        except sqlite3.Error:
            spend, database = None, "unavailable"
        return Status(
            service="citeflow",
            version=__version__,
            provider=settings.provider,
            model=settings.model,
            allow_hosted=settings.allow_hosted,
            synthetic_data=True,
            model_reachable=None,
            database=database,
            mcp_server="in_process",
            spend_usd_today=spend,
        )

    # Login

    @app.post("/api/auth/login")
    def login(body: Login, request: Request, conn: Conn) -> UserOut:
        client = request.client.host if request.client else "unknown"
        found = check_login(conn, limiter, body.username, body.password, client)
        request.session.clear()
        request.session["user_id"] = found["id"]
        return UserOut(id=found["id"], username=found["username"], role=found["role"])

    @app.get("/api/auth/me")
    def me(found: User) -> UserOut:
        """The logged-in user (401 when the session ended)."""
        return UserOut(id=found["id"], username=found["username"], role=found["role"])

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request) -> Response:
        request.session.clear()
        return Response(status_code=204)

    # Tasks

    @app.get("/api/tasks")
    def list_tasks(conn: Conn, _: User, status: TaskStatus | None = None) -> list[TaskSummary]:
        rows = conn.execute(
            "SELECT t.*, e.from_name, e.subject FROM tasks t JOIN emails e ON e.id = t.email_id"
            " WHERE ? IS NULL OR t.status = ? ORDER BY t.created_at DESC, t.id DESC",
            (status, status),
        )
        return [TaskSummary.model_validate(dict(r)) for r in rows]

    @app.get("/api/tasks/{task_id}")
    def task_detail(task_id: int, conn: Conn, _: User) -> TaskDetail:
        task = dict(get_task(conn, task_id))
        email = conn.execute("SELECT * FROM emails WHERE id = ?", (task["email_id"],)).fetchone()
        runs = []
        for run in conn.execute("SELECT * FROM runs WHERE task_id = ? ORDER BY id", (task_id,)):
            steps = conn.execute("SELECT * FROM steps WHERE run_id = ? ORDER BY seq", (run["id"],))
            trace = [_step_out(s) for s in steps]
            runs.append(RunOut.model_validate({**dict(run), "steps": trace}))

        def rows(sql: str) -> list[dict[str, Any]]:
            return [dict(r) for r in conn.execute(sql, (task_id,))]

        return TaskDetail.model_validate(
            {
                **task,
                "email": dict(email),
                "attachments": [
                    dict(a)
                    for a in conn.execute(
                        "SELECT id, filename, content_type, size_bytes, sha256 FROM attachments"
                        " WHERE email_id = ? ORDER BY id",
                        (task["email_id"],),
                    )
                ],
                "runs": runs,
                "approvals": [
                    _approval_out(a)
                    for a in conn.execute(
                        "SELECT * FROM approvals WHERE task_id = ? ORDER BY id", (task_id,)
                    )
                ],
                "reply_drafts": rows("SELECT * FROM reply_drafts WHERE task_id = ? ORDER BY id"),
                "payment_entries": rows(
                    "SELECT * FROM payment_entries WHERE task_id = ? ORDER BY id"
                ),
                "events": rows("SELECT * FROM task_events WHERE task_id = ? ORDER BY id"),
                "evidence": evidence(conn, task_id, task["email_id"]),
                "running_now": task_id in runner.active,
            }
        )

    @app.post("/api/tasks/{task_id}/run", status_code=202)
    def run_task(task_id: int, conn: Conn, me: User, background: BackgroundTasks) -> RunStarted:
        """Start a run on a new or failed task, or resume a running task whose run is not
        going on (after a restart). A task that waits for an approval goes on by its decision."""
        runner.claim(task_id)
        try:
            task = get_task(conn, task_id)
            if task["status"] == TaskStatus.RUNNING:
                open_run = conn.execute(
                    "SELECT id FROM runs WHERE task_id = ? AND outcome IS NULL", (task_id,)
                ).fetchone()
                if open_run is None:
                    raise ApiError(409, "illegal_transition", "The task has no open run.")
                run_id = int(open_run["id"])
                runner.check_provider(conn, run_id)
            else:
                p = runner.provider
                run_id = start_run(conn, task_id, p.name, p.model, PROMPT_VERSION, me["id"])
        except BaseException:
            runner.release(task_id)
            raise
        background.add_task(runner.drive, task_id, run_id)
        return RunStarted(task_id=task_id, run_id=run_id)

    @app.get(
        "/api/attachments/{attachment_id}",
        response_class=Response,
        responses={200: {"content": {"application/pdf": {}}, "description": "The PDF file"}},
    )
    def attachment(attachment_id: str, conn: Conn, _: User) -> Response:
        """Download an invoice PDF. It is sent as a download, never shown inside the app."""
        row = conn.execute(
            "SELECT content, content_type FROM attachments WHERE id = ?", (attachment_id,)
        ).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "No item with that id.")
        # The file name is fixed: the stored name is untrusted text.
        return Response(
            row["content"],
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="invoice.pdf"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.post("/api/tasks/{task_id}/close")
    def close(task_id: int, conn: Conn, me: User) -> TaskOut:
        close_task(conn, task_id, me["id"])
        return TaskOut.model_validate(dict(get_task(conn, task_id)))

    # Approvals

    @app.post("/api/approvals/{approval_id}", status_code=202)
    def decide(
        approval_id: int, body: Decision, conn: Conn, me: User, background: BackgroundTasks
    ) -> ApprovalOut:
        """Record the decision, apply the action unless rejected, then resume the run in the
        background."""
        approval = get_approval(conn, approval_id)
        task_id = int(approval["task_id"])
        runner.claim(task_id)
        try:
            runner.check_provider(conn, int(approval["run_id"]))
            decided = decide_approval(
                conn,
                approval_id,
                DECISIONS[body.decision],
                edited=body.edited,
                reason=body.reason,
                user_id=me["id"],
            )
        except BaseException:
            runner.release(task_id)
            raise
        background.add_task(runner.drive, task_id, int(decided["run_id"]))
        return _approval_out(decided)

    # Exports

    @app.get("/api/exports")
    def list_exports(conn: Conn, _: User) -> list[ExportOut]:
        rows = conn.execute(
            "SELECT id, created_by, entry_count, total_cents, sha256, created_at FROM exports"
            " ORDER BY id DESC"
        )
        return [ExportOut.model_validate(dict(r)) for r in rows]

    @app.post(
        "/api/exports",
        status_code=201,
        response_class=Response,
        responses={201: {"content": {"text/csv": {}}, "description": "The CSV file"}},
    )
    def create_export(conn: Conn, me: User) -> Response:
        """Export every queued payment entry as one CSV file. Exported entries are never
        exported again."""
        export_id, content = export_queued(conn, me["id"])
        return Response(
            content.encode("utf-8"),
            status_code=201,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="citeflow-export-{export_id}.csv"',
                "X-Export-Id": str(export_id),
            },
        )

    # Metrics and demo

    @app.get("/api/metrics")
    def metrics(conn: Conn, _: User) -> Metrics:
        tokens = conn.execute(
            "SELECT COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0) FROM runs"
        ).fetchone()
        average = conn.execute(
            "SELECT AVG(ms) FROM (SELECT SUM(s.duration_ms) AS ms FROM runs r"
            " JOIN steps s ON s.run_id = r.id WHERE r.outcome IS NOT NULL GROUP BY r.id)"
        ).fetchone()[0]
        return Metrics(
            tasks_by_status=_counts(conn, "SELECT status, COUNT(*) FROM tasks GROUP BY status"),
            decisions_by_status=_counts(
                conn,
                "SELECT status, COUNT(*) FROM approvals WHERE status <> 'pending' GROUP BY status",
            ),
            pending_approvals=conn.execute(
                "SELECT COUNT(*) FROM approvals WHERE status = 'pending'"
            ).fetchone()[0],
            runs_by_outcome=_counts(
                conn,
                "SELECT COALESCE(outcome, 'open'), COUNT(*) FROM runs GROUP BY 1",
            ),
            average_run_active_ms=None if average is None else round(average),
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            hosted_spend_usd_total=_usd(spent_microusd(conn)),
            payment_entries_by_status=_counts(
                conn, "SELECT status, COUNT(*) FROM payment_entries GROUP BY status"
            ),
            exports=conn.execute("SELECT COUNT(*) FROM exports").fetchone()[0],
        )

    @app.post("/api/demo/reset")
    def demo_reset(conn: Conn, me: User) -> ResetDone:
        """Delete all business and work data and load the synthetic demo set again (admin)."""
        require_admin(me)
        runner.claim_all()
        try:
            tasks = reset_demo(conn)
        finally:
            runner.release(RESET)
        log.info("demo reset by user %d", me["id"])
        return ResetDone(tasks=tasks)

    if settings.deployed and WEB_DIST.is_dir():
        # Last, so every /api route wins. The UI uses hash routes, so no fallback page is needed.
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return app
