"""WaterWise Backend - Daire İletişim Bilgisi Güncelleme Betiği (seed_contacts.py).

Tüm daireler için 'apartments' tablosundaki email ve phone alanlarını günceller:
- email: kaymakgaye47@gmail.com (tüm daireler için)
- phone: +905301800473
Zaten gerçek bir e-posta adresi dolu olan dairelerin (.local olmayan) e-postasını ezmez.

Kullanım:
    python backend/scripts/seed_contacts.py
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent

for p in [str(PROJECT_ROOT), str(BACKEND_DIR)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from backend.app.database import SessionLocal, init_db
from backend.app.models import Apartment

CONTACT_EMAIL = "kaymakgaye47@gmail.com"
CONTACT_PHONE = "+905301800473"


def seed_contacts() -> None:
    init_db()
    db = SessionLocal()
    try:
        apartments = db.query(Apartment).order_by(Apartment.id.asc()).all()
        updated_count = 0

        for apt in apartments:
            changed = False
            is_empty_or_local = (
                not apt.email
                or not apt.email.strip()
                or apt.email.strip().lower().endswith(".local")
                or apt.email.strip().lower().startswith("kaymakgaye47+")
            )
            if is_empty_or_local:
                apt.email = CONTACT_EMAIL
                changed = True

            if not apt.phone or not apt.phone.strip():
                apt.phone = CONTACT_PHONE
                changed = True

            if changed:
                updated_count += 1

        db.commit()
        print(f"[+] Toplam {len(apartments)} daire kontrol edildi, {updated_count} daire güncellendi.")
        for apt in apartments:
            print(f"    {apt.id} | email={apt.email} | phone={apt.phone}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_contacts()
