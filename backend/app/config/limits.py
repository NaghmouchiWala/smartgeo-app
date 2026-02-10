"""
Plan-based rate limits configuration for 1Click SEO SaaS.
These limits protect the API from abuse and enforce tier restrictions.
"""

# Rate limits per plan
PLAN_LIMITS = {
    "free": {
        # Rate limits
        "bootstrap_per_hour": 10,       # Expensive operation
        "api_per_minute": 60,           # Global API calls
        "login_per_minute_per_ip": 10,  # Anti brute-force
        "oauth_callback_per_minute_per_ip": 30,
        
        # Resource limits
        "pages_per_project": 200,
        "projects_per_user": 3,
        "crawl_max_urls_total": 500,
        "crawl_concurrency": 3,
        "crawl_discovery_budget_ratio": 0.2,
    },
    "pro": {
        # Rate limits
        "bootstrap_per_hour": 100,
        "api_per_minute": 600,
        "login_per_minute_per_ip": 30,
        "oauth_callback_per_minute_per_ip": 120,
        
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
