import asyncio
from functools import lru_cache
import logging
from typing import Any, Dict, Optional

import httpx
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.core.config import settings

logger = logging.getLogger(__name__)

# Reusable HTTP client with connection pooling
_http_client: Optional[httpx.AsyncClient] = None


async def get_http_client() -> httpx.AsyncClient:
    """Get or create a shared httpx client with connection pooling."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=10.0,
            limits=httpx.Limits(
                max_keepalive_connections=5,
                max_connections=10
            )
        )
    return _http_client


async def close_http_client():
    """Close the shared httpx client."""
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
        _http_client = None


# Cache the Request object to avoid recreating it on every call
@lru_cache(maxsize=1)
def _get_google_request():
    """Get cached Google Request object for token verification."""
    return google_requests.Request()


def is_google_id_token(token: str) -> bool:
    """
    Check if token is a Google ID token (JWT format).
    ID tokens are JWTs with 3 parts. Access tokens from popup flow are not.
    """
    parts = token.split(".")
    return len(parts) == 3 and token.startswith("eyJ")


async def verify_google_token(token: str) -> Dict[str, Any]:
    """
    Verify Google ID token and extract user information.
    
    Args:
        token: Google ID token from OAuth flow
        
    Returns:
        Dictionary with user info: {
            'google_id': str,
            'email': str,
            'email_verified': bool,
            'name': str,
            'picture': str
        }
        
    Raises:
        ValueError: If token is invalid or verification fails
    """
    if not token or not token.strip():
        logger.error("Empty or invalid token provided")
        raise ValueError("Invalid token format")
    
    # Basic format validation before calling Google API
    if len(token) < 100 or len(token) > 2048:
        logger.error(f"Token length out of expected range: {len(token)}")
        raise ValueError("Invalid token format")
    
    try:
        # Verify the token using cached Request object (synchronous network I/O offloaded to thread)
        loop = asyncio.get_running_loop()
        idinfo = await loop.run_in_executor(
            None,
            lambda: id_token.verify_oauth2_token(
                token,
                _get_google_request(),
                settings.GOOGLE_CLIENT_ID
            )
        )
        
        # Verify token issuer (security check)
        if idinfo.get('iss') not in ['accounts.google.com', 'https://accounts.google.com']:
            logger.error(f"Invalid token issuer: {idinfo.get('iss')}")
            raise ValueError('Invalid token issuer')
        
        # Verify audience matches our client ID (security check)
        if idinfo.get('aud') != settings.GOOGLE_CLIENT_ID:
            logger.error("Token audience mismatch")
            raise ValueError('Invalid token audience')
        
        # Extract user information
        email = idinfo.get('email')
        google_id = idinfo.get('sub')
        
        # Validate required fields
        if not email:
            logger.error('Email not provided by Google')
            raise ValueError('Email not provided by Google')
        
        if not google_id:
            logger.error('Google ID (sub) not provided')
            raise ValueError('Invalid Google token - missing user ID')
        
        user_info = {
            'google_id': google_id,
            'email': email,
            'email_verified': idinfo.get('email_verified', False),
            'name': idinfo.get('name', email.split('@')[0]),  # Fallback to email prefix
            'picture': idinfo.get('picture', ''),
        }
        
        logger.info(f"Google token verified for user: {user_info['google_id']}")
        return user_info
        
    except ValueError as e:
        # Already logged or known error
        logger.error(f"Google token verification failed: {e}")
        raise ValueError("Invalid Google token")
    except Exception as e:
        # Unexpected errors (network, parsing, etc.)
        logger.error(f"Unexpected error verifying Google token: {type(e).__name__}: {e}")
        raise ValueError("Failed to verify Google token")


async def verify_google_access_token(token: str) -> Dict[str, Any]:
    """
    Verify an access token from the Google account popup and return the same
    profile shape as verify_google_token.
    
    The newer Google Sign-In button popup returns an access token instead of ID token.
    This function validates it using Google's tokeninfo and userinfo endpoints.
    
    Args:
        token: Google access token from OAuth popup
        
    Returns:
        Dictionary with user info (same format as verify_google_token)
        
    Raises:
        ValueError: If token is invalid or verification fails
    """
    if not token or not token.strip():
        raise ValueError("Invalid token format")
    if not settings.GOOGLE_CLIENT_ID:
        raise ValueError("Google sign-in is not configured")

    try:
        client = await get_http_client()
        
        # Verify token validity and audience
        token_info_response = await client.get(
            "https://www.googleapis.com/oauth2/v3/tokeninfo",
            params={"access_token": token},
        )
        if token_info_response.status_code != 200:
            raise ValueError("Invalid Google token")
        token_info = token_info_response.json()
        
        # Verify audience matches our client ID (security check)
        if token_info.get("aud") != settings.GOOGLE_CLIENT_ID:
            raise ValueError("Invalid token audience")

        # Get user profile information
        profile_response = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {token}"},
        )
        if profile_response.status_code != 200:
            raise ValueError("Invalid Google token")
        profile = profile_response.json()
            
    except ValueError:
        logger.error("Google access token verification failed")
        raise
    except Exception as e:
        logger.error(f"Unexpected error verifying Google access token: {type(e).__name__}: {e}")
        raise ValueError("Failed to verify Google token")

    email = profile.get("email")
    google_id = profile.get("sub")
    if not email or not google_id:
        raise ValueError("Email not provided by Google")

    # Handle email_verified field (can be bool or string)
    verified = profile.get("email_verified", False)
    if isinstance(verified, str):
        verified = verified.lower() == "true"

    user_info = {
        "google_id": google_id,
        "email": email,
        "email_verified": bool(verified),
        "name": profile.get("name") or email.split("@")[0],
        "picture": profile.get("picture") or "",
    }
    
    logger.info(f"Google access token verified for user: {user_info['google_id']}")
    return user_info
