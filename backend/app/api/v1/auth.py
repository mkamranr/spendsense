from fastapi import APIRouter, Request, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.core.config import get_settings
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.services import auth_service
from app.services.auth_service import IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "ss_refresh"
COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, tokens: IssuedTokens) -> TokenResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="strict",
        path=COOKIE_PATH,
        expires=tokens.refresh_expires,
    )
    return TokenResponse(access_token=tokens.access_token, expires_in=tokens.expires_in)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(data: RegisterRequest, db: DbSession, response: Response) -> TokenResponse:
    user = auth_service.register(db, data)
    return _set_refresh_cookie(response, auth_service.issue_tokens(db, user.id))


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, db: DbSession, request: Request, response: Response) -> TokenResponse:
    client = request.client.host if request.client else "unknown"
    user = auth_service.authenticate(db, data.email, data.password, client)
    return _set_refresh_cookie(response, auth_service.issue_tokens(db, user.id))


@router.post("/refresh", response_model=TokenResponse)
def refresh(db: DbSession, request: Request, response: Response) -> TokenResponse:
    tokens = auth_service.rotate_refresh_token(db, request.cookies.get(REFRESH_COOKIE))
    return _set_refresh_cookie(response, tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(db: DbSession, request: Request, response: Response) -> None:
    auth_service.logout(db, request.cookies.get(REFRESH_COOKIE))
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
