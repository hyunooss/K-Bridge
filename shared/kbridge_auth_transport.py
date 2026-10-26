"""Bounded Java session checks; never cache or bypass an authorization result."""
import atexit
import threading
import time
from urllib.parse import urlparse

import httpx


UNAVAILABLE = 'Login verification is temporarily unavailable. Please try again.'


class SessionCheckError(Exception):
    def __init__(self, status_code=503, detail=UNAVAILABLE):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class SessionVerifier:
    """One instance per service process; no retries and no stored caller tokens.

    Eight active checks and eight waiting callers are permitted by default.
    Waiting for admission is bounded separately from HTTP phase timeouts.
    Three consecutive upstream failures open the circuit for two seconds;
    only one recovery probe may run. 401/403 are healthy upstream responses.
    """

    def __init__(self, *, client=None, clock=time.monotonic, max_in_flight=8,
                 max_waiters=8, wait_timeout=0.05, failure_threshold=3,
                 recovery_seconds=2.0):
        if (max_in_flight < 1 or max_waiters < 0 or wait_timeout < 0
                or failure_threshold < 1 or recovery_seconds <= 0):
            raise ValueError('Invalid session transport limits')
        self._clock = clock
        self._wait_timeout = wait_timeout
        self._threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._capacity = threading.BoundedSemaphore(max_in_flight + max_waiters)
        self._slots = threading.BoundedSemaphore(max_in_flight)
        self._lock = threading.Lock()
        self._failures = 0
        self._open_until = None
        self._probe = False
        self._generation = 0
        self._timeout = httpx.Timeout(2.0, connect=1.0, pool=wait_timeout)
        self._client = client if client is not None else httpx.Client(
            timeout=self._timeout, trust_env=False, follow_redirects=False,
            limits=httpx.Limits(max_connections=max_in_flight,
                               max_keepalive_connections=max_in_flight,
                               keepalive_expiry=5.0))
        if client is None:
            atexit.register(self._client.close)

    def _blocked(self):
        return self._open_until is not None and (
            self._clock() < self._open_until or self._probe)

    def _admit(self):
        with self._lock:
            if self._blocked():
                raise SessionCheckError()
            probe = self._open_until is not None
            if probe:
                self._probe = True
            return self._generation, probe

    def _record(self, generation, probe, failed):
        with self._lock:
            # A completion from before the circuit opened cannot close it.
            if generation != self._generation:
                return
            if failed:
                self._failures += 1
                if probe or self._failures >= self._threshold:
                    self._open_until = self._clock() + self._recovery_seconds
                    self._probe = False
                    self._generation += 1
            else:
                self._failures = 0
                if probe:
                    self._open_until = None
                    self._probe = False
                    self._generation += 1

    @staticmethod
    def _validate(response, claims):
        if response.status_code == 401:
            raise SessionCheckError(401, 'session_expired_or_revoked')
        if response.status_code == 403:
            raise SessionCheckError(403, 'session_access_forbidden')
        if response.status_code != 200:
            raise SessionCheckError()
        try:
            result = response.json()
            user = result.get('user') if isinstance(result, dict) else None
            if not isinstance(user, dict) or result.get('ok') is not True:
                raise ValueError()
            ident = user.get('id')
            if isinstance(ident, bool) or not isinstance(ident, (int, str)) or not str(ident).isdigit():
                raise ValueError()
            if (not isinstance(user.get('username'), str) or not user['username']
                    or not isinstance(user.get('role'), str) or user['role'] not in {'user', 'admin'}):
                raise ValueError()
        except (ValueError, TypeError):
            raise SessionCheckError() from None
        if str(ident) != claims['sub'] or user['username'] != claims['username']:
            raise SessionCheckError(401, 'session_identity_mismatch')
        if user['role'] != claims['role']:
            raise SessionCheckError(403, 'session_role_changed_refresh_required')

    def check(self, token, claims, base):
        try:
            base = base.strip().rstrip('/')
            parsed = urlparse(base)
            if (parsed.scheme not in {'http', 'https'} or not parsed.hostname
                    or parsed.username or parsed.password or parsed.query or parsed.fragment):
                raise ValueError()
            # Force validation of a malformed port before acquiring resources.
            parsed.port
        except (ValueError, TypeError, AttributeError):
            raise SessionCheckError() from None
        with self._lock:
            if self._blocked():
                raise SessionCheckError()
        if not self._capacity.acquire(blocking=False):
            raise SessionCheckError()
        acquired = False
        try:
            acquired = self._slots.acquire(timeout=self._wait_timeout)
            if not acquired:
                raise SessionCheckError()
            generation, probe = self._admit()
            failed = True
            try:
                # Build a fresh Request, not Client.build_request/get: a pooled
                # client's cookie jar must never forward another caller's cookie.
                request = httpx.Request('GET', base + '/api/auth/check',
                    headers={'Authorization': 'Bearer ' + token},
                    extensions={'timeout': self._timeout.as_dict()})
                response = self._client.send(request, follow_redirects=False)
                self._validate(response, claims)
                failed = False
            except SessionCheckError as error:
                failed = error.status_code == 503
                raise
            except (httpx.HTTPError, ValueError):
                raise SessionCheckError() from None
            finally:
                self._record(generation, probe, failed)
        finally:
            if acquired:
                self._slots.release()
            self._capacity.release()
