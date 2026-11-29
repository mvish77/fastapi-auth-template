# Quick Start Guide

Get up and running with the FastAPI Authentication Template in 5 minutes.

---

## 🚀 Setup (3 Steps)

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment
Create `.env` file:
```env
# Database
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/myapp

# JWT Secret Keys (CHANGE THESE!)
JWT_SECRET_KEY=your-secret-key-here-change-in-production
CSRF_SECRET_KEY=your-csrf-secret-key-here

# Email Service (Resend)
RESEND_API_KEY=re_your_api_key_here
EMAIL_FROM=noreply@yourdomain.com

# Redis
REDIS_URL=redis://localhost:6379/0

# Google OAuth (optional)
GOOGLE_CLIENT_ID=your-google-client-id
```

### 3. Run Migration & Start
```bash
# Run database migration
alembic upgrade head

# Start the server
uvicorn app.main:app --reload
```

✅ **Done!** Visit http://localhost:8000/docs

---

## 📋 Authentication Methods

| Method | Signup Endpoint | Login Endpoint | Notes |
|--------|----------------|----------------|-------|
| **Email + Password** | `/auth/signup` → `/auth/verify-signup` | `/auth/login` | Requires OTP verification |
| **Email + OTP** | `/auth/send-otp` → `/auth/verify-otp` | Same as signup | Passwordless |
| **Google OAuth** | `/auth/google` | `/auth/google` | One-step process |

---

## 🎯 Common Flows

### Flow 1: Signup with Password
```bash
# Step 1: Signup
POST /auth/signup
{
  "email": "user@example.com",
  "password": "mypass123",
  "display_name": "John Doe"
}

# Step 2: Check email for 6-digit OTP

# Step 3: Verify OTP
POST /auth/verify-signup
{
  "email": "user@example.com",
  "otp_code": "123456"
}
# ✅ Returns: access_token, refresh_token, user data
```

### Flow 2: Login with Password
```bash
POST /auth/login
{
  "email": "user@example.com",
  "password": "mypass123"
}
# ✅ Returns: access_token, refresh_token, user data
```

### Flow 3: Passwordless OTP
```bash
# Step 1: Request OTP
POST /auth/send-otp
{
  "email": "user@example.com"
}

# Step 2: Verify OTP (creates account if new user)
POST /auth/verify-otp
{
  "email": "user@example.com",
  "otp_code": "123456"
}
# ✅ Returns: access_token, refresh_token, user data
```

### Flow 4: Google OAuth
```bash
POST /auth/google
{
  "token": "google_id_token_or_access_token"
}
# ✅ Returns: access_token, refresh_token, user data
```

---

## 🔐 Authenticated Requests

### Using Bearer Token (Mobile/API)
```bash
GET /auth/me
Headers:
  Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

### Using Cookies (Web Browser)
```javascript
fetch('/auth/me', {
  credentials: 'include' // Automatically sends httpOnly cookies
})
```

---

## 🔧 Common Operations

### Change Password
```bash
POST /auth/change-password
Headers:
  Authorization: Bearer YOUR_ACCESS_TOKEN
Body:
{
  "new_password": "newpass456"
}
```

### Get Current User
```bash
GET /auth/me
Headers:
  Authorization: Bearer YOUR_ACCESS_TOKEN
```

### Update Profile
```bash
PATCH /auth/profile
Headers:
  Authorization: Bearer YOUR_ACCESS_TOKEN
Body:
{
  "display_name": "New Name"
}
```

### Refresh Access Token
```bash
POST /auth/refresh
# Web: Sends refresh_token via httpOnly cookie automatically
# Mobile: Send in body
{
  "refresh_token": "your_refresh_token"
}
```

### Logout
```bash
POST /auth/logout
# Web: Automatically revokes cookie
# Mobile: Send refresh_token in body
{
  "refresh_token": "your_refresh_token"
}
```

---

## 🎨 Frontend Integration

### React Hook Example
```javascript
import { useState } from 'react';

export const useAuth = () => {
  const [user, setUser] = useState(null);

  const signup = async (email, password, displayName) => {
    const res = await fetch('/api/v1/auth/signup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, display_name: displayName })
    });
    return await res.json();
  };

  const verifySignup = async (email, otpCode) => {
    const res = await fetch('/api/v1/auth/verify-signup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ email, otp_code: otpCode })
    });
    const data = await res.json();
    setUser(data.user);
    return data;
  };

  const login = async (email, password) => {
    const res = await fetch('/api/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ email, password })
    });
    const data = await res.json();
    setUser(data.user);
    return data;
  };

  const logout = async () => {
    await fetch('/api/v1/auth/logout', {
      method: 'POST',
      credentials: 'include'
    });
    setUser(null);
  };

  return { user, signup, verifySignup, login, logout };
};
```

---

## ⚡ Testing with curl

### Quick Test Script
```bash
#!/bin/bash

