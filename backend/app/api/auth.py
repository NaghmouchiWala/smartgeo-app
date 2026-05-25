"""
Auth API endpoints: signup, login, verification, Google OAuth, and password reset.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel, EmailStr, Field

from app.middleware.rate_limit import (
    get_client_ip,
    rate_limit_forgot_password,
    rate_limit_login,
    rate_limit_oauth_callback_ip,
    rate_limit_resend_verification,
    rate_limit_reset_password,
    rate_limit_signup,
    rate_limit_verify_email,
)
from app.services.auth import (
    CODE_TYPE_EMAIL_VERIFICATION,
    authenticate_google_user,
    authenticate_user,
    create_access_token,
    create_password_reset_code,
    create_user,
    create_verification_code,
    email_verification_required,
    get_current_user,
    get_current_user_unverified_allowed,
    reset_password_with_code,
    verify_email_code,
)
from app.services.email_service import mask_email_for_logs, send_password_reset_code, send_verification_code
from app.services.utils import get_logger


logger = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=72)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class VerifyEmailRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=6)


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(..., min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6)
    new_password: str = Field(..., min_length=6, max_length=72)


class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    email_verified: bool = False
    auth_provider: str = "email"


class AuthResponse(BaseModel):
    access_token: str
    user: UserResponse


def _verify_google_id_token(id_token_value: str, client_id: str) -> dict[str, Any]:
    return google_id_token.verify_oauth2_token(id_token_value, GoogleRequest(), client_id)


def _schedule_email(coro: Any) -> None:
    asyncio.create_task(coro)


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(req: SignupRequest, request: Request):
    await rate_limit_signup(request)

    try:
        user = create_user(name=req.name, email=req.email, password=req.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if email_verification_required() and not user.get("email_verified", False):
        code = create_verification_code(user["id"], CODE_TYPE_EMAIL_VERIFICATION)
        _schedule_email(send_verification_code(user["email"], code, user["name"]))

    token = create_access_token(user["id"])
    logger.info("User signed up: %s", mask_email_for_logs(user["email"]))
    return AuthResponse(access_token=token, user=UserResponse(**user))


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, request: Request):
    await rate_limit_login(request)

    try:
        user = authenticate_user(req.email, req.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = create_access_token(user["id"])
    logger.info("User logged in: %s", mask_email_for_logs(user["email"]))
    return AuthResponse(access_token=token, user=UserResponse(**user))


@router.get("/me", response_model=UserResponse)
def me(current_user: dict = Depends(get_current_user)):
    return UserResponse(**current_user)


@router.post("/verify-email")
async def verify_email(
    req: VerifyEmailRequest,
    request: Request,
    current_user: dict = Depends(get_current_user_unverified_allowed),
):
    await rate_limit_verify_email(request)

    if current_user.get("email_verified"):
        return {"verified": True}

    if not verify_email_code(current_user["id"], req.code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired code")
    return {"verified": True}


@router.post("/resend-verification")
async def resend_verification(current_user: dict = Depends(get_current_user_unverified_allowed)):
    if current_user.get("email_verified"):
        return {"sent": False, "message": "Already verified"}

    await rate_limit_resend_verification(current_user["id"])
    code = create_verification_code(current_user["id"], CODE_TYPE_EMAIL_VERIFICATION)
    _schedule_email(send_verification_code(current_user["email"], code, current_user["name"]))
    return {"sent": True}


@router.post("/google", response_model=AuthResponse)
async def google_auth(req: GoogleAuthRequest, request: Request):
    await rate_limit_oauth_callback_ip(get_client_ip(request))

    client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Google OAuth not configured")

    try:
        payload = _verify_google_id_token(req.id_token, client_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google token") from exc

    email = str(payload.get("email") or "").strip()
    sub = str(payload.get("sub") or "").strip()
    name = str(payload.get("name") or payload.get("given_name") or "User").strip()
    if not email or not sub or not bool(payload.get("email_verified")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Google account email not verified")

    user = authenticate_google_user(email=email, name=name, google_sub=sub)
    token = create_access_token(user["id"])
    return AuthResponse(access_token=token, user=UserResponse(**user))


@router.post("/forgot-password")
async def forgot_password(req: ForgotPasswordRequest, request: Request):
    await rate_limit_forgot_password(request)

    user, code = create_password_reset_code(req.email)
    if user and code:
        _schedule_email(send_password_reset_code(user["email"], code, user["name"]))
    return {"sent": True}


@router.post("/reset-password")
async def reset_password(req: ResetPasswordRequest, request: Request):
    await rate_limit_reset_password(request)

    if not reset_password_with_code(req.email, req.code, req.new_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired code")
    return {"success": True}
