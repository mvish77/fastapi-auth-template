import uuid
from sqlalchemy import Column, String, TIMESTAMP, ForeignKey, Text, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.core.database import Base


class RefreshToken(Base):
    """Refresh tokens for hybrid JWT authentication."""
    __tablename__ = "refresh_token"

    token_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    
    token_hash = Column(String(255), unique=True, nullable=False, index=True)
    expires_at = Column(TIMESTAMP(timezone=True), nullable=False)
    revoked_at = Column(TIMESTAMP(timezone=True), nullable=True)
    
    # Optional: Track device/client info
    device_info = Column(Text, nullable=True)  # User-Agent, IP, etc.
    
    # Optional: OAuth/agent-specific fields
    client = Column(String(50), nullable=True)  # 'web', 'mobile', 'agent'
    oauth_client_id = Column(String(255), nullable=True)
    oauth_resource = Column(String(255), nullable=True)
    
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)
    last_used_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    user = relationship("AppUser", back_populates="refresh_tokens")
    
    # Performance Indexes
    __table_args__ = (
        # Composite index for fetching active refresh tokens for a user (10-50x faster)
        Index('idx_refresh_token_user_active', 'user_id', 'revoked_at', 
                postgresql_where=(revoked_at.is_(None))),
        
        # Composite index for expired token cleanup queries
        Index('idx_refresh_token_expires', 'expires_at', 
                postgresql_where=(revoked_at.is_(None))),
    )
