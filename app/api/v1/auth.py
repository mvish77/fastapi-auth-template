import logging
from typing import Optional
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status, Response, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete, or_, update

from app.helpers.handle_cookies import set_auth_cookies, clear_auth_cookies, set_csrf_cookie
from app.helpers.google_auth import verify_google_token, verify_google_access_token, is_google_id_token
from app.utils.client_detection import should_return_tokens_in_body
from app.schemas.auth_schema import (
    SendOTPRequestSchema,
    SendOTPResponseSchema,
    SignupRequestSchema,
    SignupResponseSchema,
    VerifySignupRequestSchema,
    LoginRequestSchema,
    LoginResponseSchema,
    VerifyOTPRequestSchema,
    VerifyOTPResponseSchema,
    ChangePasswordRequestSchema,
    GoogleLoginRequestSchema,
    RefreshTokenRequestSchema,
    RefreshTokenResponseSchema,
    LogoutResponseSchema,
    UserResponseSchema,
    MessageResponseSchema,
    CsrfTokenResponseSchema,
    UpdateProfileRequestSchema,
)
from app.utils.auth_util import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_token,
    create_csrf_token,
    verify_csrf_token,
)
from app.utils.password_util import hash_password, verify_password
from app.core.config import settings
from app.core.redis import get_redis, rate_limit_by_ip, rate_limit_by_email
from app.models.app_users import AppUser, AuthProviderEnum, UserStatusEnum
from app.models.refresh_token import RefreshToken
from app.core.database import get_db
from app.utils.email_otp import send_otp_email
from app.utils.otp_generator import generate_otp_code, hash_otp_code
from app.utils.redis_otp import RedisOTPManager
from app.middleware.auth import get_refresh_token_from_request
from app.deps.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Authentication"])

# Initialize Redis OTP Manager
otp_manager = RedisOTPManager(otp_ttl=600)  # 10 minutes


# ============================================================================
# EMAIL + PASSWORD AUTHENTICATION
# ============================================================================

@router.post("/signup", response_model=SignupResponseSchema)
async def signup_with_password(
    request: Request,
    data: SignupRequestSchema,
    db: AsyncSession = Depends(get_db),
    redis: Optional[Redis] = Depends(get_redis)):
    """
    Signup with email and password.
    Sends OTP to email for verification. Account is created but not activated until OTP is verified.
    
    Rate limits:
    - 5 requests per 5 minutes per IP
    - 3 requests per hour per email
    """
    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Signup service temporarily unavailable"
        )
    
    # Apply rate limiting
    await rate_limit_by_ip(request, redis, "signup", limit=5, window=300)
    await rate_limit_by_email(redis, data.email, "signup", limit=3, window=3600)
    
    # Normalize email to lowercase
    email = data.email.lower()
    
    # Check if user already exists
    result = await db.execute(
        select(AppUser).where(AppUser.email == email)
    )
    existing_user = result.scalar_one_or_none()
    
    if existing_user:
        logger.warning(f"Signup attempt for existing email: {email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists. Please login instead."
        )
    
    # Hash password
    password_hash = hash_password(data.password)
    
    # Create user account (not activated yet, email_verified=False)
    display_name = data.display_name if data.display_name else email.split('@')[0]
    new_user = AppUser(
        email=email,
        display_name=display_name,
        password_hash=password_hash,
        auth_provider=AuthProviderEnum.email_password.value,
        email_verified=False,  # Will be set to True after OTP verification
        status=UserStatusEnum.active.value,
    )
    db.add(new_user)
    await db.flush()  # Get user_id without committing
    
    # Generate and store OTP
    otp_code = generate_otp_code()
    otp_hash = hash_otp_code(otp_code)
    
    await otp_manager.save_otp(
        redis=redis,
        email=email,
        otp_hash=otp_hash,
        user_id=str(new_user.user_id)
    )
    
    # Send OTP via email
    await send_otp_email(email, otp_code)
    
    # Commit user to database
    await db.commit()
    
    logger.info(f"New user signup initiated (pending verification): {email}")
    
    return SignupResponseSchema(email=email)


