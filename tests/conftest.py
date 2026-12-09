import sqlite3
from collections.abc import Iterator

import pytest

from citeflow.db import connect, migrate


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    """A migrated, empty in-memory database."""
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()
