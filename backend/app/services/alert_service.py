"""WaterWise Backend - Uyarı (Alert), Eskalasyon ve Zaman Aşımı Servisi (alert_service.py).

- Anomali sonuçlarına göre risk seviyesi (low/medium/high) belirler.
- Aynı daire için kısa sürede tekrar eden uyarıları birleştirerek bildirim spam'ini önler.
- Medium ve high riskli durumlarda ev sahibine benzersiz token içeren bildirim gönderir.
- Ev sahibi yanıtını (/respond/{token}) işler ve gerekirse ServiceRequest açar.
- Zaman aşımında bir kez hatırlatma gönderir, high riskte yanıt gelmezse otomatik escalate eder.
"""
from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import Alert, Apartment, ServiceRequest
from backend.app.services.notification_service import NotificationService, notification_service

logger = logging.getLogger("waterwise.alerts")

RISK_ORDER = {"low": 1, "medium": 2, "high": 3}
ACTIVE_ALERT_STATUSES = ("open", "notified", "reminded")
USER_RESPONDED_STATUSES = ("resolved_false_alarm", "resolved_by_user", "escalated")
CLOSED_ALERT_STATUSES = (
    "resolved_false_alarm",
    "resolved_by_user",
    "resolved_auto_normal",
    "escalated",
)


def calculate_risk_level(
    anomaly_score: float,
    consumption_liters: float,
    normal_liters: Optional[float] = None,
) -> str:
    """Anomali skoru ve tüketim/normal oranına göre risk seviyesini hesaplar."""
    ratio = (
        float(consumption_liters) / float(normal_liters)
        if normal_liters is not None and normal_liters > 0
        else 0.0
    )

    if (
        anomaly_score >= settings.ALERT_HIGH_SCORE_THRESHOLD
        or ratio >= settings.ALERT_HIGH_RATIO_THRESHOLD
    ):
        return "high"

    if (
        anomaly_score >= settings.ALERT_MEDIUM_SCORE_THRESHOLD
        or ratio >= settings.ALERT_MEDIUM_RATIO_THRESHOLD
    ):
        return "medium"

    return "low"