@router.post("/verify-signup", response_model=LoginResponseSchema)
async def verify_signup_otp(
    data: VerifySignupRequestSchema,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis: Optional[Redis] = Depends(get_redis)):
    """
    Verify OTP code to complete signup and activate account.
    Returns access and refresh tokens upon successful verification.
    
    Rate limits:
    - 10 requests per 10 minutes per IP
    - 5 attempts per OTP (tracked in Redis)
    """
    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Verification service temporarily unavailable"
        )
    
    # Apply rate limiting
    await rate_limit_by_ip(request, redis, "verify-signup", limit=10, window=600)
    
    # Normalize email
    email = data.email.lower()
    
    # Hash the provided OTP for comparison
    otp_hash = hash_otp_code(data.otp_code)
    
    # Verify OTP using Redis
    success, message, stored_user_id = await otp_manager.verify_otp(
        redis=redis,
        email=email,
        otp_hash=otp_hash,
        max_attempts=5
    )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message
        )
    
    # Find user
    result = await db.execute(
        select(AppUser).where(AppUser.email == email)
    )
    user = result.scalar_one_or_none()
    
    if not user:
        logger.error(f"User not found during signup verification: {email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification. Please signup again."
        )
    
    # Check if already verified
    if user.email_verified:
        logger.warning(f"Duplicate verification attempt for: {email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account already verified. Please login."
        )
    
    # Activate account
    current_time = datetime.now(timezone.utc)
    user.email_verified = True
    user.last_login_at = current_time
    
    # Create tokens
    access_token = create_access_token(
        data={"user_id": str(user.user_id), "email": user.email}
    )
    refresh_token = create_refresh_token(
        data={"user_id": str(user.user_id)}
    )
    
    # Save refresh token
    refresh_token_record = RefreshToken(
        user_id=user.user_id,
        token_hash=hash_token(refresh_token),
        expires_at=current_time + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        device_info=request.headers.get("User-Agent", "Unknown")[:255]
    )
    db.add(refresh_token_record)
    
    await db.commit()
    await db.refresh(user)
    
    logger.info(f"User account verified and activated: {email}")
    
    # Set httpOnly cookies (for web browsers)
    set_auth_cookies(response, access_token, refresh_token)
    
    # Return tokens in body ONLY for mobile clients
    return_tokens = should_return_tokens_in_body(request)
    
    return LoginResponseSchema(
        message="Account verified successfully",
        user=UserResponseSchema.model_validate(user),
        access_token=access_token if return_tokens else None,
        refresh_token=refresh_token if return_tokens else None,
    )


