from uuid import UUID
from datetime import datetime
from typing import Annotated, Optional, Union
from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator, AfterValidator


# ============================================================================
# VALIDATORS
# ============================================================================

def validate_no_null_bytes(v: str) -> str:
    """Reject passwords containing null bytes."""
    if '\x00' in v:
        raise ValueError('Password cannot contain null bytes')
    return v


# ============================================================================
# TYPE ALIASES (Annotated Types with Constraints)
# ============================================================================

# OTP Code: exactly 6 digits
OTPCode = Annotated[str, StringConstraints(min_length=6, max_length=6, strip_whitespace=True, pattern=r'^\d{6}$')]

# Display name: 2-100 characters, stripped of whitespace
DisplayName = Annotated[str, StringConstraints(min_length=2, max_length=100, strip_whitespace=True)]

# Password: minimum 6 characters, no null bytes
Password = Annotated[
    str, 
    StringConstraints(min_length=6, max_length=128, strip_whitespace=True),
    AfterValidator(validate_no_null_bytes)
]

# Refresh token: minimum 20 characters
RefreshToken = Annotated[str, StringConstraints(min_length=20, strip_whitespace=True)]

# Google ID token: 100-2000 characters
GoogleIDToken = Annotated[str, StringConstraints(min_length=100, max_length=2000, strip_whitespace=True)]


# ============================================================================
# REQUEST SCHEMAS
# ============================================================================

class SendOTPRequestSchema(BaseModel):
    """Send OTP to email (works for both signup and login)."""
    email: EmailStr = Field(..., description="User email address")


class SignupRequestSchema(BaseModel):
    """Signup with email and password (requires OTP verification)."""
    email: EmailStr = Field(..., description="User email address")
    password: Password = Field(..., description="Password (minimum 6 characters)")
    display_name: Optional[DisplayName] = Field(
        None,
        description="Display name (optional, defaults to email username)"
    )


class VerifySignupRequestSchema(BaseModel):
    """Verify OTP code to complete signup."""
    email: EmailStr = Field(..., description="User email address")
    otp_code: OTPCode = Field(..., description="6-digit OTP code")


class LoginRequestSchema(BaseModel):
    """Login with email and password."""
    email: EmailStr = Field(..., description="User email address")
    password: Password = Field(..., description="Password")


class VerifyOTPRequestSchema(BaseModel):
    """Verify OTP code and login/signup."""
    email: EmailStr = Field(..., description="User email address")
    otp_code: OTPCode = Field(..., description="6-digit OTP code")
    display_name: Optional[DisplayName] = Field(
        None,
        description="Display name (only needed for first-time signup, ignored for existing users)"
    )


class ChangePasswordRequestSchema(BaseModel):
    """Change password for authenticated user (no old password required)."""
    new_password: Password = Field(..., description="New password (minimum 6 characters)")


class RefreshTokenRequestSchema(BaseModel):
    """Refresh token request schema (for mobile apps)."""
    refresh_token: RefreshToken = Field(..., description="Refresh token for obtaining new access token")


class GoogleLoginRequestSchema(BaseModel):
    """Google OAuth login request schema."""
    token: GoogleIDToken = Field(..., description="Google ID token or access token from OAuth flow")


class UpdateProfileRequestSchema(BaseModel):
    """Update user profile request schema."""
    display_name: DisplayName = Field(..., description="Updated display name (2-100 characters)")


class CsrfTokenResponseSchema(BaseModel):
    """CSRF token response schema."""
    csrf_token: str = Field(..., description="CSRF token for state-changing operations")


# ============================================================================
# RESPONSE SCHEMAS
# ============================================================================

class UserResponseSchema(BaseModel):
    """User information response schema."""
    user_id: Union[str, UUID]
    email: str
    display_name: Optional[str]
    avatar_url: Optional[str]
    auth_provider: str  # 'email_otp' or 'google'
    role: str  # 'user', 'admin', 'super_admin'
    status: str  # 'active', 'suspended', 'deleted'
    email_verified: bool
    created_at: datetime

    @field_validator('user_id', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        """Convert UUID to string."""
        if isinstance(v, UUID):
            return str(v)
        return v

    class Config:
        from_attributes = True


class SendOTPResponseSchema(BaseModel):
    """Send OTP response schema."""
    message: str = "OTP sent to your email"
    expires_in: int = 600  # 10 minutes in seconds


class SignupResponseSchema(BaseModel):
    """Signup response schema (OTP sent for verification)."""
    message: str = "Account created. Please verify your email with the OTP sent."
    email: str
    expires_in: int = 600  # 10 minutes in seconds


class LoginResponseSchema(BaseModel):
    """Login response schema."""
    message: str = "Login successful"
    user: UserResponseSchema
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in: int = 3600  # 1 hour in seconds


class VerifyOTPResponseSchema(BaseModel):
    """Verify OTP and login response schema."""
    message: str
    user: UserResponseSchema
    is_new_user: bool  # True if account was just created
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in: int = 3600  # 1 hour in seconds


class RefreshTokenResponseSchema(BaseModel):
    """Refresh token response schema."""
    message: str = "Token refreshed successfully"
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None  # New refresh token (token rotation)
    token_type: str = "bearer"
    expires_in: int = 3600  # 1 hour in seconds


class LogoutResponseSchema(BaseModel):
    """Logout response schema."""
    message: str = "Logged out successfully"


class MessageResponseSchema(BaseModel):
    """Generic message response schema."""
    message: str
