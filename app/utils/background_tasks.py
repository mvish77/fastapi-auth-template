"""
Background tasks for application maintenance.

Runs periodic cleanup tasks in the background without blocking requests.
"""
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.refresh_token import RefreshToken

logger = logging.getLogger(__name__)


async def cleanup_expired_refresh_tokens() -> None:
    """
    Cleanup expired and revoked refresh tokens.
    
    Runs every hour to prevent table bloat.
    Deletes tokens that are:
    - Expired (expires_at < now)
    - Revoked more than 7 days ago (to allow audit trail)
    """
    while True:
        try:
            await asyncio.sleep(3600)  # Run every hour
            
            async with AsyncSessionLocal() as db:
                now = datetime.now(timezone.utc)
                
                # Count tokens before cleanup
                count_result = await db.execute(
                    select(RefreshToken)
                    .where(
                        (RefreshToken.expires_at < now) |
                        (RefreshToken.revoked_at < now)
                    )
                )
                tokens_to_delete = len(count_result.scalars().all())
                
                if tokens_to_delete > 0:
                    # Delete expired tokens
                    await db.execute(
                        delete(RefreshToken).where(RefreshToken.expires_at < now)
                    )
                    
                    # Delete old revoked tokens (keep 7 days for audit)
                    from datetime import timedelta
                    seven_days_ago = now - timedelta(days=7)
                    await db.execute(
                        delete(RefreshToken).where(
                            (RefreshToken.revoked_at < seven_days_ago) &
                            (RefreshToken.revoked_at.isnot(None))
                        )
                    )
                    
                    await db.commit()
                    logger.info(f"Cleaned up {tokens_to_delete} expired/revoked refresh tokens")
                else:
                    logger.debug("No expired refresh tokens to cleanup")
                    
        except Exception as e:
            logger.error(f"Error during refresh token cleanup: {e}", exc_info=True)
            # Continue running even if cleanup fails


async def log_system_stats() -> None:
    """
    Log system statistics periodically.
    
    Runs every 5 minutes to log:
    - Active database connections
    - Redis connection status
    - Application uptime
    """
    from app.core import redis
    
    start_time = datetime.now(timezone.utc)
    
    while True:
        try:
            await asyncio.sleep(300)  # Run every 5 minutes
            
            uptime = datetime.now(timezone.utc) - start_time
            stats = {
                "uptime_seconds": int(uptime.total_seconds()),
                "uptime_human": str(uptime).split('.')[0],  # Remove microseconds
            }
            
            # Check database pool status
            try:
                from app.core.database import engine
                pool = engine.pool
                stats["db_pool_size"] = pool.size()
                stats["db_pool_checked_out"] = pool.checkedout()
                stats["db_pool_overflow"] = pool.overflow()
            except Exception as e:
                logger.warning(f"Could not get DB pool stats: {e}")
            
            # Check Redis status
            try:
                redis_client = await redis.get_redis()
                await redis_client.ping()
                stats["redis_status"] = "connected"
            except Exception:
                stats["redis_status"] = "disconnected"
            
            logger.info(f"System stats: {stats}")
            
        except Exception as e:
            logger.error(f"Error during system stats logging: {e}", exc_info=True)


def start_background_tasks() -> None:
    """
    Start all background tasks.
    
    Call this from the FastAPI startup event.
    """
    logger.info("Starting background tasks...")
    
    # Start cleanup task
    asyncio.create_task(cleanup_expired_refresh_tokens())
    logger.info("✓ Refresh token cleanup task started (runs every hour)")
    
    # Start stats logging task
    asyncio.create_task(log_system_stats())
    logger.info("✓ System stats logging task started (runs every 5 minutes)")