@router.post("/login", response_model=LoginResponseSchema)
async def login_with_password(
    data: LoginRequestSchema,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis: Optional[Redis] = Depends(get_redis)):
    """
    Login with email and password.
    
    Rate limits:
    - 10 requests per 10 minutes per IP
    - 5 failed attempts per hour per email (brute force protection)
    """
    # Apply rate limiting
    await rate_limit_by_ip(request, redis, "login", limit=10, window=600)
    
    # Normalize email
    email = data.email.lower()
    
    # Find user
    result = await db.execute(
        select(AppUser).where(AppUser.email == email)
    )
    user = result.scalar_one_or_none()
    
    if not user or not user.password_hash:
        # Perform dummy bcrypt check to prevent timing attacks
        verify_password("dummy_password_to_prevent_timing_attack", "$2b$12$dummyhashtopreventtimingattackanalysis0000000000000000000000")
        # Don't reveal if user exists or not (security best practice)
        logger.warning(f"Login attempt for non-existent or non-password user: {email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    # Verify password
    if not verify_password(data.password, user.password_hash):
        logger.warning(f"Failed login attempt for user: {email}")
        # Apply additional rate limiting for failed attempts
        if redis:
            await rate_limit_by_email(redis, email, "login-failed", limit=5, window=3600)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    # Check account status
    if user.status != UserStatusEnum.active.value:
        logger.warning(f"Login attempt for {user.status} account: {email}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access restricted. Please contact support."
        )
    
    # Check if email is verified
    if not user.email_verified:
        logger.warning(f"Login attempt for unverified account: {email}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email first. Check your inbox for the verification code."
        )
    
    # Update last login
    current_time = datetime.now(timezone.utc)
    user.last_login_at = current_time
    
    # Create tokens
    access_token = create_access_token(
        data={"user_id": str(user.user_id), "email": user.email}
    )
    refresh_token = create_refresh_token(
        data={"user_id": str(user.user_id)}
    )
    
    # Save refresh token
    refresh_token_record = RefreshToken(
        user_id=user.user_id,
        token_hash=hash_token(refresh_token),
        expires_at=current_time + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        device_info=request.headers.get("User-Agent", "Unknown")[:255]
    )
    db.add(refresh_token_record)
    
    await db.commit()
    await db.refresh(user)
    
    logger.info(f"User logged in with password: {email}")
    
    # Set httpOnly cookies (for web browsers)
    set_auth_cookies(response, access_token, refresh_token)
    
    # Return tokens in body ONLY for mobile clients
    return_tokens = should_return_tokens_in_body(request)
    
    return LoginResponseSchema(
        message="Login successful",
        user=UserResponseSchema.model_validate(user),
        access_token=access_token if return_tokens else None,
        refresh_token=refresh_token if return_tokens else None,
    )


@router.post("/change-password", response_model=MessageResponseSchema)
async def change_password(
    data: ChangePasswordRequestSchema,
    user: AppUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)):
    """
    Change password for authenticated user.
    No old password required - user must be authenticated via any method.
    
    This allows:
    - Users who signed up with password to change it
    - Users who signed up with OTP/Google to add a password
    
    **Authenticated users only**
    """
    # Hash new password
    new_password_hash = hash_password(data.new_password)
    
    # Update password
    user.password_hash = new_password_hash
    
    # If user was email_otp provider, upgrade to email_password
    if user.auth_provider == AuthProviderEnum.email_otp.value:
        user.auth_provider = AuthProviderEnum.email_password.value
    
    await db.commit()
    
    logger.info(f"Password changed for user: {user.email}")
    
    return MessageResponseSchema(
        message="Password changed successfully"
    )


# ============================================================================
# EMAIL + OTP AUTHENTICATION (LEGACY/ALTERNATIVE)
# ============================================================================

@router.post("/send-otp", response_model=SendOTPResponseSchema)
async def send_otp(
    request: Request,
    data: SendOTPRequestSchema,
    db: AsyncSession = Depends(get_db),
    redis: Optional[Redis] = Depends(get_redis)):
    """
    Send OTP code to email.
    Works for both signup (new users) and login (existing users).
    OTP stored in Redis with automatic 10-minute expiration.
    
    Rate limits:
    - 5 requests per 5 minutes per IP
    - 3 requests per hour per email
    """
    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OTP service temporarily unavailable"
        )
    
    # Apply rate limiting
    await rate_limit_by_ip(request, redis, "send-otp", limit=5, window=300)
    await rate_limit_by_email(redis, data.email, "send-otp", limit=3, window=3600)
    
    # Normalize email to lowercase
    email = data.email.lower()
    
    # Check if user exists
    result = await db.execute(
        select(AppUser).where(AppUser.email == email)
    )
    user = result.scalar_one_or_none()
    
    if user and user.status != UserStatusEnum.active.value:
        logger.warning(f"Login attempt for {user.status} account: {user.email}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access restricted. Please contact support."
        )
    
    # Check cooldown (60 seconds between OTP requests)
    in_cooldown, remaining = await otp_manager.check_cooldown(redis, email, cooldown_seconds=60)
    if in_cooldown:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {remaining} seconds before requesting a new verification code."
        )
    
    # Generate 6-digit OTP
    otp_code = generate_otp_code()
    otp_hash = hash_otp_code(otp_code)
    
    # Store OTP in Redis (auto-expires in 10 minutes)
    await otp_manager.save_otp(
        redis=redis,
        email=email,
        otp_hash=otp_hash,
        user_id=str(user.user_id) if user else None
    )
    
    # Send OTP via email
    await send_otp_email(email, otp_code)
    
    action = "Login" if user else "Signup"
    logger.info(f"{action} OTP sent to: {email}")
    
    return SendOTPResponseSchema()



