"""Uyarı (Alert), Bildirim (Notification) ve Teknik Ekip Eskalasyon testleri."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config import settings
from backend.app.database import Base
from backend.app.models import Alert, Apartment, Notification, ServiceRequest, User
from backend.app.routers.alerts import (
    get_alert_detail,
    get_respond_info,
    list_alerts,
    list_service_requests,
    submit_respond,
    trigger_test_alert,
    update_service_request,
)
from backend.app.schemas import RespondRequest, ServiceRequestUpdate
from backend.app.services.alert_service import (
    calculate_risk_level,
    create_or_merge_alert,
    process_alert_timeouts,
    respond_to_alert,
)
from backend.app.services.notification_service import (
    MockSmsProvider,
    NotificationService,
    SmtpEmailProvider,
)


ADMIN = User(id=1, username="admin", password_hash="", role="admin")


@pytest.fixture
def db_session():
    """Her test için izole bellek içi SQLite oturumu oluşturur."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    db.add(
        Apartment(
            id="APT_011",
            cluster_name="CL_D",
            has_profile=True,
            email="apt011@example.com",
            phone="+905551112233",
        )
    )
    db.add(
        Apartment(
            id="APT_012",
            cluster_name="CL_D",
            has_profile=True,
            email=None,
            phone=None,
        )
    )
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _sample_anomaly(
    apartment_id: str = "APT_011",
    score: float = 0.75,
    consumption: float = 80.0,
    normal: float = 20.0,
) -> dict:
    return {
        "apartment_id": apartment_id,
        "timestamp": "2023-01-31T02:00:00Z",
        "timestamp_local": "2023-01-31 03:00:00+01:00",
        "consumption_liters": consumption,
        "normal_consumption_liters": normal,
        "anomaly_score": score,
        "status": "Anormal" if score >= 0.65 else "Şüpheli",
        "message": "Gece olağandışı su akışı tespit edildi.",
    }


def test_calculate_risk_level():
    assert calculate_risk_level(0.50, 22.0, 20.0) == "low"
    assert calculate_risk_level(0.62, 22.0, 20.0) == "medium"
    assert calculate_risk_level(0.50, 32.0, 20.0) == "medium"  # ratio 1.6 >= 1.5
    assert calculate_risk_level(0.72, 22.0, 20.0) == "high"
    assert calculate_risk_level(0.55, 60.0, 20.0) == "high"    # ratio 3.0 >= 2.5


