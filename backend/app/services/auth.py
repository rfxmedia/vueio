from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar, Token
from pathlib import Path
from typing import Optional

from fastapi import Cookie, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import UserSession
from app.services.agent_keys import resolve_agent_key_record, touch_agent_key
from app.services.user_access import (
    canonical_user_role,
    effective_app_access,
    is_admin_user,
    normalize_app_access,
)

settings = get_settings()
SESSION_TTL_SECONDS = settings.SESSION_COOKIE_MAX_AGE
SESSION_TOUCH_INTERVAL_SECONDS = 300
PBKDF2_ITERATIONS = 310000
PBKDF2_PREFIX = 'pbkdf2_sha256'
_request_agent_key: ContextVar[str | None] = ContextVar('vueio_request_agent_key', default=None)
_request_agent_identity: ContextVar[dict | None] = ContextVar('vueio_request_agent_identity', default=None)
_request_agent_user: ContextVar[tuple[str, dict] | None] = ContextVar('vueio_request_agent_user', default=None)
_request_internal_call: ContextVar[bool] = ContextVar('vueio_request_internal_call', default=False)
_users_cache_lock = threading.Lock()
_users_cache_key: tuple[str, int, int, int] | None = None
_users_cache_data: dict[str, dict] | None = None
# Set only on requests the MCP server makes inside the engine. Clients cannot
# set ASGI scope keys, so this marks a call as coming from /api/mcp.
INTERNAL_CALL_SCOPE_KEY = 'vueio.internal_call'
OAUTH_ACCESS_TOKEN_PREFIX = 'vueio_oat_'


def set_request_agent_key(agent_key: str | None) -> Token:
    """Expose the request's alternate credential to legacy session dependencies."""
    return _request_agent_key.set((agent_key or '').strip() or None)


def reset_request_agent_key(token: Token) -> None:
    _request_agent_key.reset(token)


def get_request_agent_key() -> str | None:
    return _request_agent_key.get()


def set_request_internal_call(internal: bool) -> Token:
    return _request_internal_call.set(bool(internal))


def reset_request_internal_call(token: Token) -> None:
    _request_internal_call.reset(token)


def _oauth_agent_identity(agent_key: str) -> dict | None:
    # Sign in with Vue.io tokens are bound to the MCP server: they work only
    # on the calls it makes, never sent straight to the API.
    if not _request_internal_call.get():
        return None
    from app.services.oauth import resolve_access_token
    return resolve_access_token(agent_key)


def credential_is_current(user: dict | None, issued_at: float | None) -> bool:
    """Credentials belong to this account lifetime and its latest password reset."""
    return bool(user) and (issued_at or 0) >= max(user.get('created_at') or 0, user.get('credentials_changed_at') or 0)


def agent_credential_from_headers(headers) -> str | None:
    scheme, _, token = (headers.get('authorization') or '').partition(' ')
    if scheme.lower() == 'bearer':
        return token.strip() or 'invalid'
    return headers.get('x-vueio-agent-key')


def request_agent_credential(request) -> str | None:
    return agent_credential_from_headers(request.headers)


def resolve_request_agent_context(
    agent_key: str | None,
    *,
    touch: bool = True,
) -> tuple[dict | None, dict | None]:
    """Identify an agent-key request and its active user once, before routes run.

    An explicit agent credential wins over a browser cookie.
    """
    if not agent_key:
        return None, None
    if agent_key.startswith(OAUTH_ACCESS_TOKEN_PREFIX):
        identity = _oauth_agent_identity(agent_key)
        if identity is None:
            return None, None
        return identity, load_users().get(identity['user_id'])
    db = SessionLocal()
    try:
        record = resolve_agent_key_record(db, agent_key)
        if record is None:
            return None, None
        user = load_users().get(record.user_id)
        if not credential_is_current(user, record.created_at):
            return None, None
        if touch:
            touch_agent_key(record, db)
        return {'key_id': record.id, 'name': record.name, 'user_id': record.user_id}, user
    finally:
        db.close()


def resolve_request_agent_identity(agent_key: str | None, session_id: str | None = None) -> dict | None:
    """Identify an agent-key request once, before routes run.

    An explicit agent credential wins over a browser cookie.
    Used for attribution and retries, never for permission decisions.
    """
    identity, _user = resolve_request_agent_context(agent_key, touch=False)
    return identity


