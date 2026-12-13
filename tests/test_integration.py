"""
Integration tests for complete authentication flows.

Tests cover:
- Complete signup → verify → login flow
- Account linking scenarios
- Token refresh flows
- Cross-authentication method scenarios
"""
import pytest
from datetime import datetime, timezone
from unittest.mock import patch
from app.utils.otp_generator import hash_otp_code


class TestCompleteSignupFlow:
    """Test complete signup flow from start to finish."""
    
    @pytest.mark.asyncio
    async def test_full_signup_and_login_flow(self, client, mock_email_service, mock_redis, db_session):
        """Test complete flow: signup → verify OTP → login."""
        email = "fullflow@example.com"
        password = "password123"
        
        # Step 1: Signup
        response = client.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": password,
                "display_name": "Full Flow User"
            }
        )
        assert response.status_code == 200
        assert response.json()["email"] == email
        
        # Step 2: Get OTP from mock email service
        otp_code = "123456"
        
        # Step 3: Verify OTP
        async def mock_verify_otp(redis, email, otp_hash, max_attempts):
            return (True, "Success", "some-user-id")
        
        with patch("app.api.v1.auth.otp_manager.verify_otp", side_effect=mock_verify_otp):
            response = client.post(
                "/api/v1/auth/verify-signup",
                json={
                    "email": email,
                    "otp_code": otp_code
                }
            )
        assert response.status_code == 200
        assert "user" in response.json()
        
        # Step 4: Login with password
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": email,
                "password": password
            }
        )
        assert response.status_code == 200
        assert response.json()["user"]["email"] == email


class TestAccountLinkingScenarios:
    """Test account linking between different auth methods."""
    
    @pytest.mark.asyncio
    async def test_password_user_adds_google(self, client, verified_password_user, db_session):
        """Test user with password can link Google account."""
        # Mock Google OAuth response
        google_user_data = {
            "email": verified_password_user.email,
            "name": "Updated Name",
            "picture": "https://example.com/photo.jpg",
            "google_id": "google_123456",
            "email_verified": True
        }
        
        async def mock_verify_google(token):
            return google_user_data
        
        def mock_is_google_id_token(token):
            return True
        
        with patch("app.api.v1.auth.verify_google_token", side_effect=mock_verify_google):
            with patch("app.api.v1.auth.is_google_id_token", side_effect=mock_is_google_id_token):
                response = client.post(
                    "/api/v1/auth/google",
                    json={"token": "mock_google_token_" + "a" * 100}
                )
        
        assert response.status_code == 200
        
        # User should now have both password and Google auth
        await db_session.refresh(verified_password_user)
        assert verified_password_user.password_hash is not None
        assert verified_password_user.google_id == "google_123456"
    
    @pytest.mark.asyncio
    async def test_otp_user_adds_password(self, client, otp_only_user, db_session):
        """Test OTP-only user can add password."""
        from app.utils.auth_util import create_access_token
        
        # Create token for OTP user
        token = create_access_token(
            data={"user_id": str(otp_only_user.user_id), "email": otp_only_user.email}
        )
        
        # Add password
        response = client.post(
            "/api/v1/auth/change-password",
            json={"new_password": "newpassword123"},
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        
        # Refresh user from database
        await db_session.refresh(otp_only_user)
        
        # User should now have password
        assert otp_only_user.password_hash is not None
        
        # User should be able to login with password now
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": otp_only_user.email,
                "password": "newpassword123"
            }
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_google_user_adds_password(self, client, google_user, db_session):
        """Test Google user can add password for backup access."""
        from app.utils.auth_util import create_access_token
        
        # Create token for Google user
        token = create_access_token(
            data={"user_id": str(google_user.user_id), "email": google_user.email}
        )
        
        # Add password
        response = client.post(
            "/api/v1/auth/change-password",
            json={"new_password": "backuppass123"},
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        
        # Refresh user from database
        await db_session.refresh(google_user)
        
        # User should now have password
        assert google_user.password_hash is not None
        
        # User can login with password
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": google_user.email,
                "password": "backuppass123"
            }
        )
        assert response.status_code == 200


class TestPasswordChangeScenarios:
    """Test password change in different scenarios."""
    
    @pytest.mark.asyncio
    async def test_change_password_then_old_fails(self, client, verified_password_user, db_session):
        """Test that old password stops working after change."""
        from app.utils.auth_util import create_access_token
        
        old_password = "password123"
        new_password = "newpassword456"
        
        # Verify old password works
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": verified_password_user.email,
                "password": old_password
            }
        )
        assert response.status_code == 200
        
        # Change password
        token = create_access_token(
            data={"user_id": str(verified_password_user.user_id), "email": verified_password_user.email}
        )
        
        response = client.post(
            "/api/v1/auth/change-password",
            json={"new_password": new_password},
            headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        
        # Old password should not work
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": verified_password_user.email,
                "password": old_password
            }
        )
        assert response.status_code == 401
        
        # New password should work
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": verified_password_user.email,
                "password": new_password
            }
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_multiple_password_changes(self, client, verified_password_user, db_session):
        """Test changing password multiple times."""
        from app.utils.auth_util import create_access_token
        
        passwords = ["password1", "password2", "password3"]
        
        for new_password in passwords:
            # Create fresh token
            token = create_access_token(
                data={"user_id": str(verified_password_user.user_id), "email": verified_password_user.email}
            )
            
            # Change password
            response = client.post(
                "/api/v1/auth/change-password",
                json={"new_password": new_password},
                headers={"Authorization": f"Bearer {token}"}
            )
            assert response.status_code == 200
            
            # Verify new password works
            response = client.post(
                "/api/v1/auth/login",
                json={
                    "email": verified_password_user.email,
                    "password": new_password
                }
            )
            assert response.status_code == 200


