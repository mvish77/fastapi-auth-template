from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import declarative_base
from app.core.config import settings


# Configure engine with production-ready settings
engine_kwargs = {
    "future": True,
    "echo": False,
    "pool_size": 20,          # Increased from 10 for high traffic
    "max_overflow": 40,       # Increased from 20 for peak loads
    "pool_timeout": 30,       # Seconds to wait for a connection
    "pool_recycle": 1800,     # Recycle connections after 30 minutes (more aggressive)
    "pool_pre_ping": True,    # Verify connections before using them
}

# Add production-specific settings
if settings.ENV == "production":
    engine_kwargs["connect_args"] = {
        "server_settings": {"jit": "off"},  # Disable JIT for stability
        "command_timeout": 60,              # Query timeout in seconds
    }

engine = create_async_engine(settings.DATABASE_URL, **engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
)

Base = declarative_base()


async def get_db():
    """Provide a transactional scope around a series of operations."""
    async with AsyncSessionLocal() as session:
        yield session


async_session = AsyncSessionLocal
async_session_maker = AsyncSessionLocal
