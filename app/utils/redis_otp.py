"""
Redis-based OTP storage and verification.

OTPs are stored in Redis with automatic expiration (10 minutes).
No database cleanup needed - Redis handles TTL automatically.
"""

import logging
import hmac
from typing import Optional, Tuple
from datetime import datetime, timezone
from redis.asyncio import Redis

logger = logging.getLogger(__name__)


class RedisOTPManager:
    """Manage OTP storage and verification in Redis."""
    
    def __init__(self, otp_ttl: int = 600):
        """
        Initialize OTP manager.
        
        Args:
            otp_ttl: OTP time-to-live in seconds (default: 600 = 10 minutes)
        """
        self.otp_ttl = otp_ttl
    
    def _get_keys(self, email: str) -> dict:
        """Generate Redis keys for an email."""
        email_lower = email.lower()
        return {
            "hash": f"otp:{email_lower}:hash",
            "attempts": f"otp:{email_lower}:attempts",
            "created": f"otp:{email_lower}:created",
            "user_id": f"otp:{email_lower}:user_id"
        }
    
    async def save_otp(
        self,
        redis: Redis,
        email: str,
        otp_hash: str,
        user_id: Optional[str] = None
    ) -> None:
        """
        Store OTP hash in Redis with automatic expiration.
        
        Args:
            redis: Redis client
            email: User email (normalized to lowercase)
            otp_hash: SHA-256 hash of the OTP code
            user_id: Optional user ID (for existing users)
        """
        keys = self._get_keys(email)
        timestamp = int(datetime.now(timezone.utc).timestamp())
        
        # Use pipeline for atomic operations
        pipeline = redis.pipeline()
        pipeline.setex(keys["hash"], self.otp_ttl, otp_hash)
        pipeline.setex(keys["attempts"], self.otp_ttl, "0")
        pipeline.setex(keys["created"], self.otp_ttl, str(timestamp))
        
        if user_id:
            pipeline.setex(keys["user_id"], self.otp_ttl, user_id)
        
        await pipeline.execute()
        logger.info(f"OTP saved to Redis for {email} (expires in {self.otp_ttl}s)")
    
    async def verify_otp(
        self,
        redis: Redis,
        email: str,
        otp_hash: str,
        max_attempts: int = 5
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Verify OTP hash with attempt tracking.
        
        Args:
            redis: Redis client
            email: User email
            otp_hash: SHA-256 hash of provided OTP
            max_attempts: Maximum verification attempts (default: 5)
        
        Returns:
            Tuple of (success: bool, message: str, user_id: Optional[str])
        """
        keys = self._get_keys(email)
        
        # Get stored hash
        stored_hash = await redis.get(keys["hash"])
        if not stored_hash:
            logger.warning(f"OTP not found or expired for {email}")
            return False, "Invalid or expired verification code", None
        
        # Check attempts
        attempts_str = await redis.get(keys["attempts"])
        attempts = int(attempts_str) if attempts_str else 0
        
        if attempts >= max_attempts:
            logger.warning(f"Max OTP attempts ({max_attempts}) exceeded for {email}")
            return False, "Too many failed attempts. Please request a new code.", None
        
        # Verify hash using constant-time comparison (prevents timing attacks)
        if not hmac.compare_digest(stored_hash, otp_hash):
            # Increment attempts atomically
            new_attempts = await redis.incr(keys["attempts"])
            remaining = max_attempts - new_attempts
            
            logger.warning(f"Invalid OTP attempt for {email} ({remaining} attempts remaining)")
            return False, f"Invalid verification code.", None
        
        # Success! Get user_id if exists
        user_id = await redis.get(keys["user_id"])
        
        # Delete OTP to prevent reuse
        await self.delete_otp(redis, email)
        
        logger.info(f"OTP verified successfully for {email}")
        return True, "OTP verified successfully", user_id
    
    async def delete_otp(self, redis: Redis, email: str) -> None:
        """
        Delete OTP and all related keys.
        
        Args:
            redis: Redis client
            email: User email
        """
        keys = self._get_keys(email)
        await redis.delete(
            keys["hash"],
            keys["attempts"],
            keys["created"],
            keys["user_id"]
        )
        logger.debug(f"OTP deleted from Redis for {email}")
    
    async def check_cooldown(
        self,
        redis: Redis,
        email: str,
        cooldown_seconds: int = 60
    ) -> Tuple[bool, int]:
        """
        Check if email is in cooldown period.
        
        Args:
            redis: Redis client
            email: User email
            cooldown_seconds: Cooldown period in seconds (default: 60)
        
        Returns:
            Tuple of (in_cooldown: bool, remaining_seconds: int)
        """
        keys = self._get_keys(email)
        created_ts = await redis.get(keys["created"])
        
        if not created_ts:
            return False, 0  # No recent OTP
        
        created = int(created_ts)
        now = int(datetime.now(timezone.utc).timestamp())
        elapsed = now - created
        
        if elapsed < cooldown_seconds:
            remaining = cooldown_seconds - elapsed
            logger.debug(f"Email {email} in cooldown ({remaining}s remaining)")
            return True, remaining
        
        return False, 0
    
    async def get_otp_info(self, redis: Redis, email: str) -> Optional[dict]:
        """
        Get OTP information (for debugging/admin purposes).
        
        Args:
            redis: Redis client
            email: User email
        
        Returns:
            Dictionary with OTP info or None if not found
        """
        keys = self._get_keys(email)
        
        pipeline = redis.pipeline()
        pipeline.get(keys["hash"])
        pipeline.get(keys["attempts"])
        pipeline.get(keys["created"])
        pipeline.ttl(keys["hash"])
        
        results = await pipeline.execute()
        
        if not results[0]:
            return None
        
        created = int(results[2]) if results[2] else None
        ttl = results[3] if results[3] > 0 else 0
        
        return {
            "exists": True,
            "attempts": int(results[1]) if results[1] else 0,
            "created_at": datetime.fromtimestamp(created, tz=timezone.utc) if created else None,
            "expires_in": ttl,
            "email": email.lower()
        }
