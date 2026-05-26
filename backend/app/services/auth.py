"""
Authentication service: users, password hashing, JWT tokens, and auth flows.
"""
from __future__ import annotations

import os
import secrets
from datetime import timedelta
from typing import Any, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import InvalidTokenError as JWTError
from passlib.context import CryptContext
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.env import is_prod_env
from app.services.email_service import mask_email_for_logs
from app.services.log_context import set_user_id
from app.services.mongo import get_db
from app.services.utils import get_logger, utc_now


logger = get_logger(__name__)

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-secret-change-in-prod")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24 * 7

USERS_COLLECTION = "users"
VERIFICATION_CODES_COLLECTION = "verification_codes"
CODE_TYPE_EMAIL_VERIFICATION = "email_verification"
CODE_TYPE_PASSWORD_RESET = "password_reset"
CODE_TTL_MINUTES = 10

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

if is_prod_env():
    if not os.getenv("JWT_SECRET_KEY") or SECRET_KEY == "dev-secret-change-in-prod":
        raise RuntimeError("JWT_SECRET_KEY must be set to a strong value when ENV=production")


def _users_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[USERS_COLLECTION]


def _verification_codes_col(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[VERIFICATION_CODES_COLLECTION]


def _parse_object_id(value: str | ObjectId) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(str(value))
    except (InvalidId, TypeError) as exc:
        raise ValueError("Invalid object id") from exc


def _serialize_user(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "name": str(doc.get("name") or ""),
        "email": str(doc.get("email") or ""),
        "email_verified": bool(doc.get("email_verified", False)),
        "auth_provider": str(doc.get("auth_provider") or "email"),
    }


def email_verification_required() -> bool:
    raw = os.getenv("AUTH_ENFORCE_EMAIL_VERIFICATION", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")[:72]
    password_safe = password_bytes.decode("utf-8", errors="ignore")
    return pwd_context.hash(password_safe)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: str, expires_delta: Optional[timedelta] = None) -> str:
    expire = utc_now() + (expires_delta or timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS))
    payload = {
        "sub": user_id,
        "exp": int(expire.timestamp()),
        "iat": int(utc_now().timestamp()),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None


def get_user_by_email(email: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    doc = _users_col(db).find_one({"email": email.lower().strip()})
    if not doc:
        return None
    return _serialize_user(doc)


def get_user_by_id(user_id: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    try:
        oid = _parse_object_id(user_id)
    except ValueError:
        return None
    doc = _users_col(db).find_one({"_id": oid})
    if not doc:
        return None
    return _serialize_user(doc)


def create_user(
    name: str,
    email: str,
    password: str,
    db: Optional[Database] = None,
    *,
    email_verified: bool | None = None,
    auth_provider: str = "email",
    google_sub: str | None = None,
) -> dict[str, Any]:
    email_clean = email.lower().strip()
    if get_user_by_email(email_clean, db=db):
        raise ValueError("Email already registered")

    now = utc_now()
    verified = (not email_verification_required()) if email_verified is None else bool(email_verified)
    doc: dict[str, Any] = {
        "name": name.strip(),
        "email": email_clean,
        "password_hash": hash_password(password) if password else None,
        "email_verified": verified,
        "email_verified_at": now if verified else None,
        "auth_provider": auth_provider,
        "created_at": now,
        "updated_at": now,
    }
    if google_sub:
        doc["google_sub"] = google_sub
    result = _users_col(db).insert_one(doc)
    doc["_id"] = result.inserted_id
    logger.info("Created user: %s", mask_email_for_logs(email_clean))
    return _serialize_user(doc)


def authenticate_user(email: str, password: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    user = _users_col(db).find_one({"email": email.lower().strip()})
    if not user:
        return None

    password_hash = user.get("password_hash")
    if not password_hash:
        raise ValueError("This account uses Google sign-in. Please sign in with Google.")

    if not verify_password(password, str(password_hash)):
        return None
    return _serialize_user(user)


def authenticate_google_user(email: str, name: str, google_sub: str, db: Optional[Database] = None) -> dict[str, Any]:
    email_clean = email.lower().strip()
    now = utc_now()

    user = _users_col(db).find_one({"google_sub": google_sub}) or _users_col(db).find_one({"email": email_clean})
    if user:
        update_fields: dict[str, Any] = {"updated_at": now}
        if not user.get("google_sub"):
            update_fields["google_sub"] = google_sub
        if not user.get("email_verified", False):
            update_fields["email_verified"] = True
            update_fields["email_verified_at"] = now
        if not user.get("auth_provider"):
            update_fields["auth_provider"] = "google" if not user.get("password_hash") else "email"
        if update_fields:
            _users_col(db).update_one({"_id": user["_id"]}, {"$set": update_fields})
            user.update(update_fields)
        return _serialize_user(user)

    return create_user(
        name=name,
        email=email_clean,
        password="",
        db=db,
        email_verified=True,
        auth_provider="google",
        google_sub=google_sub,
    )


def _generate_otp_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def revoke_verification_codes(user_id: str, code_type: str, db: Optional[Database] = None) -> None:
    try:
        oid = _parse_object_id(user_id)
    except ValueError:
        return
    _verification_codes_col(db).delete_many({"user_id": oid, "type": code_type})


def create_verification_code(
    user_id: str,
    code_type: str = CODE_TYPE_EMAIL_VERIFICATION,
    db: Optional[Database] = None,
) -> str:
    oid = _parse_object_id(user_id)
    revoke_verification_codes(str(oid), code_type, db=db)
    code = _generate_otp_code()
    now = utc_now()
    _verification_codes_col(db).insert_one(
        {
            "user_id": oid,
            "code": code,
            "type": code_type,
            "created_at": now,
            "expires_at": now + timedelta(minutes=CODE_TTL_MINUTES),
        }
    )
    return code


def _consume_verification_code(
    user_id: str,
    code: str,
    code_type: str,
    db: Optional[Database] = None,
) -> bool:
    oid = _parse_object_id(user_id)
    doc = _verification_codes_col(db).find_one_and_delete(
        {
            "user_id": oid,
            "code": str(code).strip(),
            "type": code_type,
            "expires_at": {"$gt": utc_now()},
        }
    )
    return doc is not None


def verify_email_code(user_id: str, code: str, db: Optional[Database] = None) -> bool:
    if not _consume_verification_code(user_id, code, CODE_TYPE_EMAIL_VERIFICATION, db=db):
        return False
    _users_col(db).update_one(
        {"_id": _parse_object_id(user_id)},
        {"$set": {"email_verified": True, "email_verified_at": utc_now(), "updated_at": utc_now()}},
    )
    return True


def reset_password_with_code(email: str, code: str, new_password: str, db: Optional[Database] = None) -> bool:
    user_doc = _users_col(db).find_one({"email": email.lower().strip()})
    if not user_doc:
        return False
    user_id = str(user_doc["_id"])
    if not _consume_verification_code(user_id, code, CODE_TYPE_PASSWORD_RESET, db=db):
        return False

    _users_col(db).update_one(
        {"_id": user_doc["_id"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "updated_at": utc_now(),
            }
        },
    )
    return True


def create_password_reset_code(email: str, db: Optional[Database] = None) -> tuple[dict[str, Any] | None, str | None]:
    user_doc = _users_col(db).find_one({"email": email.lower().strip()})
    if not user_doc:
        return None, None
    code = create_verification_code(str(user_doc["_id"]), CODE_TYPE_PASSWORD_RESET, db=db)
    return _serialize_user(user_doc), code


_bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_current_user(
    credentials: HTTPAuthorizationCredentials | None,
    *,
    allow_unverified: bool,
) -> dict[str, Any]:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

    user = get_user_by_id(str(user_id))
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    if email_verification_required() and not allow_unverified and not user.get("email_verified", False):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="email_not_verified")

    set_user_id(str(user_id))
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    return _resolve_current_user(credentials, allow_unverified=False)


def get_current_user_unverified_allowed(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    return _resolve_current_user(credentials, allow_unverified=True)
