## 2026-02-16 - [Missing Rate Limit on Signup]
**Vulnerability:** The `/auth/signup` endpoint was missing rate limiting, allowing unlimited account creation attempts.
**Learning:** While `/auth/login` was rate-limited, `/auth/signup` was not. This is a common pattern in MVP phases where signup friction is minimized, but leaves the app vulnerable to abuse.
**Prevention:** Ensure all public-facing write endpoints, especially auth-related ones, have rate limiting applied by default or explicitly checked during code review.
