"""
Rate limiting middleware for WordPress User Enumerator
Uses slowapi for global rate limiting
"""

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import config


def get_rate_limit_string() -> str:
    """Get rate limit string from config"""
    return f"{config.rate_limit_per_minute}/minute"


# Initialize rate limiter
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[get_rate_limit_string()],
    storage_uri="memory://",
    strategy="fixed-window"
)


def setup_rate_limiting(app):
    """
    Setup rate limiting for FastAPI app
    
    Args:
        app: FastAPI application instance
    """
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    
    return limiter
