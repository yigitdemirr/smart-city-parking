from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..deps import current_user, get_conn
from ..schemas import LoginRequest, RegisterRequest
from ..security import create_token
from ..services import users

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
def register(body: RegisterRequest, conn=Depends(get_conn)):
    """F1. A lost response + retry gives 409 EMAIL_TAKEN (NS-02): the app then offers login."""
    return JSONResponse(status_code=201, content=users.register(conn, body.email, body.password, body.display_name))


@router.post("/login")
def login(body: LoginRequest, request: Request, conn=Depends(get_conn)):
    """F2. Stateless JWT (1 h). Logout = the app forgets the token."""
    user = users.authenticate(conn, body.email, body.password)
    settings = request.app.state.settings
    token = create_token(user["id"], user["role"], settings.jwt_secret, settings.jwt_ttl_seconds)
    return {
        "accessToken": token,
        "tokenType": "Bearer",
        "expiresIn": settings.jwt_ttl_seconds,
        "user": users.public_user(user),
    }


@router.get("/me")
def me(user=Depends(current_user)):
    return {"user": users.public_user(user)}
