"""
Redis connection and rate limiting utilities.

This module provides:
- Redis connection pool management
- Rate limiting for API endpoints
- Session caching (optional)
- OTP attempt tracking
"""

import logging
from typing import Optional, AsyncGenerator
from datetime import timedelta
from redis.asyncio import Redis, ConnectionPool
from fastapi import HTTPException, Request, status
from app.core.config import settings

logger = logging.getLogger(__name__)

# Global Redis connection pool
_redis_pool: Optional[ConnectionPool] = None
_redis_client: Optional[Redis] = None


async def init_redis() -> Optional[Redis]:
    """
    Initialize Redis connection pool.
    Returns None if Redis is not configured.
    """
    global _redis_pool, _redis_client
    
    redis_url = getattr(settings, 'REDIS_URL', None)
    if not redis_url:
        logger.warning("⚠️ REDIS_URL not configured. Rate limiting will be disabled.")
        return None
    
    try:
        _redis_pool = ConnectionPool.from_url(
            redis_url,
            max_connections=20,
            decode_responses=True,
            encoding="utf-8",
        )
        _redis_client = Redis(connection_pool=_redis_pool)
        
        # Test connection
        await _redis_client.ping()
        logger.info("✅ Redis connected successfully")
        return _redis_client
    except Exception as e:
        logger.error(f"❌ Failed to connect to Redis: {e}")
        logger.warning("⚠️ Continuing without Redis. Rate limiting will be disabled.")
        return None


async def get_redis() -> AsyncGenerator[Optional[Redis], None]:
    """
    FastAPI dependency for Redis connection.
    Yields None if Redis is not configured or connection failed.
    """
    global _redis_client
    
    if _redis_client is None:
        _redis_client = await init_redis()
    
    yield _redis_client


async def close_redis() -> None:
    """Close Redis connection pool."""
    global _redis_client, _redis_pool
    
    if _redis_client:
        try:
            await _redis_client.aclose()
            logger.info("Redis client closed")
        except Exception as e:
            logger.error(f"Error closing Redis client: {e}")
        finally:
            _redis_client = None
    
    if _redis_pool:
        try:
            await _redis_pool.aclose()
            logger.info("Redis pool closed")
        except Exception as e:
            logger.error(f"Error closing Redis pool: {e}")
        finally:
            _redis_pool = None


# ============================================================================
# RATE LIMITING UTILITIES
# ============================================================================

async def check_rate_limit(
    redis: Optional[Redis],
    key: str,
    limit: int,
    window: int,
    identifier: str = "request"
) -> None:
    """
    Check if rate limit is exceeded using Redis.
    
    Args:
        redis: Redis client (can be None)
        key: Redis key for this rate limit (e.g., "rate:auth:send-otp:192.168.1.1")
        limit: Maximum number of requests
        window: Time window in seconds
        identifier: Description for error message
        
    Raises:
        HTTPException: If rate limit is exceeded
    """
    if redis is None:
        # Redis not configured - skip rate limiting
        logger.debug(f"Rate limiting skipped (no Redis): {key}")
        return
    
    try:
        # Increment counter
        current = await redis.incr(key)
        
        # Set expiry on first request
        if current == 1:
            await redis.expire(key, window)
        
        # Check if limit exceeded
        if current > limit:
            ttl = await redis.ttl(key)
            logger.warning(f"Rate limit exceeded: {key} ({current}/{limit})")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many {identifier}. Please try again in {ttl} seconds."
            )
        
        logger.debug(f"Rate limit check passed: {key} ({current}/{limit})")
        
    except HTTPException:
        raise
    except Exception as e:
        # Redis error - allow request to proceed
        logger.error(f"Redis rate limit error: {e}")
        logger.debug("Allowing request due to Redis error")


def get_client_ip(request: Request) -> str:
    """
    Get client IP address from request.
    Handles X-Forwarded-For header for proxied requests.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # Take first IP in chain
        return forwarded.split(",")[0].strip()
    
    # Fallback to direct client
    return request.client.host if request.client else "unknown"


async def rate_limit_by_ip(
    request: Request,
    redis: Optional[Redis],
    endpoint: str,
    limit: int,
    window: int
) -> None:
    """
    Apply rate limit by IP address.
    
    Args:
        request: FastAPI request
        redis: Redis client
        endpoint: Endpoint name (e.g., "send-otp")
        limit: Max requests
        window: Time window in seconds
    """
    client_ip = get_client_ip(request)
    key = f"rate:auth:{endpoint}:{client_ip}"
    await check_rate_limit(redis, key, limit, window, f"{endpoint} requests")


async def rate_limit_by_email(
    redis: Optional[Redis],
    email: str,
    endpoint: str,
    limit: int,
    window: int
) -> None:
    """
    Apply rate limit by email address.
    
    Args:
        redis: Redis client
        email: User email
        endpoint: Endpoint name
        limit: Max requests
        window: Time window in seconds
    """
    email_lower = email.lower()
    key = f"rate:auth:{endpoint}:email:{email_lower}"
    await check_rate_limit(redis, key, limit, window, f"{endpoint} attempts for this email")


async def track_failed_attempt(
    redis: Optional[Redis],
    email: str,
    attempt_type: str = "otp"
) -> int:
    """
    Track failed authentication attempts.
    
    Args:
        redis: Redis client
        email: User email
        attempt_type: Type of attempt (e.g., "otp", "login")
        
    Returns:
        Current attempt count
    """
    if redis is None:
        return 0
    
    try:
        email_lower = email.lower()
        key = f"failed:{attempt_type}:{email_lower}"
        count = await redis.incr(key)
        
        # Set 1-hour expiry on first attempt
        if count == 1:
            await redis.expire(key, 3600)
        
        return count
    except Exception as e:
        logger.error(f"Error tracking failed attempt: {e}")
        return 0


async def clear_failed_attempts(
    redis: Optional[Redis],
    email: str,
    attempt_type: str = "otp"
) -> None:
    """Clear failed attempt counter on successful authentication."""
    if redis is None:
        return
    
    try:
        email_lower = email.lower()
        key = f"failed:{attempt_type}:{email_lower}"
        await redis.delete(key)
    except Exception as e:
        logger.error(f"Error clearing failed attempts: {e}")


async def is_temporarily_blocked(
    redis: Optional[Redis],
    email: str,
    attempt_type: str = "otp",
    max_attempts: int = 10
) -> bool:
    """
    Check if user is temporarily blocked due to too many failed attempts.
    
    Args:
        redis: Redis client
        email: User email
        attempt_type: Type of attempt
        max_attempts: Maximum allowed attempts before blocking
        
    Returns:
        True if blocked, False otherwise
    """
    if redis is None:
        return False
    
    try:
        email_lower = email.lower()
        key = f"failed:{attempt_type}:{email_lower}"
        count = await redis.get(key)
        
        if count and int(count) >= max_attempts:
            return True
        
        return False
    except Exception as e:
        logger.error(f"Error checking block status: {e}")
        return False
