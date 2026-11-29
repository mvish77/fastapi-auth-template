from fastapi import Response
from app.core.config import settings


def set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Set httpOnly cookies for web browsers."""
    is_secure = True if settings.ENV == "production" else False
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        secure=is_secure,
        samesite="none" if is_secure else "lax",
        domain=settings.MY_DOMAIN,
    )
    
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        max_age=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        secure=is_secure,
        samesite="none" if is_secure else "lax",
        domain=settings.MY_DOMAIN,
    )


def set_refresh_cookie(response: Response, refresh_token: str) -> None:
    """Set httpOnly cookie for web browsers."""
    is_secure = True if settings.ENV == "production" else False
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        max_age=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        secure=is_secure,
        samesite="none" if is_secure else "lax",
        domain=settings.MY_DOMAIN,
    )

def set_access_cookie(response: Response, access_token: str) -> None:
    """Set httpOnly cookie for web browsers."""
    is_secure = True if settings.ENV == "production" else False
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        secure=is_secure,
        samesite="none" if is_secure else "lax",
        domain=settings.MY_DOMAIN,
    )

def set_csrf_cookie(response: Response, csrf_token: str) -> None:
    """Set CSRF token in cookie."""
    is_secure = True if settings.ENV == "production" else False
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,  # JavaScript needs to read this
        secure=is_secure,
        samesite="none" if is_secure else "lax",
        max_age=settings.CSRF_TOKEN_EXPIRE_MINUTES * 60,
        domain=settings.MY_DOMAIN,
    )


def clear_auth_cookies(response: Response) -> None:
    """Clear authentication cookies."""
    response.delete_cookie(key="access_token")
    response.delete_cookie(key="refresh_token")
