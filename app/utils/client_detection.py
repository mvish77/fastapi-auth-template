"""
Client type detection utilities.

Determines if the request is from a mobile app or web browser
to apply appropriate security measures.
"""
from fastapi import Request


def is_mobile_client(request: Request) -> bool:
    """
    Detect if request is from a mobile app.
    
    Mobile apps should send one of these headers:
    - X-Client-Type: mobile
    - X-Platform: ios|android|flutter|react-native
    
    Args:
        request: FastAPI request object
        
    Returns:
        True if mobile client, False if web browser
        
    Security Rationale:
    - Web browsers: Use httpOnly cookies (XSS protection)
    - Mobile apps: Use tokens in body (no cookie support)
    
    Example:
        # iOS/Android should send:
        headers = {
            "X-Client-Type": "mobile",
            "X-Platform": "ios"  # or "android"
        }
        
        # Web browsers don't need to send anything
    """
    # Check explicit mobile header
    client_type = request.headers.get("X-Client-Type", "").lower()
    if client_type == "mobile":
        return True
    
    # Check platform header
    platform = request.headers.get("X-Platform", "").lower()
    if platform in ["ios", "android", "flutter", "react-native"]:
        return True
    
    # Check User-Agent for mobile patterns (less reliable, fallback only)
    user_agent = request.headers.get("User-Agent", "").lower()
    mobile_indicators = [
        "okhttp",           # Android common HTTP client
        "alamofire",        # iOS common HTTP client
        "cfnetwork",        # iOS native networking
        "darwin",           # iOS/macOS
        "android",          # Android
        "flutter",          # Flutter
        "react native",     # React Native
        "expo",             # Expo (React Native)
    ]
    
    # Only use User-Agent as fallback if it's clearly a mobile SDK
    # (not a mobile browser like "Mobile Safari")
    if any(indicator in user_agent for indicator in mobile_indicators):
        # Exclude mobile browsers
        if "safari" not in user_agent and "chrome" not in user_agent and "firefox" not in user_agent:
            return True
    
    # Default to web browser (safest assumption)
    return False


def should_return_tokens_in_body(request: Request) -> bool:
    """
    Determine if tokens should be returned in response body.
    
    Security principle:
    - Web browsers: DON'T return tokens in body (XSS vulnerability)
    - Mobile apps: DO return tokens in body (no cookie support)
    
    Args:
        request: FastAPI request object
        
    Returns:
        True if tokens should be in body, False if cookies only
    """
    return is_mobile_client(request)
