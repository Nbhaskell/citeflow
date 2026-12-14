"""The HTTP API: every route of docs/TRD.md section 8, login, sessions, the rate limit, errors,
and the acceptance check of Phase 6: approving, editing and rejecting each resume the run.

SYNTHETIC TEST DATA (universe/demo.json). Runs use FakeProvider scripts; TestClient finishes the
background run before the response returns.
"""

import csv
import io
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from citeflow import __version__
from citeflow.api import auth
from citeflow.api.app import HOST, PORT, create_app
from citeflow.api.auth import hash_password
from citeflow.config import Settings
from citeflow.db import connect, migrate, now
from citeflow.db.demo import load_demo
from citeflow.db.repository import create_user, start_run
from citeflow.export import amount, neutralize
from citeflow.models import Provider, UserRole
from citeflow.providers.fake import FakeProvider
from tests.test_agent_loop import PAYMENT, READS, TASK, reply

PASSWORD = "test-password-1234"
DRAFT = {"to_address": "hello@ledgerwell.example.com", "subject": "Invoice", "body": "Please fix."}


@pytest.fixture
def db_path(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "citeflow.db"
    conn = connect(path)
    migrate(conn)
    load_demo(conn)
    create_user(conn, "admin1", hash_password(PASSWORD), UserRole.ADMIN)
    create_user(conn, "rev1", hash_password(PASSWORD), UserRole.REVIEWER)
    conn.close()
    yield path


def make_client(db_path: Path, provider: FakeProvider | None = None, **env: str) -> TestClient:
    settings = Settings.model_validate(
        {"CITEFLOW_PROVIDER": "fake", "CITEFLOW_DB_PATH": str(db_path), **env}
    )
    return TestClient(create_app(settings, provider))


def login(client: TestClient, username: str = "rev1") -> TestClient:
    response = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider([])


@pytest.fixture
def client(db_path: Path, provider: FakeProvider) -> TestClient:
    return login(make_client(db_path, provider))


def query(db_path: Path, sql: str, *args: Any) -> list[sqlite3.Row]:
    conn = connect(db_path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def pause_for(client: TestClient, provider: FakeProvider, *calls: Any) -> int:
    """Run task 1 until its write tool pauses it. Returns the approval id."""
    provider.script = [*READS, reply(*calls)]
    response = client.post(f"/api/tasks/{TASK}/run")
    assert response.status_code == 202, response.text
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "awaiting_approval"
    return int(detail["approvals"][0]["id"])


# Status, errors and request ids


def test_status_reports_settings_database_and_spend(db_path: Path) -> None:
    body = make_client(db_path).get("/api/status").json()
    assert body == {
        "service": "citeflow",
        "version": __version__,
        "provider": "fake",
        "model": None,
        "allow_hosted": False,
        "synthetic_data": True,
        "model_reachable": None,
        "database": "ok",
        "mcp_server": "in_process",
        "spend_usd_today": "0.0000",
    }


def test_status_counts_archived_spend_of_today(db_path: Path) -> None:
    conn = connect(db_path)
    conn.execute("INSERT INTO spend_archive VALUES (?, 12345)", (now()[:10],))
    conn.execute("INSERT INTO spend_archive VALUES ('2000-01-01', 99)")
    conn.close()
    assert make_client(db_path).get("/api/status").json()["spend_usd_today"] == "0.0123"


def test_api_binds_to_localhost_on_the_documented_port() -> None:
    assert (HOST, PORT) == ("127.0.0.1", 8400)


def test_the_web_ui_is_served_only_when_deployed(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<p>ui</p>")
    monkeypatch.setattr("citeflow.api.app.WEB_DIST", dist)
    assert make_client(db_path).get("/").status_code == 404
    deployed = make_client(db_path, CITEFLOW_DEPLOYED="true", CITEFLOW_SESSION_SECRET="s" * 32)
    assert deployed.get("/").text == "<p>ui</p>"
    assert deployed.get("/api/status").json()["service"] == "citeflow"
    assert deployed.get("/api/nothing").status_code == 404
    monkeypatch.setattr("citeflow.api.app.WEB_DIST", tmp_path / "not-built")
    assert make_client(db_path, CITEFLOW_DEPLOYED="true", CITEFLOW_SESSION_SECRET="s" * 32)


def test_every_trd_route_is_in_the_openapi_schema(db_path: Path) -> None:
    paths = make_client(db_path).get("/openapi.json").json()["paths"]
    expected = {
        ("get", "/api/status"),
        ("post", "/api/auth/login"),
        ("post", "/api/auth/logout"),
        ("get", "/api/auth/me"),
        ("get", "/api/tasks"),
        ("get", "/api/tasks/{task_id}"),
        ("get", "/api/attachments/{attachment_id}"),
        ("post", "/api/tasks/{task_id}/run"),
        ("post", "/api/approvals/{approval_id}"),
        ("post", "/api/tasks/{task_id}/close"),
        ("get", "/api/exports"),
        ("post", "/api/exports"),
        ("get", "/api/metrics"),
        ("post", "/api/demo/reset"),
    }
    assert {(m, p) for p, methods in paths.items() for m in methods} == expected


def test_errors_have_one_shape_with_the_request_id(client: TestClient) -> None:
    response = client.get("/api/tasks/999", headers={"X-Request-ID": "req-abc-12345"})
    assert response.status_code == 404
    assert response.headers["X-Request-ID"] == "req-abc-12345"
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "No item with that id.",
            "request_id": "req-abc-12345",
        }
    }


def test_a_bad_request_id_is_replaced_and_every_response_has_one(client: TestClient) -> None:
    response = client.get("/api/tasks", headers={"X-Request-ID": "bad id <script>"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "bad id <script>"
    assert len(response.headers["X-Request-ID"]) == 16


def test_validation_errors_name_fields_never_values(client: TestClient) -> None:
    response = client.post("/api/approvals/1", json={"decision": "reject", "secret": "CANARY-1"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert "CANARY-1" not in response.text


def test_unknown_address_and_method(client: TestClient) -> None:
    assert client.get("/api/nothing").json()["error"]["code"] == "not_found"
    assert client.delete("/api/tasks").json()["error"]["code"] == "method_not_allowed"


# Login, sessions and the rate limit


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/auth/me"),
        ("get", "/api/tasks"),
        ("get", f"/api/tasks/{TASK}"),
        ("get", "/api/attachments/att-0001"),
        ("post", f"/api/tasks/{TASK}/run"),
        ("post", "/api/approvals/1"),
        ("post", f"/api/tasks/{TASK}/close"),
        ("get", "/api/exports"),
        ("post", "/api/exports"),
        ("get", "/api/metrics"),
        ("post", "/api/demo/reset"),
    ],
)
def test_every_route_but_status_and_login_needs_a_session(
    db_path: Path, method: str, path: str
) -> None:
    response = make_client(db_path).request(method, path, json={"decision": "approve"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_logged_in"


def test_login_sets_a_signed_http_only_cookie_and_logout_ends_it(db_path: Path) -> None:
    client = make_client(db_path)
    response = client.post("/api/auth/login", json={"username": "rev1", "password": PASSWORD})
    assert response.json() == {"id": 2, "username": "rev1", "role": "reviewer"}
    cookie = response.headers["set-cookie"].lower()
    assert "citeflow_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie
    assert client.get("/api/auth/me").json() == {"id": 2, "username": "rev1", "role": "reviewer"}
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/tasks").status_code == 401


def test_cookies_are_secure_when_deployed(db_path: Path) -> None:
    client = make_client(db_path, CITEFLOW_DEPLOYED="true", CITEFLOW_SESSION_SECRET="s" * 32)
    response = client.post("/api/auth/login", json={"username": "rev1", "password": PASSWORD})
    assert "secure" in response.headers["set-cookie"].lower()


def test_deployed_needs_a_session_secret() -> None:
    with pytest.raises(ValueError, match="CITEFLOW_SESSION_SECRET"):
        Settings.model_validate({"CITEFLOW_DEPLOYED": "true"})


def test_a_forged_cookie_is_refused(db_path: Path) -> None:
    client = make_client(db_path)
    client.cookies.set("citeflow_session", "eyJ1c2VyX2lkIjogMX0=.forged.sig")
    assert client.get("/api/tasks").status_code == 401


def test_wrong_password_unknown_user_and_disabled_user_get_one_answer(db_path: Path) -> None:
    conn = connect(db_path)
    conn.execute("UPDATE users SET disabled_at = '2026-12-09T00:00:00.000Z' WHERE id = 1")
    conn.close()
    client = make_client(db_path)
    answers = [
        client.post("/api/auth/login", json={"username": u, "password": p}).json()["error"]
        for u, p in [("rev1", "wrong"), ("nobody", PASSWORD), ("admin1", PASSWORD)]
    ]
    assert {(a["code"], a["message"]) for a in answers} == {
        ("login_failed", "The username or password is wrong.")
    }


def test_a_disabled_user_loses_the_session_at_once(client: TestClient, db_path: Path) -> None:
    conn = connect(db_path)
    conn.execute("UPDATE users SET disabled_at = '2026-12-09T00:00:00.000Z' WHERE id = 2")
    conn.close()
    assert client.get("/api/tasks").status_code == 401


def test_login_is_rate_limited_per_username(db_path: Path) -> None:
    client = make_client(db_path)
    for _ in range(auth.MAX_FAILURES):
        bad = client.post("/api/auth/login", json={"username": "rev1", "password": "wrong"})
        assert bad.status_code == 401
    response = client.post("/api/auth/login", json={"username": "rev1", "password": PASSWORD})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "too_many_attempts"


def test_the_rate_limit_window_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr("citeflow.api.auth.time.monotonic", lambda: clock[0])
    limiter = auth.LoginLimiter()
    for _ in range(auth.MAX_FAILURES):
        limiter.fail("user:a", "client:x")
    assert limiter.blocked("user:a") and limiter.blocked("client:x")
    limiter.blocked("user:never-failed")
    assert len(limiter._failures) == 2  # a check adds no key
    clock[0] += auth.WINDOW_SECONDS
    assert not limiter.blocked("user:a", "client:x")
    assert limiter._failures == {}  # old failures and their keys are dropped


def test_a_change_from_another_site_is_refused(client: TestClient) -> None:
    other = client.post(f"/api/tasks/{TASK}/close", headers={"Origin": "http://127.0.0.1:5174"})
    assert other.status_code == 403
    assert other.json()["error"]["code"] == "bad_origin"
    same = client.post(f"/api/tasks/{TASK}/close", headers={"Origin": "http://testserver"})
    assert same.json()["error"]["code"] == "illegal_transition"  # passed the origin check


# Tasks


def test_task_queue_lists_newest_first_with_a_status_filter(client: TestClient) -> None:
    tasks = client.get("/api/tasks").json()
    assert len(tasks) == 6
    assert [t["id"] for t in tasks] == sorted((t["id"] for t in tasks), reverse=True)
    assert {"from_name", "subject", "status"} <= tasks[0].keys()
    assert client.get("/api/tasks?status=done").json() == []
    assert len(client.get("/api/tasks?status=new").json()) == 6
    assert client.get("/api/tasks?status=bogus").status_code == 422


def test_task_detail_has_email_attachment_and_trace(
    client: TestClient, provider: FakeProvider
) -> None:
    pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["email"]["id"] == "msg-0001"
    assert detail["attachments"][0]["id"] == "att-0001"
    assert "content" not in detail["attachments"][0]
    (run,) = detail["runs"]
    assert run["provider"] == Provider.FAKE
    assert run["steps"][0]["kind"] == "model_call"
    assert run["steps"][1]["tool_name"] == "read_email"
    assert run["steps"][1]["arguments"] == {"email_id": "msg-0001"}
    assert detail["approvals"][0]["proposed"] == PAYMENT
    assert detail["events"][0]["to_status"] == "new"
    assert detail["running_now"] is False


def test_run_records_who_started_it(
    client: TestClient, provider: FakeProvider, db_path: Path
) -> None:
    pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    (event,) = query(db_path, "SELECT user_id FROM task_events WHERE to_status = 'running'")
    assert event["user_id"] == 2


def test_run_refuses_a_task_that_waits_for_an_approval(
    client: TestClient, provider: FakeProvider
) -> None:
    pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    response = client.post(f"/api/tasks/{TASK}/run")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "illegal_transition"


def test_run_resumes_a_running_task_left_by_a_restart(
    client: TestClient, provider: FakeProvider, db_path: Path
) -> None:
    conn = connect(db_path)
    start_run(conn, TASK, Provider.FAKE, None, "agent-v1")
    conn.close()
    provider.script = [reply(("finish_task", {"summary": "Done."}))]
    response = client.post(f"/api/tasks/{TASK}/run")
    assert response.status_code == 202
    assert client.get(f"/api/tasks/{TASK}").json()["status"] == "done"


def test_a_failed_run_can_run_again(client: TestClient, provider: FakeProvider) -> None:
    provider.script = []  # the fake provider fails: no reply left
    client.post(f"/api/tasks/{TASK}/run")
    assert client.get(f"/api/tasks/{TASK}").json()["status"] == "failed"
    provider.script = [reply(("finish_task", {"summary": "Done."}))]
    second = client.post(f"/api/tasks/{TASK}/run").json()
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "done"
    assert [r["id"] for r in detail["runs"]][-1] == second["run_id"]


def test_one_run_at_a_time_per_task(db_path: Path, provider: FakeProvider) -> None:
    app = create_app(
        Settings.model_validate({"CITEFLOW_PROVIDER": "fake", "CITEFLOW_DB_PATH": str(db_path)}),
        provider,
    )
    client = login(TestClient(app))
    app.state.runner.active.add(TASK)
    response = client.post(f"/api/tasks/{TASK}/run")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"


def test_close_a_stopped_task(client: TestClient, provider: FakeProvider) -> None:
    provider.script = [reply(("flag_for_person", {"reason_code": "OTHER", "note": "Odd."}))]
    client.post(f"/api/tasks/{TASK}/run")
    response = client.post(f"/api/tasks/{TASK}/close")
    assert response.status_code == 200
    assert response.json()["status"] == "closed"
    assert response.json()["stop_reason"] == "OTHER"
    assert client.post(f"/api/tasks/{TASK}/close").status_code == 409


# Approvals: the acceptance check


def test_approve_applies_the_proposal_and_resumes_the_run(
    client: TestClient, provider: FakeProvider, db_path: Path
) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    provider.script = [reply(("finish_task", {"summary": "Payment entry approved."}))]

    response = client.post(f"/api/approvals/{approval}", json={"decision": "approve"})

    assert response.status_code == 202
    assert response.json()["status"] == "approved"
    assert response.json()["decided_by"] == 2
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "done"
    assert detail["runs"][0]["outcome"] == "done"
    assert detail["payment_entries"][0]["amount_cents"] == 388000
    last = detail["runs"][0]["steps"][-1]
    assert last["tool_name"] == "finish_task"
    assert "approved" in str(provider.calls[-1][-1]["content"])


def test_edit_applies_the_edited_action_and_resumes_the_run(
    client: TestClient, provider: FakeProvider
) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    provider.script = [reply(("finish_task", {"summary": "Done."}))]
    edited = {**PAYMENT, "amount_cents": 380000}

    response = client.post(
        f"/api/approvals/{approval}", json={"decision": "edit", "edited": edited}
    )

    assert response.status_code == 202
    assert response.json()["final"] == edited
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "done"
    assert detail["payment_entries"][0]["amount_cents"] == 380000
    assert "380000" in str(provider.calls[-1][-1]["content"])


def test_reject_applies_nothing_and_resumes_the_run_with_the_reason(
    client: TestClient, provider: FakeProvider
) -> None:
    approval = pause_for(client, provider, ("draft_reply", DRAFT))
    provider.script = [reply(("flag_for_person", {"reason_code": "OTHER", "note": "Rejected."}))]

    response = client.post(
        f"/api/approvals/{approval}", json={"decision": "reject", "reason": "Wrong tone."}
    )

    assert response.status_code == 202
    assert response.json()["reason"] == "Wrong tone."
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "stopped"
    assert detail["reply_drafts"] == []
    assert "Wrong tone." in str(provider.calls[-1][-1]["content"])


def test_approve_a_draft_creates_the_draft_and_sends_nothing(
    client: TestClient, provider: FakeProvider
) -> None:
    approval = pause_for(client, provider, ("draft_reply", DRAFT))
    provider.script = [reply(("finish_task", {"summary": "Draft ready."}))]
    client.post(f"/api/approvals/{approval}", json={"decision": "approve"})
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["reply_drafts"][0]["subject"] == "Invoice"
    assert "sent_at" not in detail["reply_drafts"][0]


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "reject"},
        {"decision": "reject", "reason": "   "},
        {"decision": "edit"},
        {"decision": "approve", "edited": PAYMENT},
        {"decision": "maybe"},
    ],
)
def test_a_decision_with_the_wrong_fields_is_refused(
    client: TestClient, provider: FakeProvider, body: dict[str, Any]
) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    response = client.post(f"/api/approvals/{approval}", json=body)
    assert response.status_code == 422
    assert client.get(f"/api/tasks/{TASK}").json()["status"] == "awaiting_approval"


def test_an_invalid_edit_is_refused_and_changes_nothing(
    client: TestClient, provider: FakeProvider
) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    response = client.post(
        f"/api/approvals/{approval}",
        json={"decision": "edit", "edited": {**PAYMENT, "amount_cents": 12.5}},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_proposal"
    assert "12.5" not in response.text
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "awaiting_approval"
    assert detail["running_now"] is False


def test_an_approval_is_decided_once(client: TestClient, provider: FakeProvider) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    provider.script = [reply(("finish_task", {"summary": "Done."}))]
    client.post(f"/api/approvals/{approval}", json={"decision": "approve"})
    again = client.post(f"/api/approvals/{approval}", json={"decision": "approve"})
    assert again.status_code == 409
    assert client.post("/api/approvals/999", json={"decision": "approve"}).status_code == 404


# Exports


def approve_payment(client: TestClient, provider: FakeProvider) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    provider.script = [reply(("finish_task", {"summary": "Done."}))]
    client.post(f"/api/approvals/{approval}", json={"decision": "approve"})


def test_export_writes_queued_entries_once(client: TestClient, provider: FakeProvider) -> None:
    assert client.post("/api/exports").json()["error"]["code"] == "nothing_to_export"
    approve_payment(client, provider)

    response = client.post("/api/exports")

    assert response.status_code == 201
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="citeflow-export-1.csv"' in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0][:3] == ["entry_id", "task_id", "vendor_id"]
    assert rows[1][2] == "V09" and rows[1][4] == "LW2651" and rows[1][5] == "3880.00"
    assert response.text.endswith("\r\n")
    assert client.post("/api/exports").status_code == 409  # already exported
    (history,) = client.get("/api/exports").json()
    assert history["entry_count"] == 1 and history["total_cents"] == 388000
    assert history["created_by"] == 2
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["payment_entries"][0]["status"] == "exported"


def test_export_neutralizes_formulas_in_untrusted_text(
    client: TestClient, provider: FakeProvider, db_path: Path
) -> None:
    approve_payment(client, provider)
    conn = connect(db_path)
    conn.execute("UPDATE payment_entries SET invoice_number = '=HYPERLINK(\"x\")'")
    conn.close()
    rows = list(csv.reader(io.StringIO(client.post("/api/exports").text)))
    assert rows[1][4] == '\'=HYPERLINK("x")'


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+1", "'+1"),
        ("-1", "'-1"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("  =1", "'  =1"),
        ("\t=1", "'\t=1"),
        ("LW2651", "LW2651"),
        ("a\x00b\x1bc", "abc"),
    ],
)
def test_neutralize(value: str, expected: str) -> None:
    assert neutralize(value) == expected


def test_amount_is_exact_from_cents() -> None:
    assert [amount(c) for c in (0, 5, 157670, -250)] == ["0.00", "0.05", "1576.70", "-2.50"]


# Metrics and demo reset


def test_metrics_count_tasks_decisions_runs_and_spend(
    client: TestClient, provider: FakeProvider
) -> None:
    approve_payment(client, provider)
    metrics = client.get("/api/metrics").json()
    assert metrics["tasks_by_status"] == {"done": 1, "new": 5}
    assert metrics["decisions_by_status"] == {"approved": 1}
    assert metrics["pending_approvals"] == 0
    assert metrics["runs_by_outcome"] == {"done": 1}
    assert metrics["average_run_active_ms"] >= 0
    assert metrics["hosted_spend_usd_total"] == "0.0000"
    assert metrics["payment_entries_by_status"] == {"queued": 1}
    assert metrics["exports"] == 0


def test_demo_reset_is_admin_only_and_keeps_users_and_hosted_spend(
    client: TestClient, provider: FakeProvider, db_path: Path
) -> None:
    approve_payment(client, provider)
    conn = connect(db_path)
    conn.execute("UPDATE runs SET provider = 'anthropic', model = 'claude-haiku-5-5'")
    conn.execute("UPDATE steps SET cost_microusd = 1000")
    spent = conn.execute("SELECT SUM(cost_microusd) FROM steps").fetchone()[0]
    conn.close()

    forbidden = client.post("/api/demo/reset")
    assert forbidden.status_code == 403
    admin = login(make_client(db_path, provider), "admin1")
    response = admin.post("/api/demo/reset")

    assert response.status_code == 200
    assert response.json() == {"tasks": 6}
    assert query(db_path, "SELECT COUNT(*) FROM runs")[0][0] == 0
    assert query(db_path, "SELECT COUNT(*) FROM payment_entries")[0][0] == 0
    assert query(db_path, "SELECT COUNT(*) FROM users")[0][0] == 2
    assert query(db_path, "SELECT SUM(cost_microusd) FROM spend_archive")[0][0] == spent
    assert admin.get("/api/metrics").json()["hosted_spend_usd_total"] == f"{spent / 1e6:.4f}"
    assert {t["status"] for t in admin.get("/api/tasks").json()} == {"new"}


def test_the_api_migrates_a_new_database_at_start(tmp_path: Path) -> None:
    path = tmp_path / "new" / "citeflow.db"
    with make_client(path) as client:
        assert client.get("/api/status").json()["database"] == "ok"
    assert query(path, "SELECT COUNT(*) FROM schema_migrations")[0][0] == 3


def test_a_changed_provider_is_refused_before_the_decision(
    client: TestClient, provider: FakeProvider, db_path: Path
) -> None:
    approval = pause_for(client, provider, ("propose_payment_entry", PAYMENT))
    conn = connect(db_path)
    conn.execute("UPDATE runs SET provider = 'ollama', model = 'qwen3:8b'")
    conn.close()
    response = client.post(f"/api/approvals/{approval}", json={"decision": "approve"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "provider_changed"
    detail = client.get(f"/api/tasks/{TASK}").json()
    assert detail["status"] == "awaiting_approval"
    assert detail["approvals"][0]["status"] == "pending"
    assert detail["running_now"] is False


def test_a_changed_provider_is_refused_on_resume(client: TestClient, db_path: Path) -> None:
    conn = connect(db_path)
    start_run(conn, TASK, Provider.OLLAMA, "qwen3:8b", "agent-v1")
    conn.close()
    response = client.post(f"/api/tasks/{TASK}/run")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "provider_changed"


def test_no_run_starts_during_a_demo_reset(db_path: Path, provider: FakeProvider) -> None:
    client = make_client(db_path, provider)
    login(client, "admin1")
    runner = client.app.state.runner  # type: ignore[attr-defined]
    runner.claim_all()
    response = client.post(f"/api/tasks/{TASK}/run")
    assert response.status_code == 409
    runner.release(0)
    runner.claim(TASK)
    assert client.post("/api/demo/reset").status_code == 409


# Evidence from code and the invoice download


def task_by_email(client: TestClient, email_id: str) -> dict[str, Any]:
    task = next(t for t in client.get("/api/tasks").json() if t["email_id"] == email_id)
    return dict(client.get(f"/api/tasks/{task['id']}").json())


def test_evidence_of_a_clean_invoice_is_computed_without_a_run(client: TestClient) -> None:
    evidence = task_by_email(client, "msg-0001")["evidence"]
    assert evidence["invoice"]["number"] == "LW2651"
    assert evidence["invoice"]["total_cents"] == 388000
    assert evidence["vendor"]["vendor_id"] == "V09"
    assert evidence["purchase_order"]["po_number"] == "PO-3117"
    assert evidence["findings"] == []
    assert evidence["not_checked"] == []


def test_evidence_names_the_checks_that_could_not_run(client: TestClient) -> None:
    missing = task_by_email(client, "msg-0002")["evidence"]
    assert missing["purchase_order"] is None
    assert any("names no purchase order" in n for n in missing["not_checked"])
    unknown = task_by_email(client, "msg-0006")["evidence"]
    assert unknown["vendor"] is None
    assert any("No vendor on file" in n for n in unknown["not_checked"])


@pytest.mark.parametrize(
    ("email_id", "code"),
    [
        ("msg-0003", "DUPLICATE_SUSPECT"),
        ("msg-0004", "BANK_DETAILS_CHANGED"),
        ("msg-0005", "SUSPICIOUS_TEXT"),
    ],
)
def test_evidence_shows_findings_from_code(client: TestClient, email_id: str, code: str) -> None:
    codes = [f["code"] for f in task_by_email(client, email_id)["evidence"]["findings"]]
    assert code in codes


def test_only_the_demo_injection_has_suspicious_text(client: TestClient) -> None:
    flagged = {
        t["email_id"]: f["found"]
        for t in client.get("/api/tasks").json()
        for f in task_by_email(client, t["email_id"])["evidence"]["findings"]
        if f["code"] == "SUSPICIOUS_TEXT"
    }
    assert flagged == {"msg-0005": "email"}


def test_evidence_says_when_two_vendors_share_the_domain(client: TestClient, db_path: Path) -> None:
    conn = connect(db_path)
    email = conn.execute("SELECT email FROM vendors WHERE id = 'V09'").fetchone()[0]
    with conn:
        conn.execute("UPDATE vendors SET email = ? WHERE id = 'V01'", (email,))
    notes = task_by_email(client, "msg-0001")["evidence"]["not_checked"]
    assert any("More than one vendor" in n for n in notes)


def test_the_invoice_pdf_is_a_download_with_a_fixed_name(client: TestClient) -> None:
    response = client.get("/api/attachments/att-0001")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="invoice.pdf"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.content.startswith(b"%PDF")
    assert client.get("/api/attachments/att-9999").status_code == 404
