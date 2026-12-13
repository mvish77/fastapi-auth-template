"""Pytest configuration and fixtures for authentication tests."""
import asyncio
import pytest
import pytest_asyncio
from typing import AsyncGenerator, Generator
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool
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
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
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
    """Create mock Redis client with stateful in-memory storage."""
    # In-memory storage for mock Redis
    storage = {}
    ttl_storage = {}
    
    class MockPipeline:
        """Mock Redis pipeline."""
        def __init__(self):
            self.commands = []
        
        async def setex(self, key: str, seconds: int, value: str):
            self.commands.append(('setex', key, seconds, value))
            return self
        
        async def execute(self):
            results = []
            for cmd in self.commands:
                if cmd[0] == 'setex':
                    _, key, seconds, value = cmd
                    storage[key] = value
                    ttl_storage[key] = seconds
                    results.append(True)
            self.commands = []
            return results
    
    async def mock_get(key: str):
        return storage.get(key)
    
    async def mock_set(key: str, value: str):
        storage[key] = value
        return True
    
    async def mock_setex(key: str, seconds: int, value: str):
        storage[key] = value
        ttl_storage[key] = seconds
        return True
    
    async def mock_delete(key: str):
        if key in storage:
            del storage[key]
            if key in ttl_storage:
                del ttl_storage[key]
            return 1
        return 0
    
    async def mock_incr(key: str):
        current = int(storage.get(key, 0))
        storage[key] = str(current + 1)
        return current + 1
    
    async def mock_expire(key: str, seconds: int):
        if key in storage:
            ttl_storage[key] = seconds
            return True
        return False
    
    async def mock_ttl(key: str):
        return ttl_storage.get(key, -1)
    
    async def mock_exists(key: str):
        return 1 if key in storage else 0
    
    def mock_pipeline():
        return MockPipeline()
    
    redis_mock = MagicMock(spec=Redis)
    redis_mock.get = mock_get
    redis_mock.set = mock_set
    redis_mock.setex = mock_setex
    redis_mock.delete = mock_delete
    redis_mock.incr = mock_incr
    redis_mock.expire = mock_expire
    redis_mock.ttl = mock_ttl
    redis_mock.exists = mock_exists
    redis_mock.pipeline = mock_pipeline
    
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


@pytest_asyncio.fixture(autouse=True)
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