def set_request_agent_identity(identity: dict | None) -> Token:
    return _request_agent_identity.set(identity)


def reset_request_agent_identity(token: Token) -> None:
    _request_agent_identity.reset(token)


def get_request_agent_identity() -> dict | None:
    return _request_agent_identity.get()


def set_request_agent_user(agent_key: str | None, user: dict | None) -> Token:
    normalized_key = (agent_key or '').strip()
    if not normalized_key or user is None:
        return _request_agent_user.set(None)
    return _request_agent_user.set((normalized_key, _clone_user_record(user)))


def reset_request_agent_user(token: Token) -> None:
    _request_agent_user.reset(token)


def get_request_agent_user(agent_key: str | None = None) -> dict | None:
    cached = _request_agent_user.get()
    if cached is None:
        return None
    cached_key, cached_user = cached
    if agent_key is not None and cached_key != (agent_key or '').strip():
        return None
    return _clone_user_record(cached_user)


def _legacy_sha256_hash(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, PBKDF2_ITERATIONS)
    return f"{PBKDF2_PREFIX}${PBKDF2_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(derived).decode()}"


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    if password_hash.startswith(f'{PBKDF2_PREFIX}$'):
        try:
            _prefix, iterations_s, salt_b64, derived_b64 = password_hash.split('$', 3)
            iterations = int(iterations_s)
            salt = base64.b64decode(salt_b64.encode())
            expected = base64.b64decode(derived_b64.encode())
            candidate = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, iterations)
            return hmac.compare_digest(candidate, expected)
        except Exception:
            return False
    candidate = _legacy_sha256_hash(password)
    try:
        return hmac.compare_digest(candidate, password_hash)
    except Exception:
        return candidate == password_hash


def needs_password_rehash(password_hash: str | None) -> bool:
    return not bool(password_hash and password_hash.startswith(f'{PBKDF2_PREFIX}$'))


def _normalize_user_records(users: dict) -> dict:
    normalized: dict = {}
    for username, record in (users or {}).items():
        item = dict(record or {})
        item.pop('permissions', None)
        item['role'] = canonical_user_role(item.get('role'))
        item['app_access'] = normalize_app_access(item.get('app_access'))
        normalized[username] = item
    return normalized


@contextlib.contextmanager
def _locked_users_file(exclusive: bool):
    settings.users_file.parent.mkdir(parents=True, exist_ok=True)
    lock_path = settings.users_file.with_suffix(settings.users_file.suffix + '.lock')
    with open(lock_path, 'a+') as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def _fsync_parent(path: Path) -> None:
    try:
        directory_fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def _clone_value(value):
    if isinstance(value, dict):
        return {key: _clone_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone_value(item) for item in value]
    return value


def _clone_user_record(record: dict) -> dict:
    return {key: _clone_value(item) for key, item in record.items()}


def _clone_users_map(users: dict[str, dict]) -> dict[str, dict]:
    return {username: _clone_user_record(record) for username, record in users.items()}


def invalidate_users_cache() -> None:
    global _users_cache_key, _users_cache_data
    with _users_cache_lock:
        _users_cache_key = None
        _users_cache_data = None


def _users_file_stat_key(path: Path) -> tuple[str, int, int, int] | None:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    return (str(path), st.st_ino, st.st_mtime_ns, st.st_size)


def load_users() -> dict:
    """Load users from JSON file with stat-keyed in-memory caching."""
    global _users_cache_key, _users_cache_data
    path = settings.users_file
    stat_key = _users_file_stat_key(path)
    if stat_key is not None:
        with _users_cache_lock:
            if _users_cache_key == stat_key and _users_cache_data is not None:
                return _clone_users_map(_users_cache_data)
    with _locked_users_file(exclusive=False):
        stat_key = _users_file_stat_key(path)
        if stat_key is None:
            invalidate_users_cache()
            return {}
        with _users_cache_lock:
            if _users_cache_key == stat_key and _users_cache_data is not None:
                return _clone_users_map(_users_cache_data)
        users = _read_users_unlocked()
        after_key = _users_file_stat_key(path)
        with _users_cache_lock:
            if after_key is not None:
                _users_cache_key = after_key
                _users_cache_data = _clone_users_map(users)
            else:
                _users_cache_key = None
                _users_cache_data = None
        return users


