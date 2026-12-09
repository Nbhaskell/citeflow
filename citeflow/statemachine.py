"""Task, approval and payment entry state machines. See docs/BACKEND_SCHEMA.md section 4.

Pure rules, no database: which status can follow which, and what a transition must carry.
The repository applies these rules and keeps the database in step.
"""

from citeflow.models import ApprovalStatus as A
from citeflow.models import PaymentStatus as P
from citeflow.models import StopReason
from citeflow.models import TaskStatus as T

TASK_EDGES: frozenset[tuple[T, T]] = frozenset(
    {
        (T.NEW, T.RUNNING),
        (T.RUNNING, T.AWAITING_APPROVAL),
        (T.AWAITING_APPROVAL, T.RUNNING),
        (T.RUNNING, T.DONE),
        (T.RUNNING, T.STOPPED),
        (T.RUNNING, T.FAILED),
        (T.FAILED, T.RUNNING),
        (T.STOPPED, T.CLOSED),
        (T.FAILED, T.CLOSED),
    }
)
APPROVAL_EDGES: frozenset[tuple[A, A]] = frozenset(
    {(A.PENDING, A.APPROVED), (A.PENDING, A.EDITED), (A.PENDING, A.REJECTED)}
)
PAYMENT_EDGES: frozenset[tuple[P, P]] = frozenset({(P.QUEUED, P.EXPORTED)})


class IllegalTransition(Exception):
    """A status change the state machine does not allow."""


def check_task(source: T, target: T, *, stop_reason: StopReason | None = None) -> None:
    """Raise IllegalTransition unless `source` to `target` is allowed with this stop reason."""
    if (source, target) not in TASK_EDGES:
        raise IllegalTransition(f"A task cannot go from {source.value} to {target.value}.")
    if (target is T.STOPPED) != (stop_reason is not None):
        raise IllegalTransition("A stop reason is required exactly when a task stops.")


def check_approval(
    source: A, target: A, *, reason: str | None = None, edited: bool = False
) -> None:
    """Raise IllegalTransition unless the decision is allowed: a reject needs a reason, an edit
    needs the edited action."""
    if (source, target) not in APPROVAL_EDGES:
        raise IllegalTransition(f"An approval cannot go from {source.value} to {target.value}.")
    if target is A.REJECTED and not (reason and reason.strip()):
        raise IllegalTransition("A rejection needs a reason.")
    if (target is A.EDITED) != edited:
        raise IllegalTransition("Edited actions are allowed exactly when the decision is edited.")


def check_payment(source: P, target: P) -> None:
    if (source, target) not in PAYMENT_EDGES:
        raise IllegalTransition(f"A payment entry cannot go from {source.value} to {target.value}.")