@router.post("/verify-otp", response_model=VerifyOTPResponseSchema)
async def verify_otp(
    data: VerifyOTPRequestSchema,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis: Optional[Redis] = Depends(get_redis)):
    """
    Verify OTP code and login/signup user.
    If user doesn't exist, creates new account (signup).
    If user exists, logs them in (login).
    OTP verified from Redis using SHA-256 hash comparison.
    
    Rate limits:
    - 10 requests per 10 minutes per IP
    - 5 attempts per OTP (tracked in Redis)
    """
    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OTP service temporarily unavailable"
        )
    
    # Apply rate limiting
    await rate_limit_by_ip(request, redis, "verify-otp", limit=10, window=600)
    
    # Hash the provided OTP for comparison
    otp_hash = hash_otp_code(data.otp_code)
    current_time = datetime.now(timezone.utc)
    
    # Normalize email to lowercase
    email = data.email.lower()
    
    # Verify OTP using Redis
    success, message, stored_user_id = await otp_manager.verify_otp(
        redis=redis,
        email=email,
        otp_hash=otp_hash,
        max_attempts=5
    )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message
        )
    
    # Find or create user
    result = await db.execute(
        select(AppUser).where(AppUser.email == email)
    )
    user = result.scalar_one_or_none()
    
    is_new_user = False
    
    if not user:
        # Signup: Create new user
        user = AppUser(
            email=email,
            display_name=data.display_name if data.display_name else email.split('@')[0],
            email_verified=True,
            auth_provider="email_otp",
        )
        db.add(user)
        await db.flush()
        
        is_new_user = True
        logger.info(f"New user created via OTP: {user.email}")
    else:
        # Login: Check account status first
        if user.status != UserStatusEnum.active.value:
            logger.warning(f"Login attempt for {user.status} account: {user.email}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account access restricted. Please contact support."
            )
        
        # Update last login
        user.last_login_at = current_time
        logger.info(f"User logged in via OTP: {user.email}")
    
    # Create tokens
    access_token = create_access_token(
        data={"user_id": str(user.user_id), "email": user.email}
    )
    refresh_token = create_refresh_token(
        data={"user_id": str(user.user_id)}
    )
    
    # Save refresh token in database
    refresh_token_record = RefreshToken(
        user_id=user.user_id,
        token_hash=hash_token(refresh_token),
        expires_at=current_time + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        device_info=request.headers.get("User-Agent", "Unknown")[:255]
    )
    db.add(refresh_token_record)
    
    # Single commit for all changes
    await db.commit()
    await db.refresh(user)
    
    message = "Account created successfully" if is_new_user else "Login successful"
    
    # Set httpOnly cookies (for web browsers)
    set_auth_cookies(response, access_token, refresh_token)
    
    # Return tokens in body ONLY for mobile clients (XSS protection for web)
    return_tokens = should_return_tokens_in_body(request)
    
    return VerifyOTPResponseSchema(
        message=message,
        user=UserResponseSchema.model_validate(user),
        is_new_user=is_new_user,
        access_token=access_token if return_tokens else None,
        refresh_token=refresh_token if return_tokens else None,
    )



