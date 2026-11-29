# Test Suite Documentation

## Overview

Comprehensive test suite for the FastAPI authentication system covering:
- ✅ **Unit Tests** - Individual function and component testing
- ✅ **Integration Tests** - End-to-end flow testing
- ✅ **Security Tests** - Vulnerability and attack vector testing
- ✅ **Edge Cases** - Boundary conditions and error handling

---

## Test Structure

```
tests/
├── __init__.py                  # Test package initialization
├── conftest.py                  # Pytest fixtures and configuration
├── test_password_auth.py        # Password authentication tests
├── test_security.py             # Security-focused tests
├── test_integration.py          # Integration and flow tests
└── README.md                    # This file
```

---

## Running Tests

### Run All Tests
```bash
pytest
```

### Run Specific Test File
```bash
pytest tests/test_password_auth.py
```

### Run Specific Test Class
```bash
pytest tests/test_password_auth.py::TestSignupWithPassword
```

### Run Specific Test Function
```bash
pytest tests/test_password_auth.py::TestSignupWithPassword::test_signup_success
```

### Run Tests with Coverage
```bash
pytest --cov=app --cov-report=html
# View report: open htmlcov/index.html
```

### Run Tests by Marker
```bash
# Run only security tests
pytest -m security

# Run only unit tests
pytest -m unit

# Run only integration tests
pytest -m integration
```

### Run Tests in Parallel
```bash
# Install pytest-xdist first: pip install pytest-xdist
pytest -n auto
```

### Run Tests with Verbose Output
```bash
pytest -v
```

### Run Tests with Print Statements
```bash
pytest -s
```

### Stop on First Failure
```bash
pytest -x
```

---

## Test Categories

### 1. Password Authentication Tests (`test_password_auth.py`)

#### Signup Tests
- ✅ Valid signup with email + password
- ✅ Duplicate email rejection
- ✅ Password validation (min 6 chars)
- ✅ Invalid email format
- ✅ SQL injection in email
- ✅ XSS attempt in display_name
- ✅ Unicode password support

#### OTP Verification Tests
- ✅ Successful OTP verification
- ✅ Wrong OTP code
- ✅ Already verified account
- ✅ Non-existent user
- ✅ Invalid OTP format

#### Login Tests
- ✅ Successful login
- ✅ Wrong password
- ✅ Non-existent user
- ✅ Unverified account
- ✅ Suspended account
- ✅ OTP-only user (no password)
- ✅ Case-sensitive password
- ✅ Case-insensitive email
- ✅ Timing attack resistance

#### Change Password Tests
- ✅ Successful password change
- ✅ Unauthenticated access denied
- ✅ Invalid token rejected
- ✅ Weak password rejected
- ✅ Old password stops working

---

### 2. Security Tests (`test_security.py`)

#### Password Hashing
- ✅ Unique salt per password
- ✅ Verification works correctly
- ✅ Hash is not reversible
- ✅ Empty password handling
- ✅ Very long password handling
- ✅ Unicode password handling
- ✅ bcrypt format verification
- ✅ Timing attack resistance

#### Token Security
- ✅ Token contains user data
- ✅ Token has expiration
- ✅ Expired token rejected
- ✅ Invalid token rejected
- ✅ Tampered token rejected
- ✅ Proper signing with secret
- ✅ Cannot forge tokens
- ✅ Refresh vs access token type

#### Authorization
- ✅ Protected endpoints require auth
- ✅ Expired token rejected
- ✅ Cannot use another user's token

#### Injection Attacks
- ✅ SQL injection prevention
- ✅ Command injection prevention
- ✅ LDAP injection prevention
- ✅ XML/XXE injection prevention

#### Session Security
- ✅ Token reuse after logout prevented
- ✅ Multiple device sessions supported

#### Data Exposure Prevention
- ✅ Error messages don't expose internals
- ✅ Stack traces not exposed
- ✅ User enumeration prevented

#### Password Policy
- ✅ Minimum length enforced
- ✅ Maximum length enforced
- ✅ Requirements documented

---

### 3. Integration Tests (`test_integration.py`)

#### Complete Flows
- ✅ Full signup → verify → login flow
- ✅ Account linking (password + Google)
- ✅ OTP user adds password
- ✅ Google user adds password
- ✅ Password change flows
- ✅ Multiple auth methods per user
- ✅ Token refresh rotation
- ✅ Concurrent operations

---

## Test Coverage Goals

| Component | Target Coverage | Current Status |
|-----------|----------------|----------------|
| Password Auth Endpoints | 95%+ | ✅ |
| Password Utilities | 100% | ✅ |
| Security Functions | 95%+ | ✅ |
| Token Management | 90%+ | ✅ |
| Database Models | 85%+ | ✅ |
| Overall | 90%+ | ⏳ |

---

## Security Test Scenarios

### 1. **SQL Injection**
```python
# Tests malicious SQL in email field
"admin@example.com' OR '1'='1"
"admin@example.com'; DROP TABLE app_user; --"
```

### 2. **XSS Attacks**
```python
# Tests script injection in display_name
"<script>alert('XSS')</script>"
```

