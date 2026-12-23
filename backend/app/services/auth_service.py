"""WaterWise Backend - Kimlik Doğrulama Servisi (auth_service.py).

- Şifreler PBKDF2-SHA256 (rastgele tuz, 200.000 tur) ile özetlenip `users` tablosunda saklanır;
  düz metin şifre veritabanında asla tutulmaz.
- Oturum token'ı HMAC-SHA256 ile imzalanmış, süreli bir değerdir (ek kütüphane gerektirmez).
- `ensure_default_users` açılışta yönetici hesabını ve her daire için bir sakin hesabını
  (kullanıcı adı = daire adı, ör. APT_011) eksikse oluşturur. Yeni üretilen şifreler
  `settings.CREDENTIALS_FILE` dosyasına yazılır.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime
from typing import List, Optional, Tuple

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import BACKEND_DIR, settings
from backend.app.database import get_db
from backend.app.models import Apartment, User

logger = logging.getLogger("waterwise.auth")

ROLE_ADMIN = "admin"
ROLE_RESIDENT = "resident"

_PBKDF2_ITERATIONS = 200_000
_SECRET_FILE = BACKEND_DIR / ".auth_secret"
# Karışıklık yaratan karakterler (0/O, 1/l/I) çıkarılmış şifre alfabesi
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"

_cached_secret: Optional[bytes] = None


# ---------------------------------------------------------------------------
# Şifre özetleme
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iterations, salt_hex, digest_hex = stored_hash.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
    )
    return hmac.compare_digest(digest.hex(), digest_hex)


def generate_password(length: int = 8) -> str:
    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))


# ---------------------------------------------------------------------------
# Oturum token'ı
# ---------------------------------------------------------------------------
def _secret_key() -> bytes:
    global _cached_secret
    if settings.AUTH_SECRET_KEY:
        return settings.AUTH_SECRET_KEY.encode("utf-8")
    if _cached_secret is None:
        if _SECRET_FILE.exists():
            _cached_secret = _SECRET_FILE.read_text(encoding="utf-8").strip().encode("utf-8")
        else:
            value = secrets.token_urlsafe(48)
            _SECRET_FILE.write_text(value, encoding="utf-8")
            _cached_secret = value.encode("utf-8")
    return _cached_secret


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_access_token(user: User, now: Optional[float] = None) -> Tuple[str, int]:
    """İmzalı token ve geçerlilik süresini (saniye) döndürür."""
    now = now or time.time()
    ttl = settings.AUTH_TOKEN_HOURS * 3600
    payload = {"uid": user.id, "role": user.role, "exp": int(now + ttl)}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64(hmac.new(_secret_key(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}", ttl


def decode_access_token(token: str) -> Optional[dict]:
    try:
        body, sig = token.split(".")
        expected = _b64(hmac.new(_secret_key(), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < time.time():
        return None
    return payload


# ---------------------------------------------------------------------------
# Kullanıcı işlemleri
# ---------------------------------------------------------------------------
def normalize_username(username: str) -> str:
    """Daire adları büyük/küçük harf duyarsız: 'apt_011' -> 'APT_011'. Admin adı olduğu gibi kalır."""
    name = username.strip()
    if name.lower().startswith("apt_"):
        return name.upper()
    return name


def authenticate(db: Session, username: str, password: str) -> Optional[User]:
    user = db.query(User).filter(User.username == normalize_username(username)).first()
    if user is None or not verify_password(password, user.password_hash):
        return None
    user.last_login_at = datetime.utcnow()
    db.commit()
    return user


def ensure_default_users(db: Session) -> List[Tuple[str, str]]:
    """Eksik yönetici ve daire hesaplarını oluşturur; yeni (kullanıcı adı, şifre) çiftlerini döndürür."""
    created: List[Tuple[str, str, str]] = []

    if db.query(User).filter(User.role == ROLE_ADMIN).first() is None:
        db.add(
            User(
                username=settings.ADMIN_USERNAME,
                password_hash=hash_password(settings.ADMIN_PASSWORD),
                role=ROLE_ADMIN,
            )
        )
        created.append((settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD, "Yönetici"))

    existing = {u.username for u in db.query(User.username).all()}
    for (apt_id,) in db.query(Apartment.id).order_by(Apartment.id.asc()).all():
        if apt_id in existing:
            continue
        password = generate_password()
        db.add(
            User(
                username=apt_id,
                password_hash=hash_password(password),
                role=ROLE_RESIDENT,
                apartment_id=apt_id,
            )
        )
        created.append((apt_id, password, "Daire"))

    if not created:
        return []

    db.commit()
    _append_credentials_file(created)
    logger.info(
        "%d yeni giriş hesabı oluşturuldu; şifreler %s dosyasına yazıldı.",
        len(created),
        settings.CREDENTIALS_FILE,
    )
    return [(u, p) for u, p, _ in created]


def _append_credentials_file(rows: List[Tuple[str, str, str]]) -> None:
    path = settings.CREDENTIALS_FILE
    is_new = not path.exists()
    with path.open("a", encoding="utf-8") as fh:
        if is_new:
            fh.write(
                "WaterWise giriş bilgileri (otomatik oluşturuldu)\n"
                "Bu dosya git'e eklenmez. Şifreler veritabanında yalnızca özet (hash) olarak saklanır;\n"
                "bu dosyayı kaybederseniz şifre sıfırlamak için: python -m backend.scripts.reset_password <kullanici>\n\n"
                f"{'Kullanıcı adı':<16}{'Şifre':<16}Tür\n"
                f"{'-' * 15:<16}{'-' * 15:<16}{'-' * 8}\n"
            )
        fh.write(f"# {datetime.now():%Y-%m-%d %H:%M} tarihinde eklendi\n")
        for username, password, kind in rows:
            fh.write(f"{username:<16}{password:<16}{kind}\n")


# ---------------------------------------------------------------------------
# FastAPI bağımlılıkları
# ---------------------------------------------------------------------------
def get_current_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Oturum bulunamadı veya süresi doldu. Lütfen tekrar giriş yapın.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not authorization or not authorization.lower().startswith("bearer "):
        raise unauthorized
    payload = decode_access_token(authorization.split(" ", 1)[1].strip())
    if payload is None:
        raise unauthorized
    user = db.query(User).filter(User.id == payload.get("uid")).first()
    if user is None:
        raise unauthorized
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu işlem yalnızca yönetici hesabıyla yapılabilir.",
        )
    return user


def is_admin(user: User) -> bool:
    return user.role == ROLE_ADMIN


def check_apartment_access(user: User, apartment_id: Optional[str]) -> None:
    """Sakin hesabı başka bir dairenin verisine erişmeye çalışırsa 403 döndürür."""
    if is_admin(user):
        return
    if apartment_id != user.apartment_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Yalnızca kendi dairenizin bilgilerini görüntüleyebilirsiniz.",
        )


def scoped_apartment_filter(user: User, requested: Optional[str]) -> Optional[str]:
    """Liste endpoint'leri için daire filtresi: sakin her zaman kendi dairesiyle sınırlanır."""
    if is_admin(user):
        return requested
    if requested and requested != user.apartment_id:
        check_apartment_access(user, requested)
    return user.apartment_id
