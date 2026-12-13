from fastapi import Request, HTTPException, status
from fastapi.security import HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from typing import Optional
from app.utils.auth_util import decode_token, verify_csrf_token
import logging

logger = logging.getLogger(__name__)

# HTTP Bearer scheme for Authorization header
security = HTTPBearer(auto_error=False)


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """
    CSRF Protection Middleware for cookie-based authentication.
    
    - Enforces CSRF token validation for POST/PUT/PATCH/DELETE requests
    - Only applies to requests using cookie authentication
    - Mobile apps using Authorization header are exempt
    - Safe methods (GET/HEAD/OPTIONS) are exempt
    """
    
    # Exempt paths that don't need CSRF protection
    EXEMPT_PATHS = [
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/v1/auth/send-otp",      # First step - no auth yet
        "/api/v1/auth/verify-otp",    # Getting tokens - no auth yet
        "/api/v1/auth/google",         # OAuth login - no auth yet
        "/api/v1/auth/csrf-token",     # Getting CSRF token itself
    ]
    
    async def dispatch(self, request: Request, call_next):
        """Process request and enforce CSRF protection."""
        
        # Skip CSRF check for safe methods
        if request.method in ["GET", "HEAD", "OPTIONS"]:
            return await call_next(request)
        
        # Skip CSRF check if using Authorization header (mobile apps)
        if request.headers.get("Authorization"):
            return await call_next(request)
        
        # Skip CSRF check for exempt paths
        if any(request.url.path.startswith(path) for path in self.EXEMPT_PATHS):
            return await call_next(request)
        
        # Check if request uses cookies (has access_token cookie)
        has_cookie_auth = request.cookies.get("access_token") is not None
        
        # If using cookie auth, require CSRF token
        if has_cookie_auth:
            csrf_token = request.headers.get("X-CSRF-Token")
            
            if not csrf_token:
                logger.warning(f"CSRF token missing for {request.method} {request.url.path}")
                return Response(
                    content='{"detail":"CSRF token missing"}',
                    status_code=403,
                    media_type="application/json"
                )
            
            if not verify_csrf_token(csrf_token):
                logger.warning(f"Invalid CSRF token for {request.method} {request.url.path}")
                return Response(
                    content='{"detail":"Invalid or expired CSRF token"}',
                    status_code=403,
                    media_type="application/json"
                )
            
            logger.debug(f"✅ CSRF token validated for {request.method} {request.url.path}")
        
        return await call_next(request)


async def get_token_from_request(request: Request) -> Optional[str]:
    """
    Extract JWT token from request.
    Supports both httpOnly cookies (web) and Authorization header (mobile).
    
    Priority:
    1. Authorization: Bearer <token> header (mobile apps)
    2. access_token cookie (web browsers)
    """
    # Try Authorization header first (mobile apps)
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.replace("Bearer ", "").strip()
        if token:
            logger.debug("Token extracted from Authorization header")
            return token
    
    # Fall back to cookie (web browsers)
    token = request.cookies.get("access_token")
    if token:
        logger.debug("Token extracted from httpOnly cookie")
        return token
    
    return None


async def get_refresh_token_from_request(request: Request) -> Optional[str]:
    """
    Extract refresh token from request.
    Supports both httpOnly cookies (web) and request body (mobile).
    
    Priority:
    1. refresh_token cookie (web browsers)
    2. refresh_token from request body (handled in endpoint)
    """
    # Try cookie first (web browsers)
    token = request.cookies.get("refresh_token")
    if token:
        logger.debug("Refresh token extracted from httpOnly cookie")
        return token
    
    return None


async def verify_csrf_protection(request: Request) -> None:
    """
    Verify CSRF token for state-changing operations.
    Only enforced for cookie-based authentication (web browsers).
    Mobile apps using Authorization header are exempt from CSRF.
    """
    # Skip CSRF check if using Authorization header (mobile apps)
    if request.headers.get("Authorization"):
        return
    
    # Skip CSRF check for safe methods
    if request.method in ["GET", "HEAD", "OPTIONS"]:
        return
    
    # Check for CSRF token in header
    csrf_token = request.headers.get("X-CSRF-Token")
    if not csrf_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing"
        )
    
    # Verify CSRF token
    if not verify_csrf_token(csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or expired CSRF token"
        )


def get_current_user_id(token: str) -> str:
    """
    Extract and validate user_id from JWT access token.
    
    Args:
        token: JWT access token
        
    Returns:
        user_id as string (will be converted to UUID by caller)
        
    Raises:
        HTTPException: If token is invalid or expired
    """
    try:
        payload = decode_token(token)
        
        # Verify token type
        if payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type"
            )
        
        # Extract user_id
        user_id = payload.get("user_id")
        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload"
            )
        
        # Validate user_id is a valid UUID string
        try:
            from uuid import UUID
            UUID(str(user_id))  # Validate UUID format
        except (ValueError, AttributeError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid user identifier in token"
            )
        
        return str(user_id)
        
    except ValueError as e:
        if "expired" in str(e).lower():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has expired",
                headers={"WWW-Authenticate": "Bearer"}
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
                headers={"WWW-Authenticate": "Bearer"}
            )
