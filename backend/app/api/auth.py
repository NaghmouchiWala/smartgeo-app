"""
Auth API endpoints: signup, login.

Sprint 4: MVP endpoints for demo.
"""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field
from fastapi import APIRouter, HTTPException, status, Depends, Request

from app.services.auth import (
    create_user,
    authenticate_user,
    create_access_token,
    get_current_user,
)
from app.services.utils import get_logger
from app.middleware.rate_limit import rate_limit_login, rate_limit_signup


logger = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# Request/Response models
# ---------------------------------------------------------------------------
class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=72)  # bcrypt limit


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class UserResponse(BaseModel):
    id: str
    name: str
    email: str


class AuthResponse(BaseModel):
    access_token: str
    user: UserResponse


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(req: SignupRequest, request: Request):
    """
    Create a new user account.
    Returns access token and user info.
    """
    await rate_limit_signup(request)

    try:
        user = create_user(
            name=req.name,
            email=req.email,
            password=req.password,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )
    
    token = create_access_token(user["id"])
    logger.info(f"User signed up: {user['email']}")
    
    return AuthResponse(
        access_token=token,
        user=UserResponse(**user),
    )


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, request: Request):
    """
    Authenticate user and return access token.
    
    Rate limited: 10 attempts per minute per IP (anti brute-force).
    """
    # Rate limit check (anti brute-force)
    await rate_limit_login(request)
    
    user = authenticate_user(req.email, req.password)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    
    token = create_access_token(user["id"])
    logger.info(f"User logged in: {user['email']}")
    
    return AuthResponse(
        access_token=token,
        user=UserResponse(**user),
    )


@router.get("/me", response_model=UserResponse)
def me(current_user: dict = Depends(get_current_user)):
    """
    Get current authenticated user info.
    Requires: Authorization: Bearer <token>
    """
    return UserResponse(**current_user)
