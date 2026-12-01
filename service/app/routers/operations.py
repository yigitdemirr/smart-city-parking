from uuid import UUID

from fastapi import APIRouter, Depends

from ..deps import current_user, get_conn
from ..services import operations

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("/{operation_id}")
def operation_status(operation_id: UUID, user=Depends(current_user), conn=Depends(get_conn)):
    """F10 / UC9 – recovery after a lost response.
    200: executed, `response` is what the original call returned.
    404: never committed – resend the original request with the SAME operationId."""
    return operations.get_operation(conn, user["id"], operation_id)
