"""Hosted model cost and spend so far, in integer micro-dollars (docs/BACKEND_SCHEMA.md section 1).

Spend is the sum of `steps.cost_microusd` of hosted runs, plus `spend_archive`, which keeps the
spend of runs that a demo reset deleted.
"""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from citeflow.models import Provider

MICRO = 1_000_000


@dataclass(frozen=True)
class Price:
    """Micro-dollars per million tokens (equal to USD per token)."""

    input: int
    output: int
    cache_read: int

    @property
    def cache_write(self) -> int:
        return self.input * 5 // 4  # 5-minute cache writes cost 1.25 times input


# Anthropic list prices on 2026-12-09, USD per million tokens. A model that is not here is
# refused, because its spend could not be limited.
# shortcut: Haiku 5.5 costs more above 100K input tokens; a run's calls stay far below that.
PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(input=4_000_000, output=20_000_000, cache_read=200_000),
    "claude-sonnet-5-5": Price(input=2_000_000, output=10_000_000, cache_read=100_000),
    "claude-haiku-5-5": Price(input=100_000, output=500_000, cache_read=100_000),
}


def cost_microusd(
    price: Price,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_read: int = 0,
    cache_write: int = 0,
) -> int:
    """Rounded up, so the recorded spend is never below the real one."""
    total = (
        input_tokens * price.input
        + output_tokens * price.output
        + cache_read * price.cache_read
        + cache_write * price.cache_write
    )
    return -(-total // MICRO)


def usd_to_microusd(usd: Decimal) -> int:
    return int(usd * MICRO)


def spent_microusd(conn: sqlite3.Connection, since: str | None = None) -> int:
    """Hosted spend in total, or from `since` (an ISO time) on. Archived spend counts from the
    start of its day."""
    row = conn.execute(
        "SELECT (SELECT COALESCE(SUM(s.cost_microusd), 0) FROM steps s"
        " JOIN runs r ON r.id = s.run_id WHERE r.provider = ? AND (? IS NULL OR s.started_at >= ?))"
        " + (SELECT COALESCE(SUM(cost_microusd), 0) FROM spend_archive"
        " WHERE ? IS NULL OR day >= substr(?, 1, 10))",
        (Provider.ANTHROPIC, since, since, since, since),
    ).fetchone()
    return int(row[0])


def archive_spend(conn: sqlite3.Connection) -> None:
    """Add the hosted spend of every run to `spend_archive`, by day, before the runs are
    deleted. Call inside the transaction that deletes them."""
    conn.execute(
        "INSERT INTO spend_archive (day, cost_microusd)"
        " SELECT substr(s.started_at, 1, 10), SUM(s.cost_microusd) FROM steps s"
        " JOIN runs r ON r.id = s.run_id WHERE r.provider = ? GROUP BY 1"
        " ON CONFLICT (day) DO UPDATE SET cost_microusd = cost_microusd + excluded.cost_microusd",
        (Provider.ANTHROPIC,),
    )