@router.post("/google", response_model=VerifyOTPResponseSchema)
async def google_login(
    data: GoogleLoginRequestSchema,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis: Optional[Redis] = Depends(get_redis)):
    """
    Authenticate user with Google OAuth.
    Creates account if user doesn't exist (signup).
    Logs in if user exists (login).
    
    Supports both ID tokens (older button) and access tokens (newer popup button).
    
    Rate limits:
    - 10 requests per 10 minutes per IP
    """
    # Apply rate limiting
    await rate_limit_by_ip(request, redis, "google-login", limit=10, window=600)  # 10 per 10 min
    
    # The button popup returns an access token. The older button returned an ID token.
    try:
        if is_google_id_token(data.token):
            google_user = await verify_google_token(data.token)
        else:
            google_user = await verify_google_access_token(data.token)
    except ValueError as e:
        logger.error(f"Google token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed. Please try again."
        )
        
    if not google_user.get('email_verified', False):
        logger.warning(f"Rejected Google login with unverified email: {google_user.get('email')}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your Google email address must be verified before you can log in."
        )
        
    # Normalize email to lowercase
    if google_user.get('email'):
        google_user['email'] = google_user['email'].lower()
    
    current_time = datetime.now(timezone.utc)
    
    # Single optimized query: Find user by google_id OR email in one go
    result = await db.execute(
        select(AppUser).where(
            or_(
                AppUser.google_id == google_user['google_id'],
                AppUser.email == google_user['email']
            )
        )
    )
    user = result.scalars().first()
    
    is_new_user = False
    
    if not user:
        # No user found - create new account
        user = AppUser(
            email=google_user['email'],
            display_name=google_user['name'],
            avatar_url=google_user['picture'],
            auth_provider=AuthProviderEnum.google.value,
            google_id=google_user['google_id'],
            email_verified=google_user['email_verified'],
        )
        db.add(user)
        await db.flush()  # Get user_id
        is_new_user = True
        logger.info(f"New Google user created: {user.email}")
    else:
        # User exists - handle account merging/linking
        if user.google_id and user.google_id != google_user['google_id']:
            # Email exists but different Google account
            logger.warning(f"Email {google_user['email']} already registered with different Google account")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email is already registered with a different Google account."
            )
        
        # Check account status before proceeding
        if user.status != UserStatusEnum.active.value:
            logger.warning(f"Login attempt for {user.status} account: {user.email}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account access restricted. Please contact support."
            )
        
        # Link Google account if not already linked (account merging)
        if not user.google_id:
            user.google_id = google_user['google_id']
            # Keep original auth_provider, just link Google
            logger.info(f"Google account linked to existing user: {user.email}")
        
        # Update last login and sync Google data
        user.last_login_at = current_time
        user.avatar_url = google_user['picture']  # Keep profile picture updated
        user.display_name = google_user['name']    # Keep name updated
        
        logger.info(f"Google user logged in: {user.email}")
    
    # Create tokens
    access_token = create_access_token(
        data={"user_id": str(user.user_id), "email": user.email}
    )
    refresh_token = create_refresh_token(
        data={"user_id": str(user.user_id)}
    )
    
    # Save refresh token
    refresh_token_record = RefreshToken(
        user_id=user.user_id,
        token_hash=hash_token(refresh_token),
        expires_at=current_time + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        device_info=request.headers.get("User-Agent", "Unknown")[:255]
    )
    db.add(refresh_token_record)
    
    # Single commit for all changes
    await db.commit()
    await db.refresh(user)
    
    message = "Account created successfully" if is_new_user else "Login successful"
    
    # Set httpOnly cookies (for web browsers)
    set_auth_cookies(response, access_token, refresh_token)
    
    # Return tokens in body ONLY for mobile clients (XSS protection for web)
    return_tokens = should_return_tokens_in_body(request)
    
    return VerifyOTPResponseSchema(
        message=message,
        user=UserResponseSchema.model_validate(user),
        is_new_user=is_new_user,
        access_token=access_token if return_tokens else None,
        refresh_token=refresh_token if return_tokens else None,
    )


