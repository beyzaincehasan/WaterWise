"""WaterWise Backend - Zamanlanmış Anomali Tarayıcı ve Canlı Simülasyon (alert_scanner.py).

Tüm daireleri periyodik olarak mevcut ai_service anomali tespit mantığıyla tarar:
- Şüpheli / Anormal sonuçlarda create_or_merge_alert() ile uyarı oluşturur/birleştirir.
- Normal sonuçlarda dairenin açık uyarılarını 'resolved_auto_normal' olarak kapatır (mail atmaz).
- DEMO_SIMULATION=True iken sanal saati SIM_STEP_HOURS kadar ilerletip veri seti sonunda başa sarar.
- Tek bir dairede hata oluşsa bile loglayıp diğer dairelere devam eder; döngü çökmez.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.models import Alert, Apartment, ConsumptionRecord
from backend.app.schemas import AnomalyDetectRequest
from backend.app.services.ai_service import run_anomaly_detection
from backend.app.services.alert_service import (
    ACTIVE_ALERT_STATUSES,
    resolve_open_alerts_for_apartment,
)

logger = logging.getLogger("waterwise.scanner")


class AlertScanner:
    """Tüm daireleri periyodik tarayan arka plan anomali tarayıcısı."""

    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None
        self.running: bool = False
        self.last_run_at: Optional[datetime] = None
        self.last_run_summary: Optional[Dict[str, Any]] = None
        self.sim_clock: Optional[pd.Timestamp] = None

    def _get_sim_bounds(self, db: Session) -> Optional[Tuple[pd.Timestamp, pd.Timestamp]]:
        """Veri setindeki tarih sınırlarını (UTC) ve simülasyon başlangıcını döndürür."""
        row = db.query(
            func.min(ConsumptionRecord.timestamp_utc),
            func.max(ConsumptionRecord.timestamp_utc),
        ).first()
        if not row or not row[0] or not row[1]:
            return None

        min_ts = pd.Timestamp(row[0]).tz_localize("UTC") if pd.Timestamp(row[0]).tzinfo is None else pd.Timestamp(row[0]).tz_convert("UTC")
        max_ts = pd.Timestamp(row[1]).tz_localize("UTC") if pd.Timestamp(row[1]).tzinfo is None else pd.Timestamp(row[1]).tz_convert("UTC")

        if settings.SIM_START and settings.SIM_START.strip():
            parsed = pd.Timestamp(settings.SIM_START.strip())
            if parsed.tzinfo is None:
                sim_start = parsed.tz_localize(settings.LOCAL_TIMEZONE).tz_convert("UTC")
            else:
                sim_start = parsed.tz_convert("UTC")
        else:
            candidate = min_ts + pd.Timedelta(days=28)
            sim_start = candidate if candidate <= max_ts else min_ts

        return sim_start.floor("h"), max_ts.floor("h")

    def advance_sim_clock(self, db: Session) -> Optional[str]:
        """Simülasyon saatini SIM_STEP_HOURS kadar ilerletir; sona gelince başa sarar."""
        bounds = self._get_sim_bounds(db)
        if not bounds:
            return None
        sim_start, max_ts = bounds

        if self.sim_clock is None:
            self.sim_clock = sim_start
        else:
            next_clock = self.sim_clock + pd.Timedelta(hours=max(1, settings.SIM_STEP_HOURS))
            self.sim_clock = sim_start if next_clock > max_ts else next_clock

        return self.sim_clock.strftime("%Y-%m-%dT%H:%M:%SZ")

    def run_once(self, db: Optional[Session] = None) -> Dict[str, Any]:
        """Tüm daireler için tek bir tarama turu yürütür."""
        own_session = db is None
        if own_session:
            db = SessionLocal()

        assert db is not None
        scanned = 0
        anomalies = 0
        new_alerts = 0
        auto_resolved = 0
        errors = 0
        target_ts_iso: Optional[str] = None

        try:
            if settings.DEMO_SIMULATION:
                target_ts_iso = self.advance_sim_clock(db)

            apartments = db.query(Apartment.id).order_by(Apartment.id.asc()).all()
            for (apt_id,) in apartments:
                scanned += 1
                try:
                    prev_active_ids = {
                        row[0]
                        for row in db.query(Alert.id)
                        .filter(
                            Alert.apartment_id == apt_id,
                            Alert.status.in_(ACTIVE_ALERT_STATUSES),
                        )
                        .all()
                    }

                    req = AnomalyDetectRequest(
                        apartment_id=apt_id,
                        target_timestamp=target_ts_iso,
                        save_log=True,
                    )
                    res = run_anomaly_detection(db, req)

                    if res.status in ("Şüpheli", "Anormal"):
                        anomalies += 1
                        curr_active_ids = {
                            row[0]
                            for row in db.query(Alert.id)
                            .filter(
                                Alert.apartment_id == apt_id,
                                Alert.status.in_(ACTIVE_ALERT_STATUSES),
                            )
                            .all()
                        }
                        if curr_active_ids - prev_active_ids:
                            new_alerts += 1
                    else:
                        auto_resolved += resolve_open_alerts_for_apartment(db, apt_id)
                except Exception as exc:
                    errors += 1
                    logger.warning(
                        "Tarama sırasında daire atlandı: apt=%s hata=%s",
                        apt_id,
                        getattr(exc, "detail", str(exc)),
                    )

            summary = {
                "scanned": scanned,
                "anomalies": anomalies,
                "new_alerts": new_alerts,
                "auto_resolved": auto_resolved,
                "errors": errors,
                "sim_clock": target_ts_iso,
            }
            self.last_run_at = datetime.utcnow()
            self.last_run_summary = summary
            logger.info("Tarama turu tamamlandı: %s", summary)
            return summary
        finally:
            if own_session:
                db.close()

    async def _loop(self) -> None:
        self.running = True
        logger.info(
            "Anomali tarayıcı döngüsü başlatıldı (aralık=%s sn, simülasyon=%s).",
            settings.SCAN_INTERVAL_SECONDS,
            settings.DEMO_SIMULATION,
        )
        try:
            while True:
                try:
                    await asyncio.to_thread(self.run_once)
                except Exception as exc:
                    logger.exception("Tarayıcı turunda beklenmeyen hata: %s", exc)
                await asyncio.sleep(max(1, settings.SCAN_INTERVAL_SECONDS))
        except asyncio.CancelledError:
            raise
        finally:
            self.running = False
            logger.info("Anomali tarayıcı döngüsü durduruldu.")

    def start(self) -> bool:
        """Arka plan tarayıcı görevini başlatır."""
        if self._task is not None and not self._task.done():
            return False
        self._task = asyncio.create_task(self._loop())
        self.running = True
        return True

    async def stop(self) -> bool:
        """Arka plan tarayıcı görevini güvenli şekilde durdurur."""
        if self._task is None or self._task.done():
            self.running = False
            return False
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None
        self.running = False
        return True

    def get_status(self) -> Dict[str, Any]:
        return {
            "enabled": settings.ENABLE_ANOMALY_SCANNER,
            "running": self.running,
            "simulation": settings.DEMO_SIMULATION,
            "sim_clock": self.sim_clock.strftime("%Y-%m-%dT%H:%M:%SZ") if self.sim_clock is not None else None,
            "interval_seconds": settings.SCAN_INTERVAL_SECONDS,
            "last_run_at": self.last_run_at,
            "last_run_summary": self.last_run_summary,
        }


alert_scanner = AlertScanner()