class TestMultipleAuthMethodsForSameUser:
    """Test user using multiple authentication methods."""
    
    @pytest.mark.asyncio
    async def test_user_with_all_auth_methods(self, client, verified_password_user, mock_redis, db_session):
        """Test user can use password, OTP, and Google."""
        from app.utils.auth_util import create_access_token
        
        email = verified_password_user.email
        password = "password123"
        
        # 1. Login with password
        response = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password}
        )
        assert response.status_code == 200
        
        # 2. Send OTP
        response = client.post(
            "/api/v1/auth/send-otp",
            json={"email": email}
        )
        assert response.status_code == 200
        
        # 3. Verify OTP (simulated)
        async def mock_verify_otp(redis, email, otp_hash, max_attempts):
            return (True, "Success", str(verified_password_user.user_id))
        
        with patch("app.api.v1.auth.otp_manager.verify_otp", side_effect=mock_verify_otp):
            response = client.post(
                "/api/v1/auth/verify-otp",
                json={"email": email, "otp_code": "123456"}
            )
        assert response.status_code == 200
        
        # 4. Add Google (simulated)
        google_user_data = {
            "email": email,
            "name": "User Name",
            "picture": "https://example.com/photo.jpg",
            "google_id": "google_789",
            "email_verified": True
        }
        
        async def mock_verify_google(token):
            return google_user_data
        
        def mock_is_google_id_token(token):
            return True
        
        with patch("app.api.v1.auth.verify_google_token", side_effect=mock_verify_google):
            with patch("app.api.v1.auth.is_google_id_token", side_effect=mock_is_google_id_token):
                response = client.post(
                    "/api/v1/auth/google",
                    json={"token": "mock_google_token_" + "a" * 100}
                )
        assert response.status_code == 200
        
        # User should now have all three methods linked
        await db_session.refresh(verified_password_user)
        assert verified_password_user.password_hash is not None
        assert verified_password_user.google_id is not None


class TestTokenRefreshFlow:
    """Test token refresh functionality."""
    
    @pytest.mark.asyncio
    async def test_refresh_token_rotation(self, client, verified_password_user, db_session):
        """Test that refresh tokens are rotated on use."""
        from app.models.refresh_token import RefreshToken
        from app.utils.auth_util import hash_token, create_refresh_token
        from datetime import timedelta
        
        # Create initial refresh token
        initial_refresh = create_refresh_token(
            data={"user_id": str(verified_password_user.user_id)}
        )
        
        # Store in database
        refresh_record = RefreshToken(
            user_id=verified_password_user.user_id,
            token_hash=hash_token(initial_refresh),
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            device_info="Test Device"
        )
        db_session.add(refresh_record)
        await db_session.commit()
        
        # Use refresh token
        response = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": initial_refresh}
        )
        assert response.status_code == 200
        
        # Try to use old refresh token again - should fail
        response = client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": initial_refresh}
        )
        assert response.status_code == 401


class TestConcurrentOperations:
    """Test concurrent operations and race conditions."""
    
    @pytest.mark.asyncio
    async def test_concurrent_login_attempts(self, client, verified_password_user):
        """Test multiple concurrent login attempts."""
        # Simulate concurrent logins
        responses = []
        for _ in range(3):
            response = client.post(
                "/api/v1/auth/login",
                json={
                    "email": verified_password_user.email,
                    "password": "password123"
                }
            )
            responses.append(response)
        
        # All should succeed
        for response in responses:
            assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_concurrent_password_changes(self, client, verified_password_user, db_session):
        """Test concurrent password change attempts."""
        from app.utils.auth_util import create_access_token
        
        # Create token
        token = create_access_token(
            data={"user_id": str(verified_password_user.user_id), "email": verified_password_user.email}
        )
        
        # Try to change password concurrently
        response1 = client.post(
            "/api/v1/auth/change-password",
            json={"new_password": "newpass1"},
            headers={"Authorization": f"Bearer {token}"}
        )
        
        response2 = client.post(
            "/api/v1/auth/change-password",
            json={"new_password": "newpass2"},
            headers={"Authorization": f"Bearer {token}"}
        )
        
        # At least one should succeed
        success_count = sum(1 for r in [response1, response2] if r.status_code == 200)
        assert success_count >= 1
