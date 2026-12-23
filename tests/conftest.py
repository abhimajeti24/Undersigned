import os
from pathlib import Path
from uuid import uuid4

import pytest

ENV = Path.home() / ".config" / "contract-agent" / "test.env"


@pytest.fixture(scope="session")
def database():
    """A migrated database reached as the app's own limited role. Skipped when none is set up."""
    if ENV.exists() and "TEST_DATABASE_URL" not in os.environ:
        for line in ENV.read_text().splitlines():
            key, _, value = line.partition("=")
            os.environ.setdefault(key, value)
    if "TEST_DATABASE_URL" not in os.environ:
        pytest.skip("needs TEST_DATABASE_URL, see README")
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

    from contracts import db

    db.pool.cache_clear()
    yield db
    db.pool().close()
    db.pool.cache_clear()


@pytest.fixture
def user(database):
    """A fresh account, removed afterwards with everything it owns."""
    made = []

    def make():
        name = f"test-{uuid4()}"
        database.ensure_user(name)
        made.append(name)
        return name

    yield make
    for name in made:
        database.delete_user(name)
