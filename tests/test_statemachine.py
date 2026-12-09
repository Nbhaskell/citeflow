"""State machines: exactly the transitions in the schema document, nothing else."""

import itertools
import re
from enum import StrEnum
from pathlib import Path

import pytest

from citeflow import statemachine as sm
from citeflow.models import ApprovalStatus as A
from citeflow.models import PaymentStatus as P
from citeflow.models import StopReason
from citeflow.models import TaskStatus as T

SCHEMA_DOC = Path(__file__).resolve().parents[1] / "docs" / "BACKEND_SCHEMA.md"


def documented[E: StrEnum](heading: str, enum: type[E]) -> set[tuple[E, E]]:
    text = SCHEMA_DOC.read_text(encoding="utf-8")
    section = text.split("## 4. State machine", 1)[1].split("## 5.", 1)[0]
    part = section.split(f"### {heading}", 1)[1].split("###", 1)[0]
    edges: set[tuple[E, E]] = set()
    for row in re.finditer(r"^\| (`\w+`) \| (`\w+`) \| [^|]+ \|$", part, re.M):
        edges.add((enum(row.group(1).strip("`")), enum(row.group(2).strip("`"))))
    return edges


def test_task_edges_are_the_documented_ones() -> None:
    assert documented("Task", T) == sm.TASK_EDGES
    assert len(sm.TASK_EDGES) == 9


def test_approval_and_payment_edges_are_the_documented_ones() -> None:
    assert documented("Approval", A) == sm.APPROVAL_EDGES
    assert documented("Payment entry", P) == sm.PAYMENT_EDGES


@pytest.mark.parametrize(("source", "target"), list(itertools.product(T, T)))
def test_every_task_pair_is_allowed_or_refused(source: T, target: T) -> None:
    reason = StopReason.OTHER if target is T.STOPPED else None
    if (source, target) in sm.TASK_EDGES:
        sm.check_task(source, target, stop_reason=reason)
    else:
        with pytest.raises(sm.IllegalTransition):
            sm.check_task(source, target, stop_reason=reason)


def test_done_and_closed_are_final_and_stopped_only_closes() -> None:
    assert not [t for s, t in sm.TASK_EDGES if s in (T.DONE, T.CLOSED)]
    assert {t for s, t in sm.TASK_EDGES if s is T.STOPPED} == {T.CLOSED}
    assert {t for s, t in sm.TASK_EDGES if s is T.FAILED} == {T.RUNNING, T.CLOSED}


def test_a_stop_needs_a_reason_and_only_a_stop_takes_one() -> None:
    with pytest.raises(sm.IllegalTransition, match="stop reason"):
        sm.check_task(T.RUNNING, T.STOPPED)
    with pytest.raises(sm.IllegalTransition, match="stop reason"):
        sm.check_task(T.RUNNING, T.DONE, stop_reason=StopReason.OTHER)


@pytest.mark.parametrize(("source", "target"), list(itertools.product(A, A)))
def test_every_approval_pair_is_allowed_or_refused(source: A, target: A) -> None:
    extra = {"reason": "too high", "edited": target is A.EDITED}
    if (source, target) in sm.APPROVAL_EDGES:
        sm.check_approval(source, target, **extra)  # type: ignore[arg-type]
    else:
        with pytest.raises(sm.IllegalTransition):
            sm.check_approval(source, target, **extra)  # type: ignore[arg-type]


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_a_rejection_needs_a_reason(reason: str | None) -> None:
    with pytest.raises(sm.IllegalTransition, match="reason"):
        sm.check_approval(A.PENDING, A.REJECTED, reason=reason)


def test_edited_actions_come_only_with_an_edit() -> None:
    with pytest.raises(sm.IllegalTransition):
        sm.check_approval(A.PENDING, A.EDITED)
    with pytest.raises(sm.IllegalTransition):
        sm.check_approval(A.PENDING, A.APPROVED, edited=True)


@pytest.mark.parametrize(("source", "target"), [(P.EXPORTED, P.EXPORTED), (P.EXPORTED, P.QUEUED)])
def test_an_exported_payment_entry_is_final(source: P, target: P) -> None:
    with pytest.raises(sm.IllegalTransition):
        sm.check_payment(source, target)