def save_users(users: dict) -> None:
    """Save users to JSON file."""
    with _locked_users_file(exclusive=True):
        try:
            _write_users_unlocked(users)
        finally:
            invalidate_users_cache()


def _read_users_unlocked() -> dict:
    if not settings.users_file.exists():
        return {}
    with open(settings.users_file, 'r') as handle:
        users = json.load(handle)
    return _normalize_user_records(users)


def _write_users_unlocked(users: dict) -> None:
    normalized = _normalize_user_records(users)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f'.{settings.users_file.name}.',
        suffix='.tmp',
        dir=settings.users_file.parent,
        text=True,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(normalized, handle, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, settings.users_file)
        invalidate_users_cache()
        _fsync_parent(settings.users_file)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        finally:
            raise


def mutate_users(mutator: Callable[[dict], object]) -> object:
    """Hold the users.json write lock across read, mutation, normalize, and replace."""
    with _locked_users_file(exclusive=True):
        try:
            users = _read_users_unlocked()
            result = mutator(users)
            _write_users_unlocked(users)
            return result
        finally:
            invalidate_users_cache()


def mutate_users_and_revoke_sessions(
    mutator: Callable[[dict], object],
    user_id: str,
    *,
    exclude_session_id: str | None = None,
) -> object:
    """Change or delete an account and revoke its credentials under the user lock."""
    from app.services.agent_keys import delete_user_agent_keys
    from app.services.oauth import delete_user_grants

    with _locked_users_file(exclusive=True):
        try:
            users = _read_users_unlocked()
            result = mutator(users)
            if user_id in users:
                users[user_id]['credentials_changed_at'] = time.time()
            destroy_user_sessions(user_id, exclude_session_id=exclude_session_id)
            delete_user_agent_keys(user_id)
            delete_user_grants(user_id)
            _write_users_unlocked(users)
            return result
        finally:
            invalidate_users_cache()


def serialize_auth_user(user: dict) -> dict:
    return {
        'id': user['id'],
        'username': user['username'],
        'display_name': user.get('display_name') or user['username'],
        'role': canonical_user_role(user.get('role')),
        'app_access': effective_app_access(user),
    }


def upgrade_user_password_hash(username: str, password: str) -> None:
    def mutator(users: dict) -> None:
        user = users.get(username)
        if not user:
            return
        if not needs_password_rehash(user.get('password_hash')):
            return
        user['password_hash'] = hash_password(password)

    mutate_users(mutator)


def create_session(user_id: str) -> str:
    session_id = str(uuid.uuid4())
    now = time.time()
    db = SessionLocal()
    try:
        db.add(UserSession(id=session_id, user_id=user_id, created_at=now, last_accessed=now, expires_at=now + SESSION_TTL_SECONDS))
        db.commit()
        return session_id
    finally:
        db.close()


def authenticate_and_create_session(username: str, password: str) -> tuple[dict, str]:
    """Verify credentials and create the session under one users-file read lock."""
    with _locked_users_file(exclusive=False):
        users = _read_users_unlocked()
        if not users:
            raise HTTPException(status_code=409, detail='Initial setup required')

        user = users.get(username)
        if not user or not verify_password(password, user.get('password_hash') or ''):
            raise HTTPException(status_code=401, detail='Invalid credentials')

        session_id = create_session(user['id'])
        should_rehash = needs_password_rehash(user.get('password_hash'))

    if should_rehash:
        upgrade_user_password_hash(user['username'], password)
    return user, session_id


def destroy_session(session_id: Optional[str]) -> None:
    if not session_id:
        return
    db = SessionLocal()
    try:
        db.query(UserSession).filter(UserSession.id == session_id).delete()
        db.commit()
    finally:
        db.close()