@router.post("/refresh", response_model=RefreshTokenResponseSchema)
async def refresh_access_token(
    request: Request,
    response: Response,
    body: Optional[RefreshTokenRequestSchema] = None,
    db: AsyncSession = Depends(get_db)):
    """
    Refresh access token using refresh token.
    Accepts refresh token from cookie (web) or request body (mobile).
    
    Implements token rotation for security: old token is revoked, new token issued.
    """
    # Get refresh token from cookie or body
    refresh_token = await get_refresh_token_from_request(request)
    
    if not refresh_token and body:
        refresh_token = body.refresh_token
    
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token not provided"
        )
    
    # Decode refresh token
    try:
        payload = decode_token(refresh_token)
    except ValueError as e:
        logger.error(f"Refresh token decode failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session. Please login again."
        )
    
    # Verify token type
    if payload.get("type") != "refresh":
        logger.warning("Invalid token type received in refresh endpoint")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session. Please login again."
        )
    
    user_id = payload.get("user_id")
    if not user_id:
        logger.error("Missing user_id in refresh token payload")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session. Please login again."
        )
    
    # Verify refresh token in database with row lock
    token_hash = hash_token(refresh_token)
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash
        ).with_for_update()
    )
    token_record = result.scalar_one_or_none()
    
    if not token_record:
        logger.warning(f"Refresh token not found for user {user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please login again."
        )
        
    if token_record.revoked_at is not None:
        # Normalize timezone if needed (SQLite compatibility)
        revoked_at = token_record.revoked_at
        if revoked_at.tzinfo is None:
            revoked_at = revoked_at.replace(tzinfo=timezone.utc)
        
        # Check if the token was revoked very recently (grace period of 60 seconds)
        # This handles legitimate concurrent refresh requests from the same client
        time_since_revoked = datetime.now(timezone.utc) - revoked_at
        if time_since_revoked > timedelta(seconds=60):
            logger.error(f"🚨 SECURITY ALERT: Token reuse detected! Revoking all sessions for user {token_record.user_id}")
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == token_record.user_id)
                .values(revoked_at=datetime.now(timezone.utc))
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired. Please login again."
            )
        else:
            logger.info(f"Concurrent refresh token use detected within grace period for user {token_record.user_id}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token already refreshed. Please use the new session."
            )
    
    # Check if token is expired (normalize timezone if needed)
    expires_at = token_record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    
    if expires_at < datetime.now(timezone.utc):
        logger.info(f"Expired refresh token used by user {user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please login again."
        )
    
    # Fetch user and check status (convert user_id string to UUID)
    try:
        from uuid import UUID
        user_id_uuid = UUID(str(user_id))
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier"
        )
    
    result = await db.execute(
        select(AppUser).where(AppUser.user_id == user_id_uuid)
    )
    user = result.scalar_one_or_none()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )
    
    if user.status != UserStatusEnum.active.value:
        logger.warning(f"Login attempt for {user.status} account: {user.email}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access restricted. Please contact support."
        )
    
    # Support agent tokens if they exist
    token_client = token_record.client or "web"
    access_claims = {"user_id": str(user.user_id), "email": user.email}
    access_ttl = None
    if token_client == "agent":
        access_claims["client"] = "agent"
        access_claims["scope"] = "user"
        if token_record.oauth_client_id:
            access_claims["oauth_client_id"] = token_record.oauth_client_id
        if token_record.oauth_resource:
            access_claims["resource"] = token_record.oauth_resource
        access_ttl = timedelta(minutes=settings.AGENT_ACCESS_TOKEN_EXPIRE_MINUTES) if hasattr(settings, 'AGENT_ACCESS_TOKEN_EXPIRE_MINUTES') else None

    # Create new access token
    access_token = create_access_token(data=access_claims, expires_delta=access_ttl)
    
    # Rotate refresh token: revoke old, issue new (security best practice)
    token_record.revoked_at = datetime.now(timezone.utc)
    
    # Create new refresh token
    new_refresh_token = create_refresh_token(
        data={"user_id": str(user.user_id)}
    )
    
    # Save new refresh token in database
    new_token_record = RefreshToken(
        user_id=user.user_id,
        token_hash=hash_token(new_refresh_token),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        device_info=request.headers.get("User-Agent", "Unknown")[:255],
        client=token_client,
        oauth_client_id=getattr(token_record, 'oauth_client_id', None),
        oauth_resource=getattr(token_record, 'oauth_resource', None),
    )
    db.add(new_token_record)
    await db.commit()
    
    logger.info(f"Access and refresh tokens rotated for user: {user.email}")
    
    # Update both access and refresh token cookies (for web browsers)
    set_auth_cookies(response, access_token, new_refresh_token)
    
    # Return tokens in body ONLY for mobile clients (XSS protection for web)
    return_tokens = should_return_tokens_in_body(request)
    
    return RefreshTokenResponseSchema(
        access_token=access_token if return_tokens else None,
        refresh_token=new_refresh_token if return_tokens else None
    )


