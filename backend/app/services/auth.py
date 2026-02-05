"""
Authentication service: users, password hashing, JWT tokens.

Sprint 4: MVP auth for demo purposes.
Future: add email verification, password reset, OAuth providers.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone, timedelta
from typing import Optional

from passlib.context import CryptContext
from jose import jwt, JWTError
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.mongo import get_db
from app.services.env import is_prod_env
from app.services.utils import get_logger
from app.services.log_context import set_user_id


logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-secret-change-in-prod")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24 * 7  # 1 week

USERS_COLLECTION = "users"

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

if is_prod_env():
    # Hard fail if secret is missing or left at the development default.
    if not os.getenv("JWT_SECRET_KEY") or SECRET_KEY == "dev-secret-change-in-prod":
        raise RuntimeError("JWT_SECRET_KEY must be set to a strong value when ENV=production")


def _col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[USERS_COLLECTION]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Password utils
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    # bcrypt has a 72-byte limit. Truncate password to be safe.
    password_bytes = password.encode('utf-8')[:72]
    password_safe = password_bytes.decode('utf-8', errors='ignore')
    return pwd_context.hash(password_safe)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


# ---------------------------------------------------------------------------
# JWT utils
# ---------------------------------------------------------------------------
def create_access_token(user_id: str, expires_delta: Optional[timedelta] = None) -> str:
    expire = _utc_now() + (expires_delta or timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS))
    to_encode = {
        "sub": user_id,
        "exp": int(expire.timestamp()),  # int for max compatibility
        "iat": int(_utc_now().timestamp()),
    }
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Decode and validate JWT. Returns payload or None if invalid."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        return None


# ---------------------------------------------------------------------------
# User CRUD
# ---------------------------------------------------------------------------
def get_user_by_email(email: str, db: Optional[Database] = None) -> dict | None:
    doc = _col(db).find_one({"email": email.lower().strip()})
    if not doc:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def get_user_by_id(user_id: str, db: Optional[Database] = None) -> dict | None:
    from bson import ObjectId
    from bson.errors import InvalidId
    
    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        return None
    
    doc = _col(db).find_one({"_id": oid})
    if not doc:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


def create_user(
    name: str,
    email: str,
    password: str,
    db: Optional[Database] = None,
) -> dict:
    """
    Create a new user. Raises ValueError if email already exists.
    Returns the created user dict (without password_hash).
    """
    email_clean = email.lower().strip()
    
    # Check if email exists
    if get_user_by_email(email_clean, db=db):
        raise ValueError("Email already registered")
    
    now = _utc_now()
    doc = {
        "name": name.strip(),
        "email": email_clean,
        "password_hash": hash_password(password),
        "created_at": now,
        "updated_at": now,
    }
    
    result = _col(db).insert_one(doc)
    
    logger.info(f"Created user: {email_clean}")
    
    return {
        "id": str(result.inserted_id),
        "name": doc["name"],
        "email": doc["email"],
    }


def authenticate_user(email: str, password: str, db: Optional[Database] = None) -> dict | None:
    """
    Authenticate user by email/password.
    Returns user dict (without password_hash) or None if invalid.
    """
    user = _col(db).find_one({"email": email.lower().strip()})
    if not user:
        return None
    
    if not verify_password(password, user["password_hash"]):
        return None
    
    return {
        "id": str(user["_id"]),
        "name": user["name"],
        "email": user["email"],
    }


# ---------------------------------------------------------------------------
# FastAPI Dependency: get current user from token
# ---------------------------------------------------------------------------
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict:
    """
    FastAPI dependency to extract and validate JWT from Authorization header.
    Returns user dict or raises 401.
    
    Usage:
        @router.get("/me")
        def me(user: dict = Depends(get_current_user)):
            return user
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = credentials.credentials
    payload = decode_access_token(token)
    
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )
    
    user = get_user_by_id(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    # Store in request context for logging/correlation.
    set_user_id(user_id)
    return user