### 3. **Brute Force Protection**
```python
# Tests multiple failed login attempts
# Should trigger rate limiting
```

### 4. **Password Timing Attacks**
```python
# Tests that verification time is consistent
# Prevents user enumeration
```

### 5. **Token Tampering**
```python
# Tests that modified tokens are rejected
# Ensures JWT signature validation
```

### 6. **Account Enumeration**
```python
# Tests that error messages don't reveal user existence
# Same error for existing/non-existing users
```

---

## Fixtures Available

### Database Fixtures
- `db_session` - Async database session
- `test_engine` - Test database engine

### User Fixtures
- `verified_password_user` - User with password, verified
- `unverified_password_user` - User with password, not verified
- `otp_only_user` - User without password (OTP only)
- `google_user` - User signed up with Google
- `suspended_user` - Suspended user account

### Token Fixtures
- `valid_access_token` - Valid JWT access token
- `valid_refresh_token` - Valid JWT refresh token

### Service Fixtures
- `mock_redis` - Mock Redis client
- `mock_email_service` - Mock email sending service
- `client` - FastAPI test client with overrides

---

## Writing New Tests

### Example Unit Test
```python
@pytest.mark.asyncio
async def test_my_feature(client, verified_password_user):
    """Test description."""
    response = client.post(
        "/api/v1/auth/endpoint",
        json={"key": "value"}
    )
    
    assert response.status_code == 200
    assert response.json()["expected_key"] == "expected_value"
```

### Example Security Test
```python
@pytest.mark.asyncio
async def test_sql_injection_prevention(client):
    """Test SQL injection is prevented."""
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "admin' OR '1'='1",
            "password": "anypass"
        }
    )
    
    assert response.status_code in [401, 422]
    # Verify no SQL error details exposed
    assert "sql" not in str(response.json()).lower()
```

---

## Continuous Integration

### GitHub Actions Example
```yaml
name: Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'
      - name: Install dependencies
        run: |
          pip install -r requirements-test.txt
      - name: Run tests
        run: |
          pytest --cov=app --cov-report=xml
      - name: Upload coverage
        uses: codecov/codecov-action@v3
```

---

## Test Maintenance

### Regular Tasks
- [ ] Run full test suite before commits
- [ ] Update tests when adding features
- [ ] Maintain 90%+ code coverage
- [ ] Review security tests quarterly
- [ ] Update fixtures as models change

### When to Write Tests
1. **Before fixing a bug** - Write test that reproduces it
2. **When adding features** - Write tests for new code
3. **When refactoring** - Ensure tests pass before/after
4. **For security fixes** - Add security regression tests

---

## Troubleshooting

### Tests Fail with Database Errors
```bash
# Delete test database and retry
rm test.db
pytest
```

### Tests Hang
```bash
# Run with timeout
pytest --timeout=10
```

### Import Errors
```bash
# Install test requirements
pip install -r requirements-test.txt
```

### Coverage Not Working
```bash
# Install coverage plugin
pip install pytest-cov
pytest --cov=app
```

---

## Performance Benchmarks

| Test Suite | Tests | Time | Coverage |
|------------|-------|------|----------|
| Unit Tests | ~40 | <5s | 85%+ |
| Integration Tests | ~15 | <10s | 90%+ |
| Security Tests | ~30 | <15s | 95%+ |
| **Total** | **~85** | **<30s** | **90%+** |

---

## Best Practices

1. **Keep tests fast** - Use mocks for external services
2. **Test one thing** - Each test should have a single assertion focus
3. **Clear names** - Test names should describe what they test
4. **Arrange-Act-Assert** - Follow AAA pattern
5. **Independent tests** - Tests should not depend on each other
6. **Clean fixtures** - Reset state between tests
7. **Mock external calls** - Don't hit real APIs/databases in unit tests
8. **Security first** - Always test security implications

---

## Security Testing Tools

### Static Analysis
```bash
# Check for security issues
bandit -r app/

# Check dependencies for vulnerabilities
safety check
```

### Code Quality
```bash
# Format code
black app/ tests/

# Check imports
isort app/ tests/

# Lint code
flake8 app/ tests/
pylint app/
```

### Type Checking
```bash
# Check types
mypy app/
```

---

## Coverage Reports

### Generate HTML Report
```bash
pytest --cov=app --cov-report=html
open htmlcov/index.html
```

### Generate Terminal Report
```bash
pytest --cov=app --cov-report=term-missing
```

### Generate XML Report (for CI)
```bash
pytest --cov=app --cov-report=xml
```

---

## Contributing Tests

When contributing new tests:
1. Follow existing test patterns
2. Add docstrings to test functions
3. Use appropriate fixtures
4. Test both success and failure cases
5. Include security considerations
6. Update this README if adding new test categories

---

## Resources

- [Pytest Documentation](https://docs.pytest.org/)
- [FastAPI Testing](https://fastapi.tiangolo.com/tutorial/testing/)
- [OWASP Testing Guide](https://owasp.org/www-project-web-security-testing-guide/)
- [SQLAlchemy Testing](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites)

---

**Test Coverage Target: 90%+**  
**Security Tests: Mandatory for all auth endpoints**  
**Run tests before every commit!** ✅
