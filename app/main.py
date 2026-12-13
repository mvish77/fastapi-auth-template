import logging
import importlib
import uuid
from contextvars import ContextVar
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import PlainTextResponse
from starlette.middleware.base import BaseHTTPMiddleware
from app.api.v1 import router as v1_router
from app.core import database
from app.core.config import settings
from app.core import redis
from app.core.logging_config import setup_logging
from app.middleware.auth import CSRFProtectionMiddleware


APP_VERSION = "0.1.0"

# Setup structured logging
setup_logging()
logger = logging.getLogger(__name__)
logger.info(f"Starting My FastAPI App v{APP_VERSION} in {settings.ENV} environment")

# Context variable for request tracking
request_id_var: ContextVar[str] = ContextVar("request_id", default="")


# Disable docs in production
if settings.ENV.lower() == "production":
    app = FastAPI(
        title="My FastAPI App",
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
else:
    app = FastAPI(title="My FastAPI App", version=APP_VERSION)


# --- Request ID Middleware ---
class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    Add unique request ID to every request for better debugging and tracing.
    """
    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())
        request_id_var.set(request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


# --- Security Headers Middleware ---
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Add security headers to all responses for production hardening.
    """
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        
        # Prevent clickjacking attacks
        response.headers["X-Frame-Options"] = "DENY"
        
        # Prevent MIME type sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"
        
        # Enable XSS protection (legacy browsers)
        response.headers["X-XSS-Protection"] = "1; mode=block"
        
        # Enforce HTTPS in production
        if settings.ENV.lower() == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        
        # Content Security Policy (adjust based on your frontend needs)
        response.headers["Content-Security-Policy-Report-Only"] = "default-src 'self'; script-src 'self' 'unsafe-inline' https://accounts.google.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' https://accounts.google.com; frame-src https://accounts.google.com;"
        
        # Control referrer information
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        
        # Disable potentially dangerous features
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        
        return response


# Add request ID middleware first (so it's available in logs)
app.add_middleware(RequestIDMiddleware)

# Add security headers middleware
app.add_middleware(SecurityHeadersMiddleware)


# --- GZip Compression Middleware ---
# Compress responses over 1KB for better network performance
app.add_middleware(GZipMiddleware, minimum_size=1000)


# --- CORS Middleware ---
_origins = settings.CORS_ALLOWED_ORIGINS or []
if isinstance(_origins, str):
    _origins = [o.strip() for o in _origins.split(",") if o.strip()]

if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "X-Client-Type"],
        expose_headers=["X-Request-ID"],
        max_age=3600,
    )


# --- CSRF Protection Middleware ---
# Protects cookie-based authentication from CSRF attacks
# Mobile apps using Authorization header are automatically exempt
app.add_middleware(CSRFProtectionMiddleware)


# --- API Routes ---
app.include_router(v1_router, prefix="/api/v1")


# --- Startup Event ---
@app.on_event("startup")
async def startup_event() -> None:
    """Initialize application resources on startup."""
    # Import all models so SQLAlchemy metadata is populated
    importlib.import_module("app.models")
    
    # Initialize Redis connection
    await redis.init_redis()
    
    # Start background tasks
    from app.utils.background_tasks import start_background_tasks
    start_background_tasks()

    logger.info("🚀 My FastAPI App started successfully")


# --- Health Check (root level) ---
@app.get("/")
async def root() -> dict:
    """Root endpoint."""
    return {
        "app": "My FastAPI App",
        "version": APP_VERSION,
        "docs": "/docs" if settings.ENV.lower() != "production" else None,
    }


@app.get("/health")
async def health_check() -> dict:
    """
    Health check endpoint for monitoring and load balancers.
    Verifies database and Redis connectivity.
    
    Returns:
        - status: "healthy" (all systems operational)
        - status: "degraded" (Redis down, app still functional)
        - status: "unhealthy" (database down, app non-functional)
    """
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import select
    
    health = {
        "status": "healthy",
        "version": APP_VERSION,
        "components": {}
    }
    
    # Check database connectivity
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(select(1))
        health["components"]["database"] = "healthy"
    except Exception as e:
        logger.error(f"Health check: Database unhealthy - {e}")
        health["components"]["database"] = "unhealthy"
        health["status"] = "unhealthy"
    
    # Check Redis connectivity (optional, app can run without it)
    try:
        redis_client = await redis.get_redis()
        await redis_client.ping()
        health["components"]["redis"] = "healthy"
    except Exception as e:
        logger.warning(f"Health check: Redis unhealthy - {e}")
        health["components"]["redis"] = "unhealthy"
        # Only mark as degraded if database is healthy
        if health["status"] == "healthy":
            health["status"] = "degraded"
    
    return health


# --- Robots.txt ---
@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt():
    """
    Serve robots.txt for search engine crawlers.
    Disallows all crawling in production to protect API endpoints.
    """
    if settings.ENV.lower() == "production":
        return """User-agent: *
Disallow: /"""
    else:
        return """User-agent: *
Disallow: /api/
Allow: /docs"""


# --- Shutdown Event ---
@app.on_event("shutdown")
async def shutdown_event() -> None:
    """Gracefully shutdown application resources."""
    try:
        logger.info("Closing database connections...")
        await database.engine.dispose()
        logger.info("Database connections closed successfully")
    except Exception as e:
        logger.error(f"Error during database shutdown: {e}", exc_info=True)
    
    try:
        logger.info("Closing Redis connections...")
        await redis.close_redis()
        logger.info("Redis connections closed successfully")
    except Exception as e:
        logger.error(f"Error during Redis shutdown: {e}", exc_info=True)
    
    try:
        logger.info("Closing HTTP client connections...")
        from app.helpers import google_auth
        await google_auth.close_http_client()
        logger.info("HTTP client connections closed successfully")
    except Exception as e:
        logger.error(f"Error during HTTP client shutdown: {e}", exc_info=True)
