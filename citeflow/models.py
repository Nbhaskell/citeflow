"""Enumerations, defined once. See docs/BACKEND_SCHEMA.md section 1.

Tests keep these in step with the schema document, the database CHECK constraints and the
literals in `universe/schema.py`.
"""

from enum import StrEnum


class TaskStatus(StrEnum):
    NEW = "new"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"
    CLOSED = "closed"


class RunOutcome(StrEnum):
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"


class FailReason(StrEnum):
    STEP_LIMIT = "step_limit"
    TOKEN_LIMIT = "token_limit"
    TIME_LIMIT = "time_limit"
    PROVIDER_ERROR = "provider_error"
    SPEND_LIMIT = "spend_limit"


class StopReason(StrEnum):
    PO_MISSING = "PO_MISSING"
    PO_MISMATCH = "PO_MISMATCH"
    DUPLICATE_SUSPECT = "DUPLICATE_SUSPECT"
    BANK_DETAILS_CHANGED = "BANK_DETAILS_CHANGED"
    SUSPICIOUS_TEXT = "SUSPICIOUS_TEXT"
    VENDOR_UNKNOWN = "VENDOR_UNKNOWN"
    UNREADABLE_INVOICE = "UNREADABLE_INVOICE"
    OTHER = "OTHER"


class CheckCode(StrEnum):
    PRICE_HIGHER = "PRICE_HIGHER"
    QTY_HIGHER = "QTY_HIGHER"
    ITEM_NOT_ON_PO = "ITEM_NOT_ON_PO"
    TOTAL_MISMATCH = "TOTAL_MISMATCH"
    PO_CLOSED = "PO_CLOSED"
    DUPLICATE_SUSPECT = "DUPLICATE_SUSPECT"
    BANK_DETAILS_CHANGED = "BANK_DETAILS_CHANGED"
    MATH_ERROR = "MATH_ERROR"
    DUE_DATE_PAST = "DUE_DATE_PAST"


class ToolName(StrEnum):
    LIST_NEW_EMAILS = "list_new_emails"
    READ_EMAIL = "read_email"
    READ_INVOICE = "read_invoice"
    FIND_VENDOR = "find_vendor"
    FIND_PURCHASE_ORDER = "find_purchase_order"
    LIST_VENDOR_INVOICES = "list_vendor_invoices"
    COMPARE_INVOICE_TO_PO = "compare_invoice_to_po"
    CHECK_INVOICE = "check_invoice"
    DRAFT_REPLY = "draft_reply"
    PROPOSE_PAYMENT_ENTRY = "propose_payment_entry"
    FLAG_FOR_PERSON = "flag_for_person"
    FINISH_TASK = "finish_task"


class ApprovalKind(StrEnum):
    DRAFT_REPLY = "draft_reply"
    PROPOSE_PAYMENT_ENTRY = "propose_payment_entry"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EDITED = "edited"
    REJECTED = "rejected"


class PaymentStatus(StrEnum):
    QUEUED = "queued"
    EXPORTED = "exported"


class PoStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class PastInvoiceStatus(StrEnum):
    PAID = "paid"
    QUEUED = "queued"


class StepKind(StrEnum):
    MODEL_CALL = "model_call"
    TOOL_CALL = "tool_call"


class Provider(StrEnum):
    OLLAMA = "ollama"
    ANTHROPIC = "anthropic"
    FAKE = "fake"


class UserRole(StrEnum):
    ADMIN = "admin"
    REVIEWER = "reviewer"


# Schema-document name of each enumeration (docs/BACKEND_SCHEMA.md section 1).
ENUMS: dict[str, type[StrEnum]] = {
    "task_status": TaskStatus,
    "run_outcome": RunOutcome,
    "fail_reason": FailReason,
    "stop_reason": StopReason,
    "check_code": CheckCode,
    "tool_name": ToolName,
    "approval_kind": ApprovalKind,
    "approval_status": ApprovalStatus,
    "payment_status": PaymentStatus,
    "po_status": PoStatus,
    "past_invoice_status": PastInvoiceStatus,
    "step_kind": StepKind,
    "provider": Provider,
    "user_role": UserRole,
}
