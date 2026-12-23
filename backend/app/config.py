"""WaterWise Backend - Yapılandırma Modülü.

Ortam değişkenlerini (.env) okur, varsayılan SQLite/PostgreSQL veritabanı yollarını
ve proje genelindeki dizin hiyerarşisini belirler.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Dizin yolları:
# BACKEND_DIR: WaterWise/backend
# PROJECT_ROOT: WaterWise (kök dizin; src/ ve models/ burada yer alır)
BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

# Kök dizini sys.path'e ekleyelim; böylece 'src.predict' doğrudan import edilebilir.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class Settings(BaseSettings):
    """Uygulama ayarları (ortam değişkenlerinden veya .env dosyasından beslenir)."""

    # Veritabanı bağlantı adresi (varsayılan: backend dizininde yerel SQLite)
    DATABASE_URL: str = f"sqlite:///{BACKEND_DIR / 'waterwise.db'}"

    # React frontend için CORS izinleri (virgülle ayrılmış liste)
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # API başlığı ve versiyonu
    PROJECT_NAME: str = "WaterWise Su Tüketim Analizi ve Anomali Tespit API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    DEBUG: bool = False

    # AI Model yolları (Kök dizindeki models/ klasörü)
    MODELS_DIR: Path = PROJECT_ROOT / "models"
    MODEL_FILE: Path = MODELS_DIR / "isolation_forest.joblib"
    PROFILES_FILE: Path = MODELS_DIR / "normal_profiles.json"
    METADATA_FILE: Path = MODELS_DIR / "model_metadata.json"

    # Zaman dilimi standardı
    LOCAL_TIMEZONE: str = "Europe/Stockholm"

    # Uyarı (Alert) ve Bildirim Ayarları
    APP_BASE_URL: str = "http://localhost:5173"
    ALERT_MEDIUM_SCORE_THRESHOLD: float = 0.60
    ALERT_HIGH_SCORE_THRESHOLD: float = 0.70
    ALERT_MEDIUM_RATIO_THRESHOLD: float = 1.5
    ALERT_HIGH_RATIO_THRESHOLD: float = 2.5
    RESPONSE_TIMEOUT_MINUTES: int = 30
    ALERT_DEDUP_WINDOW_MINUTES: int = 60
    ALERT_SCHEDULER_INTERVAL_SECONDS: int = 60
    ENABLE_ALERT_SCHEDULER: bool = True

    # Otomatik Anomali Tarayıcı ve Canlı Simülasyon Ayarları
    ENABLE_ANOMALY_SCANNER: bool = False
    SCAN_INTERVAL_SECONDS: int = 60
    DEMO_SIMULATION: bool = False
    SIM_START: str = ""
    SIM_STEP_HOURS: int = 1

    # SMTP E-posta Ayarları (boş bırakılırsa mock moda düşer)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    FROM_EMAIL: str = ""
    SMTP_USE_TLS: bool = True

    # Kimlik Doğrulama (Giriş) Ayarları
    # AUTH_SECRET_KEY boşsa backend/.auth_secret dosyasında otomatik üretilip saklanır.
    AUTH_SECRET_KEY: str = ""
    AUTH_TOKEN_HOURS: int = 12
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "admin123"
    # Otomatik oluşturulan hesapların şifrelerinin yazıldığı dosya (git'e eklenmez)
    CREDENTIALS_FILE: Path = BACKEND_DIR / "kullanici_sifreleri.txt"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _resolve_relative_sqlite(cls, v):
        if isinstance(v, str) and v.strip() == "sqlite:///./waterwise.db":
            return f"sqlite:///{BACKEND_DIR / 'waterwise.db'}"
        return v

    @field_validator(
        "SMTP_PORT",
        "RESPONSE_TIMEOUT_MINUTES",
        "ALERT_DEDUP_WINDOW_MINUTES",
        "ALERT_SCHEDULER_INTERVAL_SECONDS",
        "SCAN_INTERVAL_SECONDS",
        "SIM_STEP_HOURS",
        "AUTH_TOKEN_HOURS",
        mode="before",
    )
    @classmethod
    def _empty_str_to_int_default(cls, v, info):
        if v == "" or v is None:
            return cls.model_fields[info.field_name].default
        return v

    @field_validator(
        "ALERT_MEDIUM_SCORE_THRESHOLD",
        "ALERT_HIGH_SCORE_THRESHOLD",
        "ALERT_MEDIUM_RATIO_THRESHOLD",
        "ALERT_HIGH_RATIO_THRESHOLD",
        mode="before",
    )
    @classmethod
    def _empty_str_to_float_default(cls, v, info):
        if v == "" or v is None:
            return cls.model_fields[info.field_name].default
        return v

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        """CORS_ORIGINS dizesini liste haline getirir."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


# Tekil ayar nesnesi
settings = Settings()

