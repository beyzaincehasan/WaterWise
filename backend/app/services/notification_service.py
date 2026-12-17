"""WaterWise Backend - Bildirim Servisi (notification_service.py).

E-posta (SMTP / Mock) ve SMS (MockSmsProvider + SmsProvider arayüzü) kanalları
üzerinden ev sahibine su tüketim uyarıları ve hatırlatmalar gönderir.
"""
from __future__ import annotations

import json
import logging
import smtplib
from abc import ABC, abstractmethod
from datetime import datetime
from email.message import EmailMessage
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import Alert, Apartment, Notification

logger = logging.getLogger("waterwise.notifications")

RISK_LABELS = {
    "low": "DÜŞÜK",
    "medium": "ORTA - Sarı Uyarı",
    "high": "YÜKSEK - Kırmızı Uyarı",
}


class EmailProvider(ABC):
    """E-posta sağlayıcı soyutlaması."""

    @abstractmethod
    def send(self, recipient: str, subject: str, body: str) -> str:
        """E-posta gönderir; 'sent', 'mock' veya 'failed' durumunu döndürür."""


class SmtpEmailProvider(EmailProvider):
    """smtplib tabanlı SMTP (Gmail uyumlu) e-posta sağlayıcısı.

    SMTP ayarları boşsa gerçek gönderim yerine konsola/loga yazar ve 'mock' döner.
    """

    def send(self, recipient: str, subject: str, body: str) -> str:
        if not (settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD and settings.FROM_EMAIL):
            logger.info(
                "[MOCK EMAIL] Kime: %s | Konu: %s\n%s",
                recipient,
                subject,
                body,
            )
            return "mock"

        if recipient.endswith(".local"):
            logger.info(
                "[MOCK EMAIL - Yerel Adres] Kime: %s | Konu: %s\n%s",
                recipient,
                subject,
                body,
            )
            return "mock"

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.FROM_EMAIL
        msg["To"] = recipient
        msg.set_content(body)

        try:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
                if settings.SMTP_USE_TLS:
                    server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.send_message(msg)
            logger.info("[EMAIL SENT] Kime: %s | Konu: %s", recipient, subject)
            return "sent"
        except Exception as exc:
            logger.exception("[EMAIL FAILED] Kime: %s | Hata: %s", recipient, exc)
            return "failed"


class SmsProvider(ABC):
    """İleride Netgsm/Twilio eklenebilmesi için SMS sağlayıcı arayüzü."""

    @abstractmethod
    def send(self, recipient: str, message: str) -> str:
        """SMS gönderir; 'sent', 'mock' veya 'failed' durumunu döndürür."""


class MockSmsProvider(SmsProvider):
    """Gerçek SMS servisi bağlanmadan konsola yazdıran mock sağlayıcı."""

    def send(self, recipient: str, message: str) -> str:
        logger.info("[MOCK SMS] Kime: %s | Mesaj: %s", recipient, message)
        return "mock"


