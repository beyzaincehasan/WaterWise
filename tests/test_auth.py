"""Giriş sistemi ve rol bazlı erişim testleri."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import settings
from backend.app.database import Base, get_db
from backend.app.models import Alert, Apartment, User
from backend.app.routers import alerts, anomalies, apartments, auth, scanner
from backend.app.services.auth_service import (
    create_access_token,
    decode_access_token,
    ensure_default_users,
    hash_password,
    verify_password,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CREDENTIALS_FILE", tmp_path / "sifreler.txt")
    monkeypatch.setattr(settings, "AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "admin123")

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    db.add_all([Apartment(id="APT_001", cluster_name="CL_A"), Apartment(id="APT_002", cluster_name="CL_A")])
    db.add_all([
        Alert(apartment_id="APT_001", risk_level="high", status="notified", response_token="tok-apt-001-xx"),
        Alert(apartment_id="APT_002", risk_level="high", status="notified", response_token="tok-apt-002-xx"),
    ])
    db.commit()
    created = dict(ensure_default_users(db))

    app = FastAPI()
    for r in (auth.router, apartments.router, anomalies.router, alerts.router,
              alerts.service_requests_router, scanner.router):
        app.include_router(r, prefix="/api/v1")

    def _get_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    yield TestClient(app), created, db
    db.close()


def _login(client, username, password):
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_password_hash_and_token_roundtrip(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_SECRET_KEY", "test-secret")
    h = hash_password("gizli")
    assert "gizli" not in h
    assert verify_password("gizli", h) and not verify_password("yanlis", h)

    token, _ = create_access_token(User(id=7, username="x", role="resident"))
    assert decode_access_token(token)["uid"] == 7
    assert decode_access_token(token[:-2] + "aa") is None


def test_default_users_created_once_and_written_to_file(env):
    _, created, db = env
    assert set(created) == {"admin", "APT_001", "APT_002"}
    assert created["admin"] == "admin123"
    assert ensure_default_users(db) == []  # ikinci çağrıda yeni hesap yok
    text = settings.CREDENTIALS_FILE.read_text(encoding="utf-8")
    assert created["APT_001"] in text
    stored = db.query(User).filter(User.username == "APT_001").one()
    assert stored.password_hash != created["APT_001"]


def test_login_rejects_bad_password_and_requires_token(env):
    client, created, _ = env
    bad = client.post("/api/v1/auth/login", json={"username": "APT_001", "password": "yanlis"})
    assert bad.status_code == 401
    assert client.get("/api/v1/apartments").status_code == 401
    # Daire adı büyük/küçük harf duyarsız
    _login(client, "apt_001", created["APT_001"])


def test_resident_sees_only_own_apartment(env):
    client, created, _ = env
    h = _login(client, "APT_001", created["APT_001"])

    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me == {"username": "APT_001", "role": "resident", "apartment_id": "APT_001"}

    assert [a["id"] for a in client.get("/api/v1/apartments", headers=h).json()] == ["APT_001"]
    assert client.get("/api/v1/apartments/APT_002", headers=h).status_code == 403

    alerts_list = client.get("/api/v1/alerts", headers=h).json()
    assert {a["apartment_id"] for a in alerts_list} == {"APT_001"}
    assert client.get("/api/v1/alerts?apartment_id=APT_002", headers=h).status_code == 403
    other_id = next(a for a in client.get("/api/v1/alerts", headers=_login(client, "admin", "admin123")).json()
                    if a["apartment_id"] == "APT_002")["id"]
    assert client.get(f"/api/v1/alerts/{other_id}", headers=h).status_code == 403


def test_admin_only_endpoints_blocked_for_resident(env):
    client, created, _ = env
    h = _login(client, "APT_001", created["APT_001"])
    assert client.get("/api/v1/auth/users", headers=h).status_code == 403
    assert client.get("/api/v1/scanner/status", headers=h).status_code == 403
    assert client.patch("/api/v1/service-requests/1", json={"status": "done"}, headers=h).status_code == 403
    assert client.post("/api/v1/alerts/test-trigger?apartment_id=APT_001", headers=h).status_code == 403
    assert client.post(
        "/api/v1/anomalies/simulate-demo", json={"apartment_id": "APT_001"}, headers=h
    ).status_code == 403


def test_admin_sees_everything(env):
    client, _, _ = env
    h = _login(client, "admin", "admin123")
    assert {a["id"] for a in client.get("/api/v1/apartments", headers=h).json()} == {"APT_001", "APT_002"}
    assert {a["apartment_id"] for a in client.get("/api/v1/alerts", headers=h).json()} == {"APT_001", "APT_002"}
    users = client.get("/api/v1/auth/users", headers=h).json()
    assert len(users) == 3


def test_change_password(env):
    client, created, _ = env
    h = _login(client, "APT_002", created["APT_002"])
    res = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": created["APT_002"], "new_password": "yeni-sifre"},
        headers=h,
    )
    assert res.status_code == 200
    _login(client, "APT_002", "yeni-sifre")
