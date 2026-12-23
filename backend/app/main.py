"""WaterWise Backend - Ana FastAPI Uygulaması (main.py).

Özellikler:
- FastAPI yaşam döngüsü (lifespan) ile modelin açılışta yüklenmesi.
- React frontend (http://localhost:5173, http://localhost:3000) için CORS yapılandırması.
- Global hata yakalayıcılar (WaterWiseInputError -> 422/409, WaterWiseModelError -> 500).
- Modüler router yapısı (/health, /api/v1/apartments, /api/v1/anomalies).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import AsyncGenerator

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from backend.app.config import settings
from backend.app.database import SessionLocal, init_db
from backend.app.routers import alerts, anomalies, apartments, auth, consumption, health, scanner
from backend.app.services.ai_service import get_detector
from backend.app.services.alert_scanner import alert_scanner
from backend.app.services.alert_service import process_alert_timeouts
from backend.app.services.auth_service import ensure_default_users
from src.predict import WaterWiseInputError, WaterWiseModelError

# Loglama ayarı
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("waterwise.api")


async def _alert_timeout_loop() -> None:
    """Periyodik olarak yanıt süresi dolan uyarıları kontrol eder."""
    while True:
        try:
            db = SessionLocal()
            try:
                process_alert_timeouts(db)
            finally:
                db.close()
        except Exception as exc:
            logger.exception("Uyarı zaman aşımı kontrolünde hata: %s", exc)
        await asyncio.sleep(settings.ALERT_SCHEDULER_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """Uygulama açılışında ve kapanışında çalışan yaşam döngüsü yöneticisi."""
    logger.info("WaterWise Backend başlatılıyor...")
    
    # 1. Veritabanı tablolarını oluştur
    init_db()
    logger.info("Veritabanı tabloları doğrulandı.")

    # 1b. Yönetici ve daire giriş hesaplarını (eksikse) oluştur
    db = SessionLocal()
    try:
        ensure_default_users(db)
    except Exception as e:
        logger.error(f"Varsayılan giriş hesapları oluşturulamadı: {e}")
    finally:
        db.close()

    # 2. AI modelini uygulama açılışında BİR KEZ belleğe yükle (soğuk başlatmayı önler)
    try:
        detector = get_detector()
        logger.info(
            f"AI Modeli başarıyla yüklendi. Sürüm: {detector.model_version}, "
            f"Tanımlı Daire Sayısı: {len(detector.known_apartments())}"
        )
    except Exception as e:
        logger.error(f"AI Modeli yüklenirken hata oluştu: {e}")

    # 3. Uyarı zaman aşımı arka plan görevini başlat
    scheduler_task = None
    if settings.ENABLE_ALERT_SCHEDULER:
        scheduler_task = asyncio.create_task(_alert_timeout_loop())
        logger.info("Uyarı zaman aşımı kontrol döngüsü başlatıldı.")

    # 4. Otomatik anomali tarayıcı döngüsünü başlat
    if settings.ENABLE_ANOMALY_SCANNER:
        alert_scanner.start()

    yield

    await alert_scanner.stop()

    if scheduler_task is not None:
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task

    logger.info("WaterWise Backend kapatılıyor...")


# FastAPI Uygulama Tanımı
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="""
# WaterWise 💧 Su Tüketim Analizi ve Anomali Tespit API

Evsel su tüketiminin analiz edilmesini, geçmiş kullanım örüntülerinin öğrenilmesini ve
**Isolation Forest** makine öğrenmesi algoritmasıyla olağandışı tüketim davranışlarının
(gece sürekli akışı, açık kalan musluk, olası su kaçağı vb.) tespit edilmesini sağlar.

## Temel Modüller
- **Sistem & Sağlık (`/health`)**: API ve modelin operasyonel durumu.
- **Daireler (`/api/v1/apartments`)**: Daire listesi ve profil normal tüketim aralıkları.
- **Tüketim Analizi (`/api/v1/apartments/{id}/...`)**: Günlük tüketim serisi, armatür kırılımı ve özet istatistikler.
- **Anomali Tespiti (`/api/v1/anomalies`)**: 28 günlük geçmişi değerlendirerek tahmin yürütme ve kayıtlı uyarıları listeleme.
- **Demo Kaçak Simülatörü (`/api/v1/anomalies/simulate-demo`)**: Sunum ve test için yapay kaçak senaryosu.

> **Önemli Not:** Modelin ürettiği `anomaly_score` skoru (0, 1] aralığında göreli bir göstergedir; kesinlikle bir olasılık (% kaçak olasılığı) olarak yorumlanmamalıdır.
    """,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS Yapılandırması (React frontend için)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Global Hata Yakalayıcılar
@app.exception_handler(WaterWiseInputError)
async def waterwise_input_error_handler(request: Request, exc: WaterWiseInputError):
    """AI modülünden dönen girdi doğrulama hatalarını HTTP 422 veya 409'a çevirir."""
    status_code = (
        status.HTTP_409_CONFLICT
        if exc.code == "TARGET_NOT_OBSERVED"
        else status.HTTP_422_UNPROCESSABLE_ENTITY
    )
    return JSONResponse(
        status_code=status_code,
        content={"error": exc.code, "detail": exc.message},
    )


@app.exception_handler(WaterWiseModelError)
async def waterwise_model_error_handler(request: Request, exc: WaterWiseModelError):
    """Eksik model veya uyumsuzluk durumunda HTTP 500 döner."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "MODEL_ERROR", "detail": str(exc)},
    )


# Router Kayıtları
app.include_router(health.router)
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(apartments.router, prefix=settings.API_V1_STR)
app.include_router(consumption.router, prefix=settings.API_V1_STR)
app.include_router(anomalies.router, prefix=settings.API_V1_STR)
app.include_router(alerts.router, prefix=settings.API_V1_STR)
app.include_router(alerts.respond_router, prefix=settings.API_V1_STR)
app.include_router(alerts.service_requests_router, prefix=settings.API_V1_STR)
app.include_router(scanner.router, prefix=settings.API_V1_STR)


@app.get("/", include_in_schema=False)
def root():
    """Kök dizin Swagger dokümantasyonuna yönlendirir."""
    return RedirectResponse(url="/docs")

