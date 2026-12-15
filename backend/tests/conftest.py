from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.database import get_db_session
from app.main import app as fastapi_app


@pytest.fixture(scope="function")
def test_session_factory() -> Generator[sessionmaker[Session], None, None]:
    """Create an isolated in-memory SQLAlchemy database for each test."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture(scope="function")
def api_client(test_session_factory: sessionmaker[Session]) -> Generator[TestClient, None, None]:
    """Return a TestClient using an isolated SQLAlchemy session dependency."""

    def override_db_session() -> Generator[Session, None, None]:
        with test_session_factory() as session:
            yield session

    fastapi_app.dependency_overrides[get_db_session] = override_db_session
    try:
        with TestClient(fastapi_app) as client:
            yield client
    finally:
        fastapi_app.dependency_overrides.pop(get_db_session, None)
