"""What a check returns: one finding per problem, with a code from docs/BACKEND_SCHEMA.md."""

from dataclasses import dataclass

from citeflow.models import CheckCode


@dataclass(frozen=True)
class Finding:
    code: CheckCode
    line: int | None = None  # 1-based invoice line, when the finding is about one line
    found: int | str | None = None  # the invoice's value (money in cents)
    expected: int | str | None = None  # the value on file (money in cents)
