"""Password hashing and verification utilities using bcrypt."""
import bcrypt
import hashlib


def hash_password(password: str) -> str:
    """
    Hash a password using bcrypt.
    For passwords >72 bytes, pre-hash with SHA-256 for bcrypt 5.0 compatibility.
    
    Args:
        password: Plain text password
        
    Returns:
        Hashed password as string
    """
    password_bytes = password.encode('utf-8')
    
    # bcrypt has 72-byte limit; pre-hash long passwords with SHA-256
    if len(password_bytes) > 72:
        password_bytes = hashlib.sha256(password_bytes).hexdigest().encode('ascii')
    
    # Generate salt and hash password
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a password against its hash.
    Handles pre-hashed passwords for bcrypt 5.0 compatibility.
    
    Args:
        plain_password: Plain text password to verify
        hashed_password: Hashed password to compare against
        
    Returns:
        True if password matches, False otherwise
    """
    try:
        password_bytes = plain_password.encode('utf-8')
        
        # bcrypt has 72-byte limit; pre-hash long passwords with SHA-256
        if len(password_bytes) > 72:
            password_bytes = hashlib.sha256(password_bytes).hexdigest().encode('ascii')
        
        return bcrypt.checkpw(
            password_bytes,
            hashed_password.encode('utf-8')
        )
    except Exception:
        return False
