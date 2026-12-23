"""Bir hesabın şifresini sıfırlar.

Kullanım (proje kök dizininden):
    python -m backend.scripts.reset_password APT_011            # rastgele yeni şifre üretir
    python -m backend.scripts.reset_password admin YeniSifre123  # belirtilen şifreyi atar
"""
from __future__ import annotations

import sys

from backend.app.database import SessionLocal, init_db
from backend.app.models import User
from backend.app.services.auth_service import generate_password, hash_password, normalize_username


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    username = normalize_username(sys.argv[1])
    password = sys.argv[2] if len(sys.argv) > 2 else generate_password()

    init_db()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if user is None:
            print(f"'{username}' adlı hesap bulunamadı.")
            return 1
        user.password_hash = hash_password(password)
        db.commit()
    finally:
        db.close()

    print(f"Kullanıcı: {username}\nYeni şifre: {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
