"""WaterWise Backend - Giriş ve Hesap Endpoint'leri (auth.py)."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import User
from backend.app.schemas import (
    LoginRequest,
    LoginResponse,
    PasswordChangeRequest,
    UserInfo,
    UserListItem,
)
from backend.app.services.auth_service import (
    authenticate,
    create_access_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Giriş"])


def _user_info(user: User) -> UserInfo:
    return UserInfo(username=user.username, role=user.role, apartment_id=user.apartment_id)


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Giriş Yap",
    description="Daire sakinleri kullanıcı adı olarak daire adını (ör. APT_011), yönetici ise yönetici adını kullanır.",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    user = authenticate(db, payload.username, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kullanıcı adı veya şifre hatalı.",
        )
    token, ttl = create_access_token(user)
    return LoginResponse(access_token=token, expires_in=ttl, user=_user_info(user))


@router.get("/me", response_model=UserInfo, summary="Oturumdaki Kullanıcı")
def me(user: User = Depends(get_current_user)) -> UserInfo:
    return _user_info(user)


@router.post("/change-password", response_model=UserInfo, summary="Şifre Değiştir")
def change_password(
    payload: PasswordChangeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserInfo:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mevcut şifre hatalı.")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return _user_info(user)


@router.get(
    "/users",
    response_model=List[UserListItem],
    summary="Hesapları Listele (Yönetici)",
)
def list_users(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[UserListItem]:
    users = db.query(User).order_by(User.role.asc(), User.username.asc()).all()
    return [
        UserListItem(
            username=u.username,
            role=u.role,
            apartment_id=u.apartment_id,
            created_at=u.created_at,
            last_login_at=u.last_login_at,
        )
        for u in users
    ]
