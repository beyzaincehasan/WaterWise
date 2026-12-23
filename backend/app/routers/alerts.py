"""WaterWise Backend - Uyarı, Yanıt ve Teknik Ekip Endpoint'leri (alerts.py)."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models import Alert, Apartment, Notification, ServiceRequest, User
from backend.app.schemas import (
    AlertItem,
    NotificationItem,
    RespondInfoResponse,
    RespondRequest,
    RespondResultResponse,
    ServiceRequestItem,
    ServiceRequestUpdate,
    TestAlertTriggerResponse,
)
from backend.app.services.auth_service import (
    check_apartment_access,
    get_current_user,
    require_admin,
    scoped_apartment_filter,
)
from backend.app.services.alert_service import (
    TEST_TRIGGER_PREFIX,
    USER_RESPONDED_STATUSES,
    create_or_merge_alert,
    get_alert_by_token,
    respond_to_alert,
)

router = APIRouter(prefix="/alerts", tags=["Uyarılar"])
respond_router = APIRouter(prefix="/respond", tags=["Kullanıcı Yanıtı"])
service_requests_router = APIRouter(prefix="/service-requests", tags=["Teknik Ekip"])


def _parse_details(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {"raw": raw}


def _to_alert_item(db: Session, alert: Alert) -> AlertItem:
    notifs = (
        db.query(Notification)
        .filter(Notification.alert_id == alert.id)
        .order_by(Notification.sent_at.asc())
        .all()
    )
    return AlertItem(
        id=alert.id,
        apartment_id=alert.apartment_id,
        risk_level=alert.risk_level,
        status=alert.status,
        anomaly_details=_parse_details(alert.anomaly_details),
        response_token=alert.response_token,
        created_at=alert.created_at,
        notified_at=alert.notified_at,
        reminder_sent_at=alert.reminder_sent_at,
        responded_at=alert.responded_at,
        notifications=[
            NotificationItem(
                id=n.id,
                alert_id=n.alert_id,
                channel=n.channel,
                recipient=n.recipient,
                message=n.message,
                status=n.status,
                sent_at=n.sent_at,
            )
            for n in notifs
        ],
    )


def _to_service_request_item(sr: ServiceRequest) -> ServiceRequestItem:
    return ServiceRequestItem(
        id=sr.id,
        alert_id=sr.alert_id,
        apartment_id=sr.apartment_id,
        reason=sr.reason,
        status=sr.status,
        created_at=sr.created_at,
        notes=sr.notes,
    )


@router.get(
    "",
    response_model=List[AlertItem],
    summary="Uyarıları Listele",
    description="Daire, durum ve risk seviyesine göre filtrelenebilir uyarı listesi.",
)
def list_alerts(
    apartment_id: Optional[str] = Query(None, description="Daire kimliği (ör. APT_011)"),
    alert_status: Optional[str] = Query(None, alias="status", description="Uyarı durumu"),
    risk_level: Optional[str] = Query(None, description="Risk seviyesi (low, medium, high)"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AlertItem]:
    apartment_id = scoped_apartment_filter(user, apartment_id)
    query = db.query(Alert)
    if apartment_id:
        query = query.filter(Alert.apartment_id == apartment_id)
    if alert_status:
        query = query.filter(Alert.status == alert_status)
    if risk_level:
        query = query.filter(Alert.risk_level == risk_level)

    alerts = query.order_by(Alert.created_at.desc()).offset(offset).limit(limit).all()
    return [_to_alert_item(db, a) for a in alerts]


@router.post(
    "/test-trigger",
    response_model=TestAlertTriggerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Demo / Test Amaçlı Manuel Uyarı Tetikle",
    description="Sadece geliştirme modunda (DEBUG=True) sunum/test için manuel yüksek riskli uyarı oluşturur.",
)
def trigger_test_alert(
    apartment_id: str = Query(..., description="Daire kimliği (ör. APT_011)"),
    risk_level: str = Query("high", pattern="^(low|medium|high)$", description="Simüle edilecek risk seviyesi"),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TestAlertTriggerResponse:
    if not settings.DEBUG:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Test tetikleme endpoint'i yalnızca geliştirme modunda (DEBUG=True) kullanılabilir.",
        )

    apt = db.query(Apartment).filter(Apartment.id == apartment_id).first()
    if not apt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"'{apartment_id}' dairesi bulunamadı.",
        )

    score_map = {"low": 0.55, "medium": 0.64, "high": 0.78}
    consumption_map = {"low": 15.0, "medium": 45.0, "high": 95.0}
    now_utc = datetime.utcnow()

    synthetic_result = {
        "apartment_id": apartment_id,
        "timestamp": now_utc.strftime("%Y-%m-%dT%H:00:00Z"),
        "timestamp_local": now_utc.strftime("%Y-%m-%d %H:00:00"),
        "consumption_liters": consumption_map[risk_level],
        "normal_consumption_liters": 20.0,
        "anomaly_score": score_map[risk_level],
        "status": "Anormal" if risk_level == "high" else "Şüpheli",
        "message": f"{TEST_TRIGGER_PREFIX} {apartment_id} için manuel {risk_level} riskli test uyarısı.",
    }

    alert = create_or_merge_alert(
        db,
        synthetic_result,
        fixture="Shower",
        room_type="Bathroom",
    )
    item = _to_alert_item(db, alert)
    return TestAlertTriggerResponse(
        alert=item,
        notifications_sent=len(item.notifications),
        message=f"{apartment_id} için '{alert.risk_level}' riskli test uyarısı oluşturuldu.",
    )


@router.get(
    "/{alert_id}",
    response_model=AlertItem,
    summary="Tek Uyarı Detayı",
)
def get_alert_detail(
    alert_id: int = Path(..., ge=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AlertItem:
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Uyarı #{alert_id} bulunamadı.",
        )
    check_apartment_access(user, alert.apartment_id)
    return _to_alert_item(db, alert)


@respond_router.get(
    "/{token}",
    response_model=RespondInfoResponse,
    summary="Yanıt Sayfası İçin Uyarı Bilgisi",
)
def get_respond_info(
    token: str = Path(..., min_length=8),
    db: Session = Depends(get_db),
) -> RespondInfoResponse:
    alert = get_alert_by_token(db, token)
    already = alert.status in USER_RESPONDED_STATUSES or (
        alert.responded_at is not None and alert.status != "resolved_auto_normal"
    )
    return RespondInfoResponse(
        alert_id=alert.id,
        apartment_id=alert.apartment_id,
        risk_level=alert.risk_level,
        status=alert.status,
        already_responded=already,
        anomaly_details=_parse_details(alert.anomaly_details),
        created_at=alert.created_at,
        notified_at=alert.notified_at,
        responded_at=alert.responded_at,
    )


@respond_router.post(
    "/{token}",
    response_model=RespondResultResponse,
    summary="Ev Sahibi Yanıtını Kaydet",
)
def submit_respond(
    payload: RespondRequest,
    token: str = Path(..., min_length=8),
    db: Session = Depends(get_db),
) -> RespondResultResponse:
    alert, sr = respond_to_alert(db, token, payload.action, note=payload.note)
    messages = {
        "resolved_false_alarm": "Bildiriminiz 'Sorun yok' olarak kaydedildi. Teşekkür ederiz.",
        "resolved_by_user": "Bildiriminiz 'Kendim çözdüm' olarak kaydedildi. Teşekkür ederiz.",
        "escalated": "Teknik ekip kaydı oluşturuldu. En kısa sürede dönüş yapılacaktır.",
    }
    return RespondResultResponse(
        alert_id=alert.id,
        status=alert.status,
        responded_at=alert.responded_at,
        service_request=_to_service_request_item(sr) if sr else None,
        message=messages.get(alert.status, "Yanıtınız kaydedildi."),
    )


@service_requests_router.get(
    "",
    response_model=List[ServiceRequestItem],
    summary="Teknik Ekip Kayıtlarını Listele",
)
def list_service_requests(
    apartment_id: Optional[str] = Query(None),
    req_status: Optional[str] = Query(None, alias="status", pattern="^(open|assigned|done)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ServiceRequestItem]:
    apartment_id = scoped_apartment_filter(user, apartment_id)
    query = db.query(ServiceRequest)
    if apartment_id:
        query = query.filter(ServiceRequest.apartment_id == apartment_id)
    if req_status:
        query = query.filter(ServiceRequest.status == req_status)
    rows = query.order_by(ServiceRequest.created_at.desc()).all()
    return [_to_service_request_item(r) for r in rows]


@service_requests_router.patch(
    "/{request_id}",
    response_model=ServiceRequestItem,
    summary="Teknik Ekip Kaydı Durumunu Güncelle",
)
def update_service_request(
    payload: ServiceRequestUpdate,
    request_id: int = Path(..., ge=1),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ServiceRequestItem:
    sr = db.query(ServiceRequest).filter(ServiceRequest.id == request_id).first()
    if not sr:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Teknik ekip kaydı #{request_id} bulunamadı.",
        )
    sr.status = payload.status
    if payload.notes is not None:
        sr.notes = payload.notes
    db.commit()
    db.refresh(sr)
    return _to_service_request_item(sr)
