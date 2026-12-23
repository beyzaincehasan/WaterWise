"""WaterWise Backend - Otomatik Anomali Tarayıcı Endpoint'leri (scanner.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.schemas import (
    ScannerActionResponse,
    ScannerRunSummary,
    ScannerStatusResponse,
)
from backend.app.services.alert_scanner import alert_scanner
from backend.app.services.auth_service import require_admin

router = APIRouter(prefix="/scanner", tags=["Tarayıcı"], dependencies=[Depends(require_admin)])


@router.get(
    "/status",
    response_model=ScannerStatusResponse,
    summary="Tarayıcı Durumu",
    description="Otomatik anomali tarayıcısının çalışma durumunu, sanal saat bilgisini ve son tur özetini döndürür.",
)
def get_scanner_status() -> ScannerStatusResponse:
    return ScannerStatusResponse(**alert_scanner.get_status())


@router.post(
    "/run-once",
    response_model=ScannerRunSummary,
    summary="Tek Tarama Turu Çalıştır",
    description="Tüm daireler için tek bir anomali tarama turunu hemen çalıştırır ve özeti döndürür.",
)
def run_scanner_once(db: Session = Depends(get_db)) -> ScannerRunSummary:
    summary = alert_scanner.run_once(db=db)
    return ScannerRunSummary(**summary)


@router.post(
    "/start",
    response_model=ScannerActionResponse,
    summary="Tarayıcı Döngüsünü Başlat",
    description="Yalnızca geliştirme modunda (DEBUG=True) arka plan tarayıcı döngüsünü başlatır.",
)
def start_scanner() -> ScannerActionResponse:
    if not settings.DEBUG:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tarayıcı kontrol endpoint'leri yalnızca geliştirme modunda (DEBUG=True) kullanılabilir.",
        )
    started = alert_scanner.start()
    msg = "Tarayıcı döngüsü başlatıldı." if started else "Tarayıcı döngüsü zaten çalışıyor."
    return ScannerActionResponse(
        status=ScannerStatusResponse(**alert_scanner.get_status()),
        message=msg,
    )


@router.post(
    "/stop",
    response_model=ScannerActionResponse,
    summary="Tarayıcı Döngüsünü Durdur",
    description="Yalnızca geliştirme modunda (DEBUG=True) arka plan tarayıcı döngüsünü durdurur.",
)
async def stop_scanner() -> ScannerActionResponse:
    if not settings.DEBUG:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tarayıcı kontrol endpoint'leri yalnızca geliştirme modunda (DEBUG=True) kullanılabilir.",
        )
    stopped = await alert_scanner.stop()
    msg = "Tarayıcı döngüsü durduruldu." if stopped else "Tarayıcı döngüsü zaten durmuş durumda."
    return ScannerActionResponse(
        status=ScannerStatusResponse(**alert_scanner.get_status()),
        message=msg,
    )
