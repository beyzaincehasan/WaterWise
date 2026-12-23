"""WaterWise Backend - Daire Yönetimi ve Listeleme (Apartments Router)."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import User
from backend.app.schemas import ApartmentListItem
from backend.app.services.auth_service import check_apartment_access, get_current_user, is_admin
from backend.app.services.consumption_service import get_apartments_list

router = APIRouter(prefix="/apartments", tags=["Daireler"])


@router.get(
    "",
    response_model=List[ApartmentListItem],
    summary="Kayıtlı Daire Listesi",
    description="Sistemdeki 28 dairenin listesini, küme bilgilerini ve normal tüketim aralıklarını döndürür.",
)
def list_apartments(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ApartmentListItem]:
    apts = get_apartments_list(db)
    if is_admin(user):
        return apts
    return [a for a in apts if a.id == user.apartment_id]


@router.get(
    "/{apartment_id}",
    response_model=ApartmentListItem,
    summary="Tek Daire Bilgisi",
    description="Belirtilen dairenin profilini ve temel bilgilerini getirir.",
)
def get_apartment(
    apartment_id: str = Path(..., description="Daire kimliği (ör. APT_011)"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApartmentListItem:
    check_apartment_access(user, apartment_id)
    apts = get_apartments_list(db)
    for apt in apts:
        if apt.id == apartment_id:
            return apt
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"'{apartment_id}' dairesi bulunamadı.",
    )