def test_notification_only_for_medium_and_high_with_mock_providers(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    notifier = NotificationService(
        email_provider=SmtpEmailProvider(),
        sms_provider=MockSmsProvider(),
    )

    low_alert = create_or_merge_alert(
        db_session,
        _sample_anomaly(apartment_id="APT_012", score=0.52, consumption=21.0, normal=20.0),
        notifier=notifier,
    )
    assert low_alert.risk_level == "low"
    assert low_alert.status == "open"
    assert low_alert.notified_at is None
    assert db_session.query(Notification).filter_by(alert_id=low_alert.id).count() == 0

    high_alert = create_or_merge_alert(
        db_session,
        _sample_anomaly(apartment_id="APT_011", score=0.78, consumption=90.0, normal=20.0),
        fixture="Shower",
        room_type="Bathroom",
        notifier=notifier,
    )
    assert high_alert.risk_level == "high"
    assert high_alert.status == "notified"
    assert high_alert.notified_at is not None

    notifs = db_session.query(Notification).filter_by(alert_id=high_alert.id).all()
    assert len(notifs) == 2
    channels = {n.channel for n in notifs}
    assert channels == {"email", "sms"}
    assert all(n.status == "mock" for n in notifs)
    assert f"/respond/{high_alert.response_token}" in notifs[0].message
    assert "APT_011" in notifs[0].message
    assert "Shower" in notifs[0].message


def test_alert_deduplication_prevents_spam(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    notifier = NotificationService()
    t0 = datetime(2026, 12, 3, 10, 0, 0)

    a1 = create_or_merge_alert(db_session, _sample_anomaly(score=0.63, consumption=35.0), notifier=notifier, now=t0)
    a2 = create_or_merge_alert(
        db_session,
        _sample_anomaly(score=0.76, consumption=85.0),
        notifier=notifier,
        now=t0 + timedelta(minutes=20),
    )

    assert a1.id == a2.id
    assert a2.risk_level == "high"
    # İlk bildirim dışında spam gönderilmedi
    assert db_session.query(Notification).filter_by(alert_id=a1.id).count() == 2


def test_respond_actions_and_token_reuse_error(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    notifier = NotificationService()

    # 1) no_issue -> resolved_false_alarm
    a1 = create_or_merge_alert(db_session, _sample_anomaly(apartment_id="APT_011"), notifier=notifier)
    info = get_respond_info(token=a1.response_token, db=db_session)
    assert info.already_responded is False

    res1 = submit_respond(RespondRequest(action="no_issue"), token=a1.response_token, db=db_session)
    assert res1.status == "resolved_false_alarm"
    assert res1.service_request is None

    # Aynı token tekrar kullanılırsa 409 Conflict
    with pytest.raises(HTTPException) as exc_info:
        respond_to_alert(db_session, a1.response_token, "resolved")
    assert exc_info.value.status_code == 409

    # 2) resolved -> resolved_by_user
    a2 = create_or_merge_alert(db_session, _sample_anomaly(apartment_id="APT_012"), notifier=notifier)
    res2 = submit_respond(RespondRequest(action="resolved", note="Musluğu kapattım"), token=a2.response_token, db=db_session)
    assert res2.status == "resolved_by_user"
    assert res2.service_request is None

    # 3) need_technician -> escalated + ServiceRequest
    a3 = create_or_merge_alert(
        db_session,
        _sample_anomaly(apartment_id="APT_011"),
        notifier=notifier,
        now=datetime.utcnow() + timedelta(hours=2),
    )
    res3 = submit_respond(
        RespondRequest(action="need_technician", note="Boru sızdırıyor"),
        token=a3.response_token,
        db=db_session,
    )
    assert res3.status == "escalated"
    assert res3.service_request is not None
    assert res3.service_request.reason == "user_requested"
    assert res3.service_request.status == "open"


def test_timeout_reminder_and_auto_escalation(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "RESPONSE_TIMEOUT_MINUTES", 2)
    notifier = NotificationService()

    t0 = datetime(2026, 12, 3, 12, 0, 0)
    high_alert = create_or_merge_alert(
        db_session,
        _sample_anomaly(apartment_id="APT_011", score=0.80, consumption=95.0),
        notifier=notifier,
        now=t0,
    )
    med_alert = create_or_merge_alert(
        db_session,
        _sample_anomaly(apartment_id="APT_012", score=0.62, consumption=32.0),
        notifier=notifier,
        now=t0,
    )

    # 3 dakika sonra: ikisine de hatırlatma gitmeli
    summary1 = process_alert_timeouts(db_session, notifier=notifier, now=t0 + timedelta(minutes=3))
    assert summary1 == {"reminded": 2, "escalated": 0}
    db_session.refresh(high_alert)
    db_session.refresh(med_alert)
    assert high_alert.status == "reminded"
    assert med_alert.status == "reminded"

    # 6 dakika sonra (hatırlatmadan 3 dk sonra): sadece high risk auto-escalate edilmeli
    summary2 = process_alert_timeouts(db_session, notifier=notifier, now=t0 + timedelta(minutes=6))
    assert summary2 == {"reminded": 0, "escalated": 1}
    db_session.refresh(high_alert)
    db_session.refresh(med_alert)
    assert high_alert.status == "escalated"
    assert med_alert.status == "reminded"

    sr = db_session.query(ServiceRequest).filter_by(alert_id=high_alert.id).first()
    assert sr is not None
    assert sr.reason == "auto_escalated"
    assert sr.status == "open"


def test_alert_and_service_request_endpoints(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    # DEBUG=False iken test-trigger 403 dönmeli
    monkeypatch.setattr(settings, "DEBUG", False)
    with pytest.raises(HTTPException) as exc_403:
        trigger_test_alert(apartment_id="APT_011", risk_level="high", _=ADMIN, db=db_session)
    assert exc_403.value.status_code == 403

    # DEBUG=True iken test-trigger alert ve bildirim oluşturmalı
    monkeypatch.setattr(settings, "DEBUG", True)
    triggered = trigger_test_alert(apartment_id="APT_011", risk_level="high", _=ADMIN, db=db_session)
    assert triggered.notifications_sent == 2

    alerts = list_alerts(apartment_id="APT_011", alert_status=None, risk_level="high", limit=50, offset=0, user=ADMIN, db=db_session)
    assert len(alerts) == 1
    detail = get_alert_detail(alert_id=alerts[0].id, user=ADMIN, db=db_session)
    assert detail.apartment_id == "APT_011"

    # Escalate et ve service-request güncelle
    submit_respond(RespondRequest(action="need_technician"), token=detail.response_token, db=db_session)
    reqs = list_service_requests(apartment_id="APT_011", req_status="open", user=ADMIN, db=db_session)
    assert len(reqs) == 1

    updated = update_service_request(
        payload=ServiceRequestUpdate(status="assigned", notes="Ekip yönlendirildi"),
        request_id=reqs[0].id,
        _=ADMIN,
        db=db_session,
    )
    assert updated.status == "assigned"
    assert updated.notes == "Ekip yönlendirildi"
