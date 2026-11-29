import enum
import uuid
from sqlalchemy import Column, String, Boolean, TIMESTAMP, Enum, Text, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.core.database import Base


class UserStatusEnum(str, enum.Enum):
    """User account status."""
    active = "active"
    suspended = "suspended"
    deleted = "deleted"


class AuthProviderEnum(str, enum.Enum):
    """Authentication provider types."""
    email_password = "email_password"  # Email + Password
    email_otp = "email_otp"            # Passwordless OTP
    google = "google"                  # Google OAuth


class UserRoleEnum(str, enum.Enum):
    """User role types."""
    user = "user"             # Regular user
    admin = "admin"           # Admin with full access
    super_admin = "super_admin"  # Super admin (root)


class AppUser(Base):
    """Core user table for FastAPI APP - Supports Password, OTP, and Google OAuth."""
    __tablename__ = "app_user"

    user_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(150), unique=True, nullable=False, index=True)
    display_name = Column(String(100), nullable=True)
    avatar_url = Column(Text, nullable=True)
    
    # Authentication - Password (nullable for Google/OTP users)
    password_hash = Column(String(255), nullable=True)
    
    # Authentication provider (primary method used at signup)
    auth_provider = Column(
        Enum(AuthProviderEnum, name="auth_provider_enum"),
        default=AuthProviderEnum.email_otp,
        server_default=AuthProviderEnum.email_otp.value,
        nullable=False,
    )
    google_id = Column(String(255), unique=True, nullable=True, index=True)  # Google OAuth ID
    
    # User role
    role = Column(
        Enum(UserRoleEnum, name="user_role_enum"),
        default=UserRoleEnum.user,
        server_default=UserRoleEnum.user.value,
        nullable=False,
        index=True,
    )
    
    # Account status
    status = Column(
        Enum(UserStatusEnum, name="user_status_enum"),
        default=UserStatusEnum.active,
        server_default=UserStatusEnum.active.value,
        nullable=False,
        index=True,
    )
    email_verified = Column(Boolean, default=False, nullable=False)  # Auto-verified via OTP or Google
    last_login_at = Column(TIMESTAMP(timezone=True), nullable=True)
    
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    refresh_tokens = relationship("RefreshToken", back_populates="user", cascade="all, delete-orphan")
    
    # Performance Indexes
    __table_args__ = (
        # Composite index for email + status lookup (faster authentication queries)
        Index('idx_app_user_email_status', 'email', 'status'),
        
        # Index for analytics and inactive user detection
        Index('idx_app_user_last_login', 'last_login_at', 
                postgresql_where=(status == 'active')),
    )
