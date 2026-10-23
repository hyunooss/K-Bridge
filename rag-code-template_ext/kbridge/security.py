"""Verify Java JWTs locally, then confirm their active session with Java."""
import base64
import hashlib
import hmac
import json
import math
import os
import time
from urllib.parse import urlparse
import httpx
from fastapi import HTTPException, Request
from .config import feature

def _decode(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def _check_java_session(token, claims):
    """Never cache this check: logout/revocation must affect every service."""
    unavailable = 'Login verification is temporarily unavailable. Please try again.'
    base = os.getenv('JAVA_BASE_URL', 'http://127.0.0.1:8081').strip().rstrip('/')
    try:
        parsed = urlparse(base)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError()
        response = httpx.get(base + '/api/auth/check',
            headers={'Authorization': 'Bearer ' + token},
            timeout=httpx.Timeout(2.0, connect=1.0), follow_redirects=False, trust_env=False)
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, unavailable) from None
    if response.status_code == 401:
        raise HTTPException(401, 'session_expired_or_revoked')
    if response.status_code == 403:
        raise HTTPException(403, 'session_access_forbidden')
    if response.status_code != 200:
        raise HTTPException(503, unavailable)
    try:
        result = response.json()
        user = result.get('user') if isinstance(result, dict) else None
        if not isinstance(user, dict) or result.get('ok') is not True:
            raise ValueError()
        ident = user.get('id')
        if isinstance(ident, bool) or not isinstance(ident, (int, str)) or not str(ident).isdigit():
            raise ValueError()
        if not isinstance(user.get('username'), str) or not user['username'] or user.get('role') not in {'user', 'admin'}:
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(503, unavailable) from None
    if str(ident) != claims['sub'] or user['username'] != claims['username']:
        raise HTTPException(401, 'session_identity_mismatch')
    if user['role'] != claims['role']:
        # The session is still valid, but the DB role changed after JWT issuance.
        # The client can refresh once instead of treating this as a logout.
        raise HTTPException(403, 'session_role_changed_refresh_required')


def verify_token(token):
    secret = os.getenv('JWT_SECRET', '')
    if len(secret) < 32:
        raise HTTPException(503, 'Authentication configuration is unavailable.')
    try:
        if not isinstance(token, str) or len(token) > 8192:
            raise ValueError()
        header, payload, signature = token.split('.')
        h = json.loads(_decode(header))
        if not isinstance(h, dict) or h.get('alg') != 'HS256':
            raise ValueError()
        expected = hmac.new(secret.encode(), (header + '.' + payload).encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _decode(signature)):
            raise ValueError()
        claims = json.loads(_decode(payload))
        if not isinstance(claims, dict):
            raise ValueError()
        now = time.time()
        if claims.get('iss') != os.getenv('JWT_ISSUER', 'simple-auth-server'):
            raise ValueError()
        if not isinstance(claims.get('exp'), (int, float)) or isinstance(claims['exp'], bool) or not math.isfinite(claims['exp']) or claims['exp'] <= now:
            raise ValueError()
        for key in ('nbf', 'iat'):
            if key in claims and (not isinstance(claims[key], (int, float)) or isinstance(claims[key], bool) or not math.isfinite(claims[key])):
                raise ValueError()
        if claims.get('nbf', 0) > now or claims.get('iat', 0) > now + 60:
            raise ValueError()
        if not isinstance(claims.get('sub'), str) or not claims['sub'].isdigit() or not isinstance(claims.get('username'), str) or not claims['username'] or claims.get('role') not in {'user','admin'}:
            raise ValueError()
        sid = claims.get('sid')
        if not isinstance(sid, str) or not sid or len(sid) > 128 or sid.strip() != sid:
            raise ValueError()
    except (ValueError, TypeError, KeyError, OverflowError, json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(401, 'Invalid or expired login. Please sign in again.') from None
    _check_java_session(token, claims)
    return claims

def current_user(request: Request):
    auth = request.headers.get('authorization', '')
    if auth:
        parts = auth.split(' ', 1)
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            raise HTTPException(401, 'Invalid authorization header')
        token = parts[1]
    else:
        cookie = os.getenv('AUTH_COOKIE_NAME', 'KBRIDGE_ACCESS_TOKEN').strip() or 'KBRIDGE_ACCESS_TOKEN'
        token = request.cookies.get(cookie)
    if not token:
        raise HTTPException(401, 'Please sign in.')
    return verify_token(token)

def admin_user(request: Request):
    user = current_user(request)
    if not feature('admin'):
        raise HTTPException(404, 'Feature disabled.')
    if user.get('role') != 'admin':
        raise HTTPException(403, 'Administrator access required.')
    return user

def public_url(value):
    p = urlparse(value)
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.port not in (None, 443):
        raise ValueError('An HTTPS source URL is required.')
    return value

