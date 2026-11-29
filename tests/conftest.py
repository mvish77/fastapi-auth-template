"""Pytest configuration and fixtures for authentication tests."""
import asyncio
import pytest
import pytest_asyncio
from typing import AsyncGenerator, Generator
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from app.main import app
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.models.app_users import AppUser, AuthProviderEnum, UserStatusEnum
from app.utils.password_util import hash_password
from app.utils.auth_util import create_access_token, create_refresh_token


# Test database URL (use in-memory SQLite for tests)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def test_engine():
    """Create test database engine."""
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        poolclass=NullPool,
    )
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    yield engine
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create test database session."""
    async_session = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    
    async with async_session() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def mock_redis() -> AsyncGenerator[MagicMock, None]:
    """Create mock Redis client."""
    redis_mock = MagicMock(spec=Redis)
    redis_mock.get = AsyncMock(return_value=None)
    redis_mock.set = AsyncMock(return_value=True)
    redis_mock.setex = AsyncMock(return_value=True)
    redis_mock.delete = AsyncMock(return_value=1)
    redis_mock.incr = AsyncMock(return_value=1)
    redis_mock.expire = AsyncMock(return_value=True)
    redis_mock.ttl = AsyncMock(return_value=600)
    redis_mock.exists = AsyncMock(return_value=0)
    yield redis_mock


@pytest.fixture
def client(db_session: AsyncSession, mock_redis: MagicMock) -> TestClient:
    """Create test client with overridden dependencies."""
    
    async def override_get_db():
        yield db_session
    
    async def override_get_redis():
        yield mock_redis
    
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    
    with TestClient(app) as test_client:
        yield test_client
    
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def mock_email_service(monkeypatch):
    """Mock email sending service."""
    async def mock_send_otp_email(email: str, otp_code: str):
        """Mock email sending - does nothing but succeeds."""
        return True
    
    # Store OTP codes for testing
    mock_send_otp_email.sent_otps = {}
    
    async def mock_send_with_storage(email: str, otp_code: str):
        mock_send_otp_email.sent_otps[email] = otp_code
        return True
    
    monkeypatch.setattr(
        "app.api.v1.auth.send_otp_email",
        mock_send_with_storage
    )
    
    yield mock_send_otp_email


@pytest_asyncio.fixture
async def verified_password_user(db_session: AsyncSession) -> AppUser:
    """Create a verified user with password."""
    user = AppUser(
        email="verified@example.com",
        display_name="Verified User",
        password_hash=hash_password("password123"),
        auth_provider=AuthProviderEnum.email_password.value,
        email_verified=True,
        status=UserStatusEnum.active.value,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def unverified_password_user(db_session: AsyncSession) -> AppUser:
    """Create an unverified user with password."""
    user = AppUser(
        email="unverified@example.com",
        display_name="Unverified User",
        password_hash=hash_password("password123"),
        auth_provider=AuthProviderEnum.email_password.value,
        email_verified=False,
        status=UserStatusEnum.active.value,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def otp_only_user(db_session: AsyncSession) -> AppUser:
    """Create a user who signed up with OTP only (no password)."""
    user = AppUser(
        email="otp@example.com",
        display_name="OTP User",
        password_hash=None,
        auth_provider=AuthProviderEnum.email_otp.value,
        email_verified=True,
        status=UserStatusEnum.active.value,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def google_user(db_session: AsyncSession) -> AppUser:
    """Create a user who signed up with Google."""
    user = AppUser(
        email="google@example.com",
        display_name="Google User",
        password_hash=None,
        google_id="google_12345",
        auth_provider=AuthProviderEnum.google.value,
        email_verified=True,
        status=UserStatusEnum.active.value,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def suspended_user(db_session: AsyncSession) -> AppUser:
    """Create a suspended user."""
    user = AppUser(
        email="suspended@example.com",
        display_name="Suspended User",
        password_hash=hash_password("password123"),
        auth_provider=AuthProviderEnum.email_password.value,
        email_verified=True,
        status=UserStatusEnum.suspended.value,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def valid_access_token(verified_password_user: AppUser) -> str:
    """Create a valid access token for testing."""
    return create_access_token(
        data={"user_id": str(verified_password_user.user_id), "email": verified_password_user.email}
    )


@pytest.fixture
def valid_refresh_token(verified_password_user: AppUser) -> str:
    """Create a valid refresh token for testing."""
    return create_refresh_token(
        data={"user_id": str(verified_password_user.user_id)}
    )


# Helper functions for tests
def get_auth_header(token: str) -> dict:
    """Get authorization header with bearer token."""
    return {"Authorization": f"Bearer {token}"}
