"""Otomatik anomali tarayıcı (alert_scanner) ve simülasyon saati testleri."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config import settings
from backend.app.database import Base
from backend.app.models import Alert, Apartment, ConsumptionRecord, Notification, ServiceRequest
from backend.app.routers.scanner import get_scanner_status, run_scanner_once, start_scanner
from backend.app.schemas import (
    AnomalyHistoryInfo,
    AnomalyPredictionResponse,
    ThresholdsSchema,
)
from backend.app.services import alert_scanner as scanner_module
from backend.app.services.alert_scanner import AlertScanner
from backend.app.services.alert_service import create_or_merge_alert, process_alert_timeouts


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    db.add(
        Apartment(
            id="APT_001",
            cluster_name="CL_A",
            has_profile=True,
            email="kaymakgaye47+apt_001@gmail.com",
            phone="+905301800473",
        )
    )
    db.add(
        Apartment(
            id="APT_002",
            cluster_name="CL_A",
            has_profile=True,
            email="kaymakgaye47+apt_002@gmail.com",
            phone="+905301800473",
        )
    )
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _make_prediction(apt_id: str, status_str: str, score: float, consumption: float) -> AnomalyPredictionResponse:
    return AnomalyPredictionResponse(
        apartment_id=apt_id,
        timestamp="2022-06-01T02:00:00Z",
        timestamp_local="2022-06-01 04:00:00+02:00",
        period_minutes=60,
        consumption_liters=consumption,
        status=status_str,
        anomaly_score=score,
        thresholds=ThresholdsSchema(suspicious=0.60, anomalous=0.65, scope="global"),
        normal_consumption_liters=20.0,
        normal_upper_liters=45.0,
        historical_same_hour_mean_liters=20.0,
        rolling_24h_mean_liters=20.0,
        rolling_7d_mean_liters=20.0,
        active_10min_intervals=6 if status_str != "Normal" else 1,
        continuous_activity_minutes=60 if status_str != "Normal" else 10,
        is_night=True,
        reasons=[],
        message=f"{apt_id} durumu: {status_str}",
        history=AnomalyHistoryInfo(sufficient=True, profile_fallback_used=False, apartment_profile_available=True),
        warnings=[],
        disclaimer="Bilgilendirme amaçlıdır.",
        model_version="1.0.0",
    )


def test_scanner_alerts_anomaly_and_never_mails_normal(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "DEMO_SIMULATION", False)

    def fake_detect(db, req):
        if req.apartment_id == "APT_001":
            return _make_prediction("APT_001", "Normal", 0.40, 10.0)
        res = _make_prediction("APT_002", "Anormal", 0.80, 90.0)
        create_or_merge_alert(db, res.model_dump())
        return res

    monkeypatch.setattr(scanner_module, "run_anomaly_detection", fake_detect)

    scanner = AlertScanner()
    summary = scanner.run_once(db=db_session)

    assert summary["scanned"] == 2
    assert summary["anomalies"] == 1
    assert summary["new_alerts"] == 1
    assert summary["auto_resolved"] == 0
    assert summary["errors"] == 0

    apt1_alerts = db_session.query(Alert).filter_by(apartment_id="APT_001").all()
    apt2_alerts = db_session.query(Alert).filter_by(apartment_id="APT_002").all()
    assert len(apt1_alerts) == 0
    assert len(apt2_alerts) == 1
    assert apt2_alerts[0].risk_level == "high"
    assert apt2_alerts[0].status == "notified"
    assert db_session.query(Notification).filter_by(alert_id=apt2_alerts[0].id).count() == 2


def test_scanner_auto_resolves_to_normal_and_blocks_escalation(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "DEMO_SIMULATION", False)
    monkeypatch.setattr(settings, "RESPONSE_TIMEOUT_MINUTES", 2)

    phase = {"apt2_status": "Anormal"}

    def fake_detect(db, req):
        if req.apartment_id == "APT_001":
            return _make_prediction("APT_001", "Normal", 0.40, 10.0)
        if phase["apt2_status"] == "Anormal":
            res = _make_prediction("APT_002", "Anormal", 0.80, 90.0)
            create_or_merge_alert(db, res.model_dump())
            return res
        return _make_prediction("APT_002", "Normal", 0.42, 12.0)

    monkeypatch.setattr(scanner_module, "run_anomaly_detection", fake_detect)

    scanner = AlertScanner()
    # Tur 1: Anormal -> bildirim gider
    s1 = scanner.run_once(db=db_session)
    assert s1["new_alerts"] == 1
    notif_count_after_t1 = db_session.query(Notification).count()
    assert notif_count_after_t1 == 2

    # Tur 2: Normal'e döndü -> resolved_auto_normal ve mail atılmaz
    phase["apt2_status"] = "Normal"
    s2 = scanner.run_once(db=db_session)
    assert s2["auto_resolved"] == 1
    assert db_session.query(Notification).count() == notif_count_after_t1

    alert = db_session.query(Alert).filter_by(apartment_id="APT_002").first()
    assert alert.status == "resolved_auto_normal"
    assert alert.responded_at is not None

    # Zaman aşımı kontrolü bu uyarıyı hatırlatmamalı ve escalate etmemeli
    timeout_summary = process_alert_timeouts(db_session, now=datetime.utcnow() + timedelta(hours=5))
    assert timeout_summary == {"reminded": 0, "escalated": 0}
    assert db_session.query(ServiceRequest).count() == 0


def test_scanner_does_not_auto_resolve_test_trigger_alert(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "DEMO_SIMULATION", False)

    test_result = _make_prediction("APT_002", "Anormal", 0.78, 95.0).model_dump()
    test_result["message"] = "[TEST TRIGGER] APT_002 için manuel high riskli test uyarısı."
    test_alert = create_or_merge_alert(db_session, test_result)

    def fake_detect(db, req):
        return _make_prediction(req.apartment_id, "Normal", 0.40, 10.0)

    monkeypatch.setattr(scanner_module, "run_anomaly_detection", fake_detect)

    summary = AlertScanner().run_once(db=db_session)
    assert summary["auto_resolved"] == 0

    db_session.refresh(test_alert)
    assert test_alert.status == "notified"
    assert test_alert.responded_at is None


def test_scanner_continues_on_single_apartment_error(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "DEMO_SIMULATION", False)

    def fake_detect(db, req):
        if req.apartment_id == "APT_001":
            raise HTTPException(status_code=409, detail="[TARGET_NOT_OBSERVED] Veri yok")
        res = _make_prediction("APT_002", "Şüpheli", 0.63, 40.0)
        create_or_merge_alert(db, res.model_dump())
        return res

    monkeypatch.setattr(scanner_module, "run_anomaly_detection", fake_detect)

    scanner = AlertScanner()
    summary = scanner.run_once(db=db_session)
    assert summary["scanned"] == 2
    assert summary["errors"] == 1
    assert summary["anomalies"] == 1
    assert summary["new_alerts"] == 1


def test_scanner_simulation_clock_advances_and_wraps(db_session, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "DEMO_SIMULATION", True)
    monkeypatch.setattr(settings, "SIM_START", "2022-01-01T00:00:00Z")
    monkeypatch.setattr(settings, "SIM_STEP_HOURS", 3)

    db_session.add(
        ConsumptionRecord(
            apartment="APT_001",
            timestamp_utc=datetime(2022, 1, 1, 0, 0, 0),
            value_liters=5.0,
        )
    )
    db_session.add(
        ConsumptionRecord(
            apartment="APT_001",
            timestamp_utc=datetime(2022, 1, 1, 5, 0, 0),
            value_liters=5.0,
        )
    )
    db_session.commit()

    seen_targets = []

    def fake_detect(db, req):
        seen_targets.append(req.target_timestamp)
        return _make_prediction(req.apartment_id, "Normal", 0.40, 5.0)

    monkeypatch.setattr(scanner_module, "run_anomaly_detection", fake_detect)

    scanner = AlertScanner()
    s1 = scanner.run_once(db=db_session)
    s2 = scanner.run_once(db=db_session)
    s3 = scanner.run_once(db=db_session)

    assert s1["sim_clock"] == "2022-01-01T00:00:00Z"
    assert s2["sim_clock"] == "2022-01-01T03:00:00Z"
    assert s3["sim_clock"] == "2022-01-01T00:00:00Z"  # 03:00 + 3h > 05:00 -> başa sarar


def test_scanner_endpoints(db_session, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_SIMULATION", False)
    monkeypatch.setattr(scanner_module, "run_anomaly_detection", lambda db, req: _make_prediction(req.apartment_id, "Normal", 0.4, 5.0))

    res = run_scanner_once(db=db_session)
    assert res.scanned == 2

    st = get_scanner_status()
    assert st.last_run_summary is not None
    assert st.last_run_summary.scanned == 2

    monkeypatch.setattr(settings, "DEBUG", False)
    with pytest.raises(HTTPException) as exc:
        start_scanner()
    assert exc.value.status_code == 403
