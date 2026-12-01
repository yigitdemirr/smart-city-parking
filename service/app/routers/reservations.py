from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ..deps import current_user, get_conn, idempotency_key
from ..schemas import HoldRequest, PaymentRequest
from ..services import operations, reservations
from . import operation_response

router = APIRouter(tags=["reservations"])

Status = Literal["HELD", "CONFIRMED", "EXPIRED", "CANCELLED", "COMPLETED"]


@router.post("/reservations", status_code=201)
def hold(
    body: HoldRequest,
    request: Request,
    operation_id: UUID = Depends(idempotency_key),
    user=Depends(current_user),
    conn=Depends(get_conn),
):
    """F6 – hold a space for 10 minutes (HELD). The period is validated inside the
    operation, so a retry of an old operationId is replayed, not re-validated."""
    resp = operations.execute(
        conn,
        user_id=user["id"],
        operation_id=operation_id,
        operation_type="HOLD_SPACE",
        method="POST",
        path="/reservations",
        body=body.model_dump(mode="json", by_alias=True),
        action=reservations.hold_action(
            user_id=user["id"], operation_id=operation_id, space_id=body.space_id,
            start=body.start_time, end=body.end_time, hold_minutes=request.app.state.settings.hold_minutes,
        ),
    )
    return operation_response(resp)


@router.get("/reservations")
def history(
    status: Optional[Status] = Query(None),
    page: int = Query(1, ge=1, le=10000),
    user=Depends(current_user),
    conn=Depends(get_conn),
):
    """F9 – reservation history, newest first (authenticated read)."""
    return reservations.list_reservations(conn, user["id"], status, page)


@router.get("/reservations/{reservation_id}")
def get_one(reservation_id: UUID, user=Depends(current_user), conn=Depends(get_conn)):
    """Authoritative current state of one reservation."""
    return reservations.get_reservation(conn, user["id"], reservation_id)


@router.post("/reservations/{reservation_id}/payment")
def pay(
    reservation_id: UUID,
    body: PaymentRequest,
    operation_id: UUID = Depends(idempotency_key),
    user=Depends(current_user),
    conn=Depends(get_conn),
):
    """F7 – SIMULATED payment (no real money). Success -> CONFIRMED."""
    resp = operations.execute(
        conn,
        user_id=user["id"],
        operation_id=operation_id,
        operation_type="PAY_RESERVATION",
        method="POST",
        path=f"/reservations/{reservation_id}/payment",
        body=body.model_dump(mode="json", by_alias=True),
        action=reservations.pay_action(
            user_id=user["id"], operation_id=operation_id, reservation_id=reservation_id,
            simulate_outcome=body.simulate_outcome, method=body.method,
        ),
    )
    return operation_response(resp)


@router.post("/reservations/{reservation_id}/cancel")
def cancel(
    reservation_id: UUID,
    operation_id: UUID = Depends(idempotency_key),
    user=Depends(current_user),
    conn=Depends(get_conn),
):
    """F8 – cancel a HELD reservation, or a CONFIRMED one before its start."""
    resp = operations.execute(
        conn,
        user_id=user["id"],
        operation_id=operation_id,
        operation_type="CANCEL_RESERVATION",
        method="POST",
        path=f"/reservations/{reservation_id}/cancel",
        body=None,
        action=reservations.cancel_action(user_id=user["id"], reservation_id=reservation_id),
    )
    return operation_response(resp)