@router.post("/logout", response_model=LogoutResponseSchema)
async def logout(
    request: Request,
    response: Response,
    body: Optional[RefreshTokenRequestSchema] = None,
    db: AsyncSession = Depends(get_db)):
    """
    Logout user and revoke refresh token.
    """
    # Get refresh token
    refresh_token = await get_refresh_token_from_request(request)
    
    if not refresh_token and body:
        refresh_token = body.refresh_token
    
    if refresh_token:
        # Revoke refresh token in database
        token_hash = hash_token(refresh_token)
        result = await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        token_record = result.scalar_one_or_none()
        
        if token_record:
            token_record.revoked_at = datetime.now(timezone.utc)
            await db.commit()
            logger.info(f"User logged out (session revoked): {token_record.user_id}")
        else:
            logger.info("Logout requested but no matching session found.")
    else:
        logger.info("Logout requested but no refresh token provided.")
    
    # Clear cookies
    clear_auth_cookies(response)
    
    return LogoutResponseSchema()


@router.get("/csrf-token", response_model=CsrfTokenResponseSchema)
async def get_csrf_token(request: Request, response: Response):
    """
    Get CSRF token for state-changing operations.
    Only needed for web browsers using cookie authentication.

    The token is returned in the body because the frontend and API are
    different origins, so page JavaScript cannot read the API cookie.

    A still-valid cookie is reused. Issuing a new token on every page load
    replaced the cookie while other tabs kept sending the previous header.
    """
    existing = request.cookies.get("csrf_token")
    csrf_token = existing if existing and verify_csrf_token(existing) else create_csrf_token()

    set_csrf_cookie(response, csrf_token)
    return CsrfTokenResponseSchema(csrf_token=csrf_token)


@router.get("/me", response_model=UserResponseSchema)
async def get_current_user_info(user: AppUser = Depends(get_current_user)):
    """
    Get current authenticated user information.
    """
    return UserResponseSchema.model_validate(user)


@router.patch("/profile", response_model=UserResponseSchema)
async def update_profile(
    data: UpdateProfileRequestSchema,
    user: AppUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)):
    """
    Update user profile information.
    
    Currently supports updating:
    - display_name (2-100 characters, alphanumeric with spaces)
    
    **Authenticated users only**
    """
    # Update display name
    user.display_name = data.display_name
    
    await db.commit()
    await db.refresh(user)
    
    logger.info(f"User {user.user_id} updated profile: display_name='{data.display_name}'")
    
    return UserResponseSchema.model_validate(user)

