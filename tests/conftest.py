from collections.abc import Generator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from medusa.api.main import app
from medusa.database import Base, get_session
from medusa.domain.services import seed_domains
from medusa.domain.research_services import seed_mechanisms, seed_core_sources
from medusa.security import Actor, get_current_actor


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as session:
        seed_domains(session)
        seed_mechanisms(session)
        seed_core_sources(session)

    def override_get_session():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_current_actor] = lambda: Actor("test-researcher", "researcher")
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        # TestClient fixtures share a StaticPool SQLite connection. Disable FK
        # enforcement only for teardown so SQLAlchemy can drop dependent tables.
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def synthetic_setup(client: TestClient) -> TestClient:
    resp = client.post("/datasets", json={
        "dataset_id": "DATASET-SYN-001",
        "name": "Synthetic validation cohort",
        "version": "1.0",
        "source_type": "synthetic",
        "access_status": "approved"
    })
    assert resp.status_code == 201, resp.text

    resp = client.post("/subjects", json={
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001"
    })
    assert resp.status_code == 201, resp.text

    resp = client.post("/methods", json={
        "method_id": "METHOD-SYN-001",
        "name": "Synthetic value generator",
        "method_type": "synthetic",
        "description": "Generated data used only to test software contracts."
    })
    assert resp.status_code == 201, resp.text

    resp = client.post("/variables", json={
        "variable_code": "SYNTHETIC_FEATURE_01",
        "domain_id": "DOM-002",
        "display_name": "Synthetic feature 01",
        "canonical_unit": "arbitrary_unit",
        "allowed_units": ["arbitrary_unit"],
        "context_of_use": "Software contract testing only",
        "is_demo_only": True
    })
    assert resp.status_code == 201, resp.text
    return client

@pytest.fixture()
def validation_setup(synthetic_setup):
    model = synthetic_setup.post("/model-versions", json={
        "model_version_id": "MODEL-VALIDATION-001",
        "model_name": "Synthetic validation baseline",
        "version": "0.1.0",
        "purpose": "Test validation protocol and metrics on synthetic data only",
        "validation_status": "experimental",
        "code_digest": "a" * 64,
        "training_dataset_id": "DATASET-SYN-001",
    })
    assert model.status_code == 201, model.text
    return synthetic_setup
