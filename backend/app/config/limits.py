"""
Plan-based rate limits configuration for SmartGEO SaaS.
These limits protect the API from abuse and enforce tier restrictions.
"""

# Rate limits per plan
PLAN_LIMITS = {
    "free": {
        # Rate limits
        "bootstrap_per_hour": 5,       # Increased to allow more trials
        "api_per_minute": 180,         # SPA dashboard navigation + dev double-mounts
        "login_per_minute_per_ip": 10,
        "oauth_callback_per_minute_per_ip": 30,
        "verify_email_attempts_per_10_minutes_per_ip": 5,
        "resend_verification_per_hour_per_user": 3,
        "forgot_password_per_hour_per_ip": 5,
        "reset_password_per_10_minutes_per_ip": 5,
        
        # Resource limits
        "pages_per_project": 1000,     # Was 300
        "projects_per_user": 3,        # Was 1
        "crawl_max_urls_total": 1000,  # Was 300
        "crawl_concurrency": 4,        # Was 2
        "crawl_discovery_budget_ratio": 0.2, # Aligned with Pro
    },
    "pro": {
        # Rate limits
        "bootstrap_per_hour": 100,
        "api_per_minute": 600,
        "login_per_minute_per_ip": 30,
        "oauth_callback_per_minute_per_ip": 120,
        "verify_email_attempts_per_10_minutes_per_ip": 10,
        "resend_verification_per_hour_per_user": 6,
        "forgot_password_per_hour_per_ip": 10,
        "reset_password_per_10_minutes_per_ip": 10,
        
        # Resource limits
        "pages_per_project": 20000,
        "projects_per_user": 50,
        "crawl_max_urls_total": 5000,
        "crawl_concurrency": 5,
        "crawl_discovery_budget_ratio": 0.2,
    },
}

# Default plan for new users
DEFAULT_PLAN = "free"


def get_limit(plan: str, limit_key: str):
    """Get a specific limit for a plan with fallback to free tier."""
    plan_config = PLAN_LIMITS.get(plan, PLAN_LIMITS["free"])
    return plan_config.get(limit_key, PLAN_LIMITS["free"].get(limit_key, 0))