def create_or_merge_alert(
    db: Session,
    anomaly_result: Dict[str, Any],
    fixture: Optional[str] = None,
    room_type: Optional[str] = None,
    notifier: Optional[NotificationService] = None,
    now: Optional[datetime] = None,
) -> Alert:
    """Anomali tespit edildiğinde Alert oluşturur veya son 1 saatteki aktif uyarıyla birleştirir."""
    notifier = notifier or notification_service
    now = now or datetime.utcnow()

    apt_id = anomaly_result["apartment_id"]
    score = float(anomaly_result.get("anomaly_score", 0.0))
    consumption = float(anomaly_result.get("consumption_liters", 0.0))
    normal = anomaly_result.get("normal_consumption_liters") or anomaly_result.get(
        "historical_same_hour_mean_liters"
    )

    risk_level = calculate_risk_level(score, consumption, normal)

    details_payload: Dict[str, Any] = {
        "timestamp": anomaly_result.get("timestamp"),
        "timestamp_local": anomaly_result.get("timestamp_local"),
        "consumption_liters": consumption,
        "normal_consumption_liters": normal,
        "anomaly_score": score,
        "status": anomaly_result.get("status"),
        "message": anomaly_result.get("message"),
        "fixture": fixture,
        "room_type": room_type,
        "merged_count": 1,
    }

    dedup_cutoff = now - timedelta(minutes=settings.ALERT_DEDUP_WINDOW_MINUTES)
    existing = (
        db.query(Alert)
        .filter(
            Alert.apartment_id == apt_id,
            Alert.status.in_(ACTIVE_ALERT_STATUSES),
            Alert.created_at >= dedup_cutoff,
        )
        .order_by(Alert.created_at.desc())
        .first()
    )

    if existing:
        try:
            prev_details = json.loads(existing.anomaly_details) if existing.anomaly_details else {}
        except (TypeError, json.JSONDecodeError):
            prev_details = {}

        merged_count = int(prev_details.get("merged_count", 1)) + 1
        details_payload["merged_count"] = merged_count
        existing.anomaly_details = json.dumps(details_payload, ensure_ascii=False)

        # Risk yükseldiyse güncelle; daha önce bildirim gönderilmediyse gönder
        should_notify_now = False
        if RISK_ORDER[risk_level] > RISK_ORDER.get(existing.risk_level, 1):
            existing.risk_level = risk_level
            if existing.notified_at is None and risk_level in ("medium", "high"):
                should_notify_now = True

        if should_notify_now:
            apt = db.query(Apartment).filter(Apartment.id == apt_id).first()
            notifier.send_alert_notification(db, existing, apartment=apt, is_reminder=False)
            existing.status = "notified"
            existing.notified_at = now

        db.commit()
        db.refresh(existing)
        logger.info(
            "Uyarı birleştirildi (spam önlendi): alert_id=%s apt=%s merged_count=%s",
            existing.id,
            apt_id,
            merged_count,
        )
        return existing

    alert = Alert(
        apartment_id=apt_id,
        risk_level=risk_level,
        status="open",
        anomaly_details=json.dumps(details_payload, ensure_ascii=False),
        response_token=secrets.token_urlsafe(32),
        created_at=now,
    )
    db.add(alert)
    db.flush()

    if risk_level in ("medium", "high"):
        apt = db.query(Apartment).filter(Apartment.id == apt_id).first()
        notifier.send_alert_notification(db, alert, apartment=apt, is_reminder=False)
        alert.status = "notified"
        alert.notified_at = now

    db.commit()
    db.refresh(alert)
    logger.info(
        "Yeni uyarı oluşturuldu: alert_id=%s apt=%s risk=%s status=%s",
        alert.id,
        apt_id,
        alert.risk_level,
        alert.status,
    )
    return alert


def get_alert_by_token(db: Session, token: str) -> Alert:
    """Yanıt token'ına göre Alert kaydını getirir; yoksa 404 döner."""
    alert = db.query(Alert).filter(Alert.response_token == token).first()
    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Geçersiz veya bulunamayan yanıt bağlantısı.",
        )
    return alert


def respond_to_alert(
    db: Session,
    token: str,
    action: str,
    note: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Tuple[Alert, Optional[ServiceRequest]]:
    """Ev sahibinin /respond/{token} üzerinden gönderdiği aksiyonu işler."""
    now = now or datetime.utcnow()
    alert = get_alert_by_token(db, token)

    if alert.status in USER_RESPONDED_STATUSES or (
        alert.responded_at is not None and alert.status != "resolved_auto_normal"
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Bu yanıt bağlantısı daha önce kullanılmış (mevcut durum: {alert.status}).",
        )

    service_request: Optional[ServiceRequest] = None

    if action == "no_issue":
        alert.status = "resolved_false_alarm"
    elif action == "resolved":
        alert.status = "resolved_by_user"
    elif action == "need_technician":
        alert.status = "escalated"
        service_request = ServiceRequest(
            alert_id=alert.id,
            apartment_id=alert.apartment_id,
            reason="user_requested",
            status="open",
            created_at=now,
            notes=note,
        )
        db.add(service_request)
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Desteklenmeyen aksiyon: {action}",
        )

    alert.responded_at = now
    db.commit()
    db.refresh(alert)
    if service_request is not None:
        db.refresh(service_request)

    logger.info(
        "Uyarı yanıtlandı: alert_id=%s action=%s new_status=%s service_request_id=%s",
        alert.id,
        action,
        alert.status,
        service_request.id if service_request else None,
    )
    return alert, service_request


