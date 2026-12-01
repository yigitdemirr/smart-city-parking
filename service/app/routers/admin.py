from uuid import UUID

from fastapi import APIRouter, Depends

from ..deps import get_conn, idempotency_key, require_admin
from ..schemas import FacilityCreate, SpaceCreate, SpaceUpdate
from ..services import admin, operations
from . import operation_response

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/facilities")
def list_facilities(_admin=Depends(require_admin), conn=Depends(get_conn)):
    """All facilities with all spaces (also inactive) and their versions."""
    return {"facilities": admin.list_facilities(conn)}


@router.post("/facilities", status_code=201)
def create_facility(
    body: FacilityCreate,
    operation_id: UUID = Depends(idempotency_key),
    user=Depends(require_admin),
    conn=Depends(get_conn),
):
    resp = operations.execute(
        conn, user_id=user["id"], operation_id=operation_id, operation_type="ADMIN_CREATE_FACILITY",
        method="POST", path="/admin/facilities", body=body.model_dump(mode="json", by_alias=True),
        action=admin.create_facility_action(name=body.name, address=body.address,
                                            latitude=body.latitude, longitude=body.longitude),
    )
    return operation_response(resp)


@router.post("/facilities/{facility_id}/spaces", status_code=201)
def create_space(
    facility_id: UUID,
    body: SpaceCreate,
    operation_id: UUID = Depends(idempotency_key),
    user=Depends(require_admin),
    conn=Depends(get_conn),
):
    resp = operations.execute(
        conn, user_id=user["id"], operation_id=operation_id, operation_type="ADMIN_UPSERT_SPACE",
        method="POST", path=f"/admin/facilities/{facility_id}/spaces",
        body=body.model_dump(mode="json", by_alias=True),
        action=admin.create_space_action(facility_id=facility_id, label=body.label,
                                         space_type=body.space_type, price_per_hour=body.price_per_hour),
    )
    return operation_response(resp)


@router.patch("/spaces/{space_id}")
def update_space(
    space_id: UUID,
    body: SpaceUpdate,
    operation_id: UUID = Depends(idempotency_key),
    user=Depends(require_admin),
    conn=Depends(get_conn),
):
    resp = operations.execute(
        conn, user_id=user["id"], operation_id=operation_id, operation_type="ADMIN_UPSERT_SPACE",
        method="PATCH", path=f"/admin/spaces/{space_id}",
        body=body.model_dump(mode="json", by_alias=True, exclude_none=True),
        action=admin.update_space_action(space_id=space_id, version=body.version,
                                         price_per_hour=body.price_per_hour, is_active=body.is_active),
    )
    return operation_response(resp)