class NotificationService:
    """E-posta ve SMS bildirimlerini yöneten ve veritabanına kaydeden servis."""

    def __init__(
        self,
        email_provider: Optional[EmailProvider] = None,
        sms_provider: Optional[SmsProvider] = None,
    ) -> None:
        self.email_provider = email_provider or SmtpEmailProvider()
        self.sms_provider = sms_provider or MockSmsProvider()

    def send_email(
        self,
        db: Session,
        alert_id: int,
        recipient: str,
        subject: str,
        message: str,
    ) -> Notification:
        delivery_status = self.email_provider.send(recipient, subject, message)
        record = Notification(
            alert_id=alert_id,
            channel="email",
            recipient=recipient,
            message=message,
            status=delivery_status,
            sent_at=datetime.utcnow(),
        )
        db.add(record)
        db.flush()
        return record

    def send_sms(
        self,
        db: Session,
        alert_id: int,
        recipient: str,
        message: str,
    ) -> Notification:
        delivery_status = self.sms_provider.send(recipient, message)
        record = Notification(
            alert_id=alert_id,
            channel="sms",
            recipient=recipient,
            message=message,
            status=delivery_status,
            sent_at=datetime.utcnow(),
        )
        db.add(record)
        db.flush()
        return record

    def build_alert_message(
        self,
        alert: Alert,
        is_reminder: bool = False,
    ) -> tuple[str, str]:
        """Uyarı detaylarından Türkçe konu ve mesaj metni üretir."""
        details = {}
        if alert.anomaly_details:
            try:
                details = json.loads(alert.anomaly_details)
            except (TypeError, json.JSONDecodeError):
                details = {}

        apt_id = alert.apartment_id
        when = details.get("timestamp_local") or details.get("timestamp") or str(alert.created_at)
        consumption = details.get("consumption_liters")
        normal = details.get("normal_consumption_liters")
        fixture = details.get("fixture") or details.get("attached_to")
        room = details.get("room_type")

        location_parts = [p for p in [room, fixture] if p]
        location_text = " / ".join(location_parts) if location_parts else "Genel Daire Hattı"

        if consumption is not None and normal is not None and normal > 0:
            diff = round(float(consumption) - float(normal), 1)
            ratio = round(float(consumption) / float(normal), 2)
            if diff > 0:
                excess_text = (
                    f"{consumption:.1f} L tüketim (normalin {ratio}x katı, {diff:.1f} L fazla; "
                    f"normal ortalama: {normal:.1f} L)"
                )
            else:
                # Skor kaynaklı uyarı: miktar normal, ancak kullanım örüntüsü olağandışı
                excess_text = (
                    f"{consumption:.1f} L tüketim (miktar normal seviyede; normal ortalama: "
                    f"{normal:.1f} L). Ancak kullanım zamanı/örüntüsü dairenin geçmiş "
                    f"alışkanlıklarından farklı."
                )
        elif consumption is not None:
            excess_text = f"{consumption:.1f} L tüketim tespit edildi"
        else:
            excess_text = "Olağandışı su tüketimi tespit edildi"

        base_url = settings.APP_BASE_URL.rstrip("/")
        respond_url = f"{base_url}/respond/{alert.response_token}"

        risk_text = RISK_LABELS.get(alert.risk_level, alert.risk_level.upper())
        score = details.get("anomaly_score")
        score_text = f" (anomali skoru: {float(score):.2f})" if score is not None else ""
        reason = details.get("message")

        prefix = "[HATIRLATMA] " if is_reminder else ""
        # Uyarı numarası konuyu benzersiz yapar; aksi halde Gmail aynı dairenin eski
        # (artık geçersiz bağlantılı) mailleriyle tek konuşmada birleştirir.
        subject = f"{prefix}WaterWise Su Uyarısı #{alert.id} - {apt_id} ({risk_text})"

        body = (
            f"{prefix}WaterWise Anormal Su Tüketimi Bildirimi\n"
            f"- Daire: {apt_id}\n"
            f"- Konum / Cihaz: {location_text}\n"
            f"- Zaman: {when}\n"
            f"- Tüketim Durumu: {excess_text}\n"
            + (f"- Tespit Nedeni: {reason}\n" if reason else "")
            + f"- Risk Seviyesi: {risk_text}{score_text}\n"
            f"- Yanıt Bağlantısı: {respond_url}\n"
            f"Lütfen kontrol edip yukarıdaki bağlantıdan durumunuzu bildirin."
        )
        return subject, body

    def send_alert_notification(
        self,
        db: Session,
        alert: Alert,
        apartment: Optional[Apartment] = None,
        is_reminder: bool = False,
    ) -> list[Notification]:
        """Ev sahibine e-posta ve SMS kanallarından uyarı bildirimi gönderir."""
        if apartment is None:
            apartment = db.query(Apartment).filter(Apartment.id == alert.apartment_id).first()

        email_recipient = (
            apartment.email
            if apartment and apartment.email
            else f"{alert.apartment_id.lower()}@waterwise.local"
        )
        phone_recipient = (
            apartment.phone
            if apartment and apartment.phone
            else "+905000000000"
        )

        subject, body = self.build_alert_message(alert, is_reminder=is_reminder)
        notifications = [
            self.send_email(db, alert.id, email_recipient, subject, body),
            self.send_sms(db, alert.id, phone_recipient, body),
        ]
        return notifications


notification_service = NotificationService()
