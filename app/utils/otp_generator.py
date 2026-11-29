import random
import hashlib


def generate_otp_code() -> str:
    """Generate a random 6-digit OTP code."""
    return str(random.randint(100000, 999999))


def hash_otp_code(otp_code: str) -> str:
    """Hash OTP code using SHA-256 for database storage."""
    return hashlib.sha256(otp_code.encode()).hexdigest()
