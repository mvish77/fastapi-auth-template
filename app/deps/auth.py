from app.models.app_users import UserRoleEnum
from fastapi import Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from redis.asyncio import Redis
from app.core.database import get_db
from app.core.redis import get_redis
from app.models.app_users import AppUser
from app.middleware.auth import get_token_from_request, get_current_user_id
from app.models.app_users import UserStatusEnum
from app.utils.user_cache import UserCache
import logging

logger = logging.getLogger(__name__)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis)
) -> AppUser:
    """
    Dependency to get current authenticated user.
    Supports both cookie-based (web) and header-based (mobile) authentication.
    Uses Redis caching for performance optimization.
    
    Usage:
        @router.get("/me")
        async def get_me(user: AppUser = Depends(get_current_user)):
            return user
    """
    from uuid import UUID
    
    # Extract token from request (cookie or header)
    token = await get_token_from_request(request)
    
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    # Validate token and extract user_id string
    user_id_str = get_current_user_id(token)
    
    # Convert to UUID
    try:
        user_id = UUID(user_id_str)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier"
        )
    
    # Fetch user from cache or database
    user = await UserCache.get_user(user_id, redis, db)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )
    
    # Check if user account is active
    if user.status != UserStatusEnum.active.value:
        logger.warning(f"Access attempt by {user.status} account: {user.email}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access restricted. Please contact support."
        )
    
    return user


async def get_current_user_optional(
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis)
) -> Optional[AppUser]:
    """
    Optional authentication dependency.
    Returns user if authenticated, None otherwise.
    
    Usage:
        @router.get("/public")
        async def public_route(user: Optional[AppUser] = Depends(get_current_user_optional)):
            if user:
                return {"message": f"Hello {user.email}"}
            return {"message": "Hello guest"}
    """
    try:
        return await get_current_user(request, db, redis)
    except HTTPException:
        return None


async def get_current_admin(
    user: AppUser = Depends(get_current_user)
) -> AppUser:
    """
    Dependency to require admin role.
    
    Usage:
        @router.get("/admin/users")
        async def list_users(admin: AppUser = Depends(get_current_admin)):
            return {"users": [...]}
    """
    if user.role not in [UserRoleEnum.admin.value, UserRoleEnum.super_admin.value]:
        logger.warning(f"Admin access denied for user: {user.email} (role: {user.role})")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    
    return user


async def get_current_super_admin(
    user: AppUser = Depends(get_current_user)
) -> AppUser:
    """
    Dependency to require super admin role.
    
    Usage:
        @router.delete("/admin/users/{user_id}")
        async def delete_user(user_id: str, admin: AppUser = Depends(get_current_super_admin)):
            # Only super admin can delete users
            pass
    """
    if user.role != UserRoleEnum.super_admin.value:
        logger.warning(f"Super admin access denied for user: {user.email} (role: {user.role})")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super admin access required"
        )
    
    return user