def destroy_user_sessions(user_id: str, *, exclude_session_id: str | None = None) -> None:
    db = SessionLocal()
    try:
        query = db.query(UserSession).filter(UserSession.user_id == user_id)
        if exclude_session_id:
            query = query.filter(UserSession.id != exclude_session_id)
        query.delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def get_user_from_session(
    session_id: str | None,
    *,
    allow_agent_fallback: bool = True,
    touch: bool = True,
    db: Session | None = None,
) -> Optional[dict]:
    agent_key = get_request_agent_key()
    if agent_key:
        return get_user_from_agent_key(agent_key) if allow_agent_fallback else None
    if not session_id:
        return get_user_from_agent_key(agent_key) if allow_agent_fallback else None

    now = time.time()
    owns_db = db is None
    query_db = SessionLocal() if owns_db else db
    try:
        session = query_db.query(UserSession).filter(UserSession.id == session_id).first()
        if not session:
            return get_user_from_agent_key(agent_key) if allow_agent_fallback else None
        if session.expires_at <= now:
            if owns_db:
                query_db.delete(session)
                query_db.commit()
            else:
                with SessionLocal() as write_db:
                    write_db.query(UserSession).filter(UserSession.id == session_id).delete()
                    write_db.commit()
            return get_user_from_agent_key(agent_key) if allow_agent_fallback else None
        user_id = session.user_id
        needs_touch = bool(touch and (now - (session.last_accessed or 0)) >= SESSION_TOUCH_INTERVAL_SECONDS)
        if needs_touch:
            if owns_db:
                session.last_accessed = now
                session.expires_at = now + SESSION_TTL_SECONDS
                query_db.commit()
            else:
                with SessionLocal() as write_db:
                    write_db.query(UserSession).filter(UserSession.id == session_id).update(
                        {'last_accessed': now, 'expires_at': now + SESSION_TTL_SECONDS},
                        synchronize_session=False,
                    )
                    write_db.commit()
    finally:
        if owns_db:
            query_db.close()

    users = load_users()
    user = users.get(user_id)
    if user:
        return user
    return get_user_from_agent_key(agent_key) if allow_agent_fallback else None


def get_user_from_agent_key(agent_key: str | None) -> Optional[dict]:
    if not agent_key:
        return None
    cached_user = get_request_agent_user(agent_key)
    if cached_user is not None:
        return cached_user
    if agent_key.startswith(OAUTH_ACCESS_TOKEN_PREFIX):
        identity = _oauth_agent_identity(agent_key)
        if identity is None:
            return None
        user = load_users().get(identity['user_id'])
        if not user:
            raise HTTPException(status_code=401, detail='The person who connected this app is no longer active')
        return user
    db = SessionLocal()
    try:
        record = resolve_agent_key_record(db, agent_key)
        if record is None:
            return None
        touch_agent_key(record, db)
        user_id = record.user_id
        issued_at = record.created_at
    finally:
        db.close()

    users = load_users()
    user = users.get(user_id)
    if not credential_is_current(user, issued_at):
        raise HTTPException(status_code=401, detail='This agent key is no longer valid')
    return user


def get_request_user(
    vueio_session: str | None = Cookie(None),
    agent_key: str | None = Header(None, alias='X-Vueio-Agent-Key'),
) -> tuple[dict, str]:
    agent_key = get_request_agent_key() or agent_key
    if agent_key:
        user = get_user_from_agent_key(agent_key)
        if user:
            return user, 'agent_key'
        raise HTTPException(status_code=401, detail='This agent credential is not valid')
    user = get_user_from_session(vueio_session, allow_agent_fallback=False)
    if user:
        return user, 'session'
    raise HTTPException(status_code=401, detail='Authentication required')


def require_auth(vueio_session: str | None = Cookie(None)) -> dict:
    user = get_user_from_session(vueio_session)
    if not user:
        raise HTTPException(status_code=401, detail='Not authenticated')
    return user


def require_admin(vueio_session: str | None = Cookie(None)) -> dict:
    user = require_auth(vueio_session)
    if not is_admin_user(user):
        raise HTTPException(status_code=403, detail='Admin access required')
    return user


AGENT_CREDENTIAL_DETAIL = (
    'Agents cannot manage credentials: passwords, accounts with passwords, agent keys '
    'or integration tokens. Sign in to Vue.io to do this.'
)


def require_signed_in_user(vueio_session: str | None) -> dict:
    """Require the person's own browser session; agent keys never qualify.

    Credentials stay human-only, so a leaked agent key cannot create, revive,
    or replace credentials for itself or anyone else.
    """
    if get_request_agent_key():
        raise HTTPException(status_code=403, detail=AGENT_CREDENTIAL_DETAIL)
    user = get_user_from_session(vueio_session, allow_agent_fallback=False)
    if user:
        return user
    raise HTTPException(status_code=401, detail='Authentication required')
