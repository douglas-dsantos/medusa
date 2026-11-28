from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from medusa.api.main import app
from medusa.database import Base, get_session
from medusa.domain.models import UserAccount
from medusa.security import hash_password


def test_login_issues_bearer_token_and_active_user_is_authorized(monkeypatch):
    monkeypatch.setenv("MEDUSA_JWT_SECRET_KEY", "test-secret-" + "x" * 48)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as session:
        session.add(UserAccount(
            username="auth-test",
            password_hash=hash_password("Correct-Horse-Battery-123!"),
            role="viewer",
            is_active=True,
        ))
        session.commit()

    def override_session():
        with TestingSessionLocal() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        with TestClient(app) as client:
            no_auth = client.get("/domains")
            assert no_auth.status_code == 401
            login = client.post("/auth/token", json={
                "username": "auth-test",
                "password": "Correct-Horse-Battery-123!",
            })
            assert login.status_code == 200, login.text
            token = login.json()["access_token"]
            auth_headers = {"Authorization": f"Bearer {token}"}
            who = client.get("/auth/me", headers=auth_headers)
            assert who.status_code == 200
            assert who.json() == {"username": "auth-test", "role": "viewer"}
            allowed = client.get("/domains", headers=auth_headers)
            assert allowed.status_code == 200
            denied = client.post("/datasets", headers={"Authorization": f"Bearer {token}"}, json={
                "dataset_id": "DATASET-ROLE-001",
                "name": "Viewer cannot write",
                "version": "1",
                "source_type": "synthetic",
            })
            assert denied.status_code == 403
            bad_login = client.post("/auth/token", json={"username": "auth-test", "password": "wrong"})
            assert bad_login.status_code == 401
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()