# 1. Signup
echo "1. Signing up..."
SIGNUP_RESPONSE=$(curl -s -X POST http://localhost:8000/api/v1/auth/signup \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"test123","display_name":"Test User"}')
echo $SIGNUP_RESPONSE

# 2. Enter OTP manually
read -p "Enter OTP code from email: " OTP_CODE

# 3. Verify signup
echo "3. Verifying OTP..."
VERIFY_RESPONSE=$(curl -s -X POST http://localhost:8000/api/v1/auth/verify-signup \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"test@example.com\",\"otp_code\":\"$OTP_CODE\"}")
echo $VERIFY_RESPONSE

# Extract access token (requires jq)
ACCESS_TOKEN=$(echo $VERIFY_RESPONSE | jq -r '.access_token')

# 4. Get current user
echo "4. Getting user info..."
curl -X GET http://localhost:8000/api/v1/auth/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"

echo ""
echo "✅ All tests passed!"
```

---

## 📊 Database Queries

### Check Users
```sql
-- View all users
SELECT user_id, email, display_name, auth_provider, email_verified, created_at 
FROM app_user;

-- Check password users
SELECT email, auth_provider, email_verified 
FROM app_user 
WHERE password_hash IS NOT NULL;

-- Check Google users
SELECT email, google_id, auth_provider 
FROM app_user 
WHERE google_id IS NOT NULL;
```

### Check Refresh Tokens
```sql
-- Active sessions
SELECT rt.user_id, au.email, rt.created_at, rt.expires_at, rt.device_info
FROM refresh_token rt
JOIN app_user au ON rt.user_id = au.user_id
WHERE rt.revoked_at IS NULL
ORDER BY rt.created_at DESC;
```

---

## 🐛 Common Issues

### Issue: OTP not received
**Solution:**
- Check RESEND_API_KEY is set
- Check Redis is running: `redis-cli ping`
- Check application logs

### Issue: "Invalid email or password"
**Solution:**
- Password is case-sensitive
- Account must be verified (check email)
- Check if account is active (not suspended)

### Issue: "Session expired"
**Solution:**
- Refresh your access token: `POST /auth/refresh`
- Or login again

### Issue: Rate limit exceeded
**Solution:**
- Wait for the specified time
- Different rate limits for different endpoints
- Use Redis to clear rate limits if needed: `redis-cli FLUSHDB`

---

## 🔍 Debugging

### Check Redis
```bash
# Connect to Redis
redis-cli

# List all keys
KEYS *

# Check OTP
KEYS otp:*

# Check rate limits
KEYS rate_limit:*

# Get value
GET key_name
```

### Check Logs
```bash
# If using default logging
tail -f app.log

# Or check console output when running with uvicorn
```

### Check Database
```bash
# Connect to PostgreSQL
psql -h localhost -U postgres -d myapp

# List tables
\dt

# Describe app_user table
\d app_user

# Check if migration ran
SELECT * FROM alembic_version;
```

---

## 📚 Documentation

- **[API Documentation](./API_AUTHENTICATION.md)** - Complete API reference
- **[Migration Guide](./MIGRATION_GUIDE.md)** - Detailed setup instructions
- **[Changelog](./CHANGELOG.md)** - Version history and changes

---

## 🎓 Need Help?

1. Check **FastAPI Swagger UI**: http://localhost:8000/docs
2. Check **ReDoc**: http://localhost:8000/redoc
3. Review the logs
4. Test with Postman or curl
5. Check database directly

---

## ✅ Checklist

Before going to production:

- [ ] Change JWT_SECRET_KEY to a secure random value
- [ ] Change CSRF_SECRET_KEY to a secure random value
- [ ] Configure proper DATABASE_URL
- [ ] Set up email service (RESEND_API_KEY)
- [ ] Set up Redis for production
- [ ] Configure CORS_ALLOWED_ORIGINS
- [ ] Set ENV=production
- [ ] Test all authentication flows
- [ ] Run database migration on production database
- [ ] Set up proper logging and monitoring
- [ ] Configure SSL/HTTPS
- [ ] Set secure cookie settings for production
- [ ] Test rate limiting
- [ ] Set up backup strategy for PostgreSQL

---

**Happy coding! 🚀**