def process_alert_timeouts(
    db: Session,
    notifier: Optional[NotificationService] = None,
    now: Optional[datetime] = None,
) -> Dict[str, int]:
    """Yanıt süresi dolan uyarılar için hatırlatma ve otomatik eskalasyon işlemlerini yürütür."""
    notifier = notifier or notification_service
    now = now or datetime.utcnow()
    timeout_delta = timedelta(minutes=settings.RESPONSE_TIMEOUT_MINUTES)
    cutoff = now - timeout_delta

    reminded_count = 0
    escalated_count = 0

    # 1. İlk bildirimden sonra yanıt gelmeyenlere bir kez hatırlatma gönder
    to_remind = (
        db.query(Alert)
        .filter(
            Alert.status == "notified",
            Alert.risk_level.in_(("medium", "high")),
            Alert.reminder_sent_at.is_(None),
            Alert.responded_at.is_(None),
            Alert.notified_at.isnot(None),
            Alert.notified_at <= cutoff,
        )
        .all()
    )
    for alert in to_remind:
        apt = db.query(Apartment).filter(Apartment.id == alert.apartment_id).first()
        notifier.send_alert_notification(db, alert, apartment=apt, is_reminder=True)
        alert.reminder_sent_at = now
        alert.status = "reminded"
        reminded_count += 1
        logger.info("Hatırlatma gönderildi: alert_id=%s apt=%s", alert.id, alert.apartment_id)

    # 2. Hatırlatmadan sonra da yanıt gelmeyen high risk uyarıları otomatik escalate et
    to_escalate = (
        db.query(Alert)
        .filter(
            Alert.status == "reminded",
            Alert.risk_level == "high",
            Alert.reminder_sent_at.isnot(None),
            Alert.responded_at.is_(None),
            Alert.reminder_sent_at <= cutoff,
        )
        .all()
    )
    for alert in to_escalate:
        alert.status = "escalated"
        sr = ServiceRequest(
            alert_id=alert.id,
            apartment_id=alert.apartment_id,
            reason="auto_escalated",
            status="open",
            created_at=now,
            notes="Hatırlatma sonrası yanıt alınamadığı için otomatik teknik ekip kaydı oluşturuldu.",
        )
        db.add(sr)
        escalated_count += 1
        logger.warning(
            "Otomatik eskalasyon tetiklendi: alert_id=%s apt=%s",
            alert.id,
            alert.apartment_id,
        )

    if reminded_count > 0 or escalated_count > 0:
        db.commit()

    return {"reminded": reminded_count, "escalated": escalated_count}


TEST_TRIGGER_PREFIX = "[TEST TRIGGER]"


def _is_test_alert(alert: Alert) -> bool:
    try:
        details = json.loads(alert.anomaly_details) if alert.anomaly_details else {}
    except (TypeError, json.JSONDecodeError):
        return False
    return str(details.get("message") or "").startswith(TEST_TRIGGER_PREFIX)


def resolve_open_alerts_for_apartment(
    db: Session,
    apartment_id: str,
    now: Optional[datetime] = None,
) -> int:
    """Daire normale döndüğünde bekleyen açık uyarıları sessizce kapatır (mail atmaz).

    Elle tetiklenen test uyarıları kapatılmaz; aksi halde tarayıcı bir sonraki turda
    kapatır ve maildeki yanıt bağlantısı kullanılamaz hale gelir.
    """
    now = now or datetime.utcnow()
    active_alerts = [
        alert
        for alert in db.query(Alert)
        .filter(
            Alert.apartment_id == apartment_id,
            Alert.status.in_(ACTIVE_ALERT_STATUSES),
        )
        .all()
        if not _is_test_alert(alert)
    ]
    if not active_alerts:
        return 0

    for alert in active_alerts:
        alert.status = "resolved_auto_normal"
        alert.responded_at = now

    db.commit()
    logger.info(
        "Daire normale döndüğü için %d açık uyarı otomatik kapatıldı: apt=%s",
        len(active_alerts),
        apartment_id,
    )
    return len(active_alerts)
