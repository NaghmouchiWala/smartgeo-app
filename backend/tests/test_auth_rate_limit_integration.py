from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi import status, HTTPException

# Tests run in sync context because client fixture is TestClient (sync)
# Remove @pytest.mark.anyio and make tests sync functions

def test_signup_calls_rate_limit(client):
    """
    Verify that the signup endpoint calls the rate limiter.
    """
    signup_data = {
        "name": "Test User",
        "email": "test@example.com",
        "password": "securepassword123"
    }

    with patch("app.api.auth.create_user") as mock_create_user:
        mock_create_user.return_value = {
            "id": "user123",
            "name": "Test User",
            "email": "test@example.com"
        }

        with patch("app.middleware.rate_limit.check_rate_limit", new_callable=AsyncMock) as mock_check_limit:
            mock_check_limit.return_value = 1

            response = client.post("/auth/signup", json=signup_data)
            assert response.status_code == status.HTTP_201_CREATED
            assert mock_check_limit.call_count == 1

def test_signup_rate_limit_exceeded_mock_redis(client):
    """
    Realistic test: mock Redis to simulate hitting the limit.
    This tests the full middleware logic including the limit check.
    """
    # Setup a mock redis client
    mock_redis = MagicMock()
    # Async methods must be mocked as AsyncMock or coroutines
    mock_redis.incr = AsyncMock()
    mock_redis.ttl = AsyncMock(return_value=60)
    mock_redis.expire = AsyncMock(return_value=True)

    # We use a side_effect to return incrementing values: 1, 2, ..., 15
    mock_redis.incr.side_effect = list(range(1, 16))

    # Patch create_user to avoid DB hits
    with patch("app.api.auth.create_user") as mock_create_user:
        mock_create_user.return_value = {
            "id": "user_ok",
            "name": "Ok User",
            "email": "ok@example.com",
            "password_hash": "hashed"
        }

        # Patch app.middleware.rate_limit.get_redis
        with patch("app.middleware.rate_limit.get_redis", new_callable=AsyncMock) as mock_get_redis:
            mock_get_redis.return_value = mock_redis

            # First 10 requests should succeed (limit is 10)
            for i in range(10):
                signup_data = {
                    "name": f"User {i}",
                    "email": f"user{i}@example.com",
                    "password": "securepassword123"
                }
                response = client.post("/auth/signup", json=signup_data)

                assert response.status_code == status.HTTP_201_CREATED, f"Request {i+1} failed with {response.status_code}"

            # 11th request should fail
            signup_data = {
                "name": "Spam User",
                "email": "spam@example.com",
                "password": "securepassword123"
            }
            response = client.post("/auth/signup", json=signup_data)

            # Verify 429
            assert response.status_code == status.HTTP_429_TOO_MANY_REQUESTS

            # Verify error message specific to signup
            detail = response.json()["detail"]
            if isinstance(detail, dict):
                error_msg = detail.get("error", "")
            else:
                error_msg = str(detail)

            assert "Too many signup attempts" in error_msg
