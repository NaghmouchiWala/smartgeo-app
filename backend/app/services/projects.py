"""
Projects service: multi-project support with user isolation.

Sprint 4: MVP project scoping for SaaS.
"""
from __future__ import annotations

from datetime import datetime, timezone
from ipaddress import ip_address
from typing import Optional
from urllib.parse import urlparse

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.services.mongo import get_db
from app.services.utils import get_logger, validate_object_id, normalize_url
from app.services.log_context import set_project_id
from app.services.ssrf import assert_safe_public_http_url


logger = get_logger(__name__)

COLLECTION = "projects"


def _col(db: Optional[Database] = None):
    database = db if db is not None else get_db()
    return database[COLLECTION]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_base_url(url: str) -> str:
    """
    Normalize base URL for project creation.
    Uses centralized normalize_url for consistency with page storage.
    
    Additional validation:
    - Ensures domain exists
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("URL is required")

    candidate = raw
    if not candidate.startswith(("http://", "https://")):
        candidate = f"https://{candidate}"

    parsed_candidate = urlparse(candidate)
    scheme = (parsed_candidate.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError("URL must start with http:// or https://")

    hostname = parsed_candidate.hostname
    if not hostname or "." not in hostname:
        raise ValueError(f"Invalid URL: missing domain in '{url}'")

    if hostname.lower() == "localhost":
        raise ValueError("Unsafe URL: localhost is not allowed")

    host_ip = None
    try:
        host_ip = ip_address(hostname)
    except ValueError:
        # Hostname is not a direct IP literal: keep flow.
        host_ip = None

    if host_ip is not None and (
        host_ip.is_private
        or host_ip.is_loopback
        or host_ip.is_link_local
        or host_ip.is_multicast
        or host_ip.is_reserved
        or host_ip.is_unspecified
    ):
        raise ValueError(f"Unsafe URL: private or local IP '{hostname}' is not allowed")

    # Keep production-grade SSRF checks (DNS resolution + public IP validation).
    try:
        assert_safe_public_http_url(candidate)
    except ValueError as e:
        raise ValueError(f"Unsafe URL: {e}")

    return normalize_url(candidate)


def create_project(
    owner_user_id: str,
    name: str,
    base_url: str,
    db: Optional[Database] = None,
) -> dict:
    """
    Create a new project for a user.
    
    Args:
        owner_user_id: User ID (from JWT)
        name: Project display name
        base_url: Website URL (will be normalized)
    
    Returns:
        Project dict with id, name, base_url, etc.
    
    Raises:
        ValueError: If duplicate (owner_user_id, base_url)
    """
    # Validate owner_user_id is valid ObjectId format
    validate_object_id(owner_user_id, "owner_user_id")
    
    normalized_url = normalize_base_url(base_url)
    now = _utc_now()
    
    doc = {
        "name": name.strip(),
        "base_url": normalized_url,
        "owner_user_id": owner_user_id,  # Store as string for simplicity
        "created_at": now,
        "updated_at": now,
    }
    
    try:
        result = _col(db).insert_one(doc)
    except DuplicateKeyError:
        raise ValueError(f"Project with URL '{normalized_url}' already exists")
    
    logger.info(f"Created project: {doc['name']} ({normalized_url}) for user {owner_user_id}")
    
    return {
        "id": str(result.inserted_id),
        "name": doc["name"],
        "base_url": doc["base_url"],
        "owner_user_id": doc["owner_user_id"],
        "created_at": doc["created_at"],
        "updated_at": doc["updated_at"],
    }


def list_projects_for_user(user_id: str, db: Optional[Database] = None) -> list[dict]:
    """
    Get all projects owned by a user, newest first.
    """
    validate_object_id(user_id, "user_id")
    
    cursor = _col(db).find(
        {"owner_user_id": user_id},
        sort=[("created_at", -1)],
    )
    
    projects = []
    for doc in cursor:
        projects.append({
            "id": str(doc["_id"]),
            "name": doc["name"],
            "base_url": doc["base_url"],
            "owner_user_id": doc["owner_user_id"],
            "created_at": doc["created_at"],
            "updated_at": doc["updated_at"],
        })
    
    return projects


def get_project(project_id: str, db: Optional[Database] = None) -> dict | None:
    """
    Get project by ID.
    """
    oid = validate_object_id(project_id, "project_id")
    
    doc = _col(db).find_one({"_id": oid})
    if not doc:
        return None
    
    return {
        "id": str(doc["_id"]),
        "name": doc["name"],
        "base_url": doc["base_url"],
        "owner_user_id": doc["owner_user_id"],
        "created_at": doc["created_at"],
        "updated_at": doc["updated_at"],
    }


def ensure_user_has_access(user_id: str, project_id: str, db: Optional[Database] = None) -> dict:
    """
    Verify user has access to project.
    
    Returns:
        Project dict if access granted.
    
    Raises:
        HTTPException 404 if project not found.
        HTTPException 403 if access denied.
    """
    from fastapi import HTTPException, status
    
    project = get_project(project_id, db)
    
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    
    # For MVP: only owner has access
    # Future: add memberships table for team access
    if project["owner_user_id"] != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this project",
        )

    # Store in request context for logging/correlation.
    set_project_id(project_id)
    return project
