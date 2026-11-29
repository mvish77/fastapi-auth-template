from fastapi import Request

def is_mobile_client(request: Request) -> bool:
    """Detect if request is from mobile app."""
    client_type = request.headers.get("X-Client-Type", "").lower()
    user_agent = request.headers.get("User-Agent", "").lower()
    
    return (
        client_type == "mobile" or
        "mobile" in user_agent or
        "android" in user_agent or
        "ios" in user_agent or
        request.headers.get("Authorization") is not None
    )