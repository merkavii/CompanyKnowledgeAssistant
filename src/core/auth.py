import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Dict, Iterable, List, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from src.core.settings import settings

_PBKDF2_ITERATIONS = 120_000
_bearer_scheme = HTTPBearer(auto_error=False)

DOCUMENT_WRITE_ROLES = ("manager", "devops", "admin")


class AuthenticatedUser(BaseModel):
    username: str
    roles: List[str]
    full_name: str = ""


class _StoredUser(BaseModel):
    username: str
    password_hash: str
    roles: List[str]
    full_name: str = ""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random per-user salt."""
    salt_hex = salt or secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt_hex}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        algorithm, iterations_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        derived = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations_str),
        )
        return hmac.compare_digest(derived.hex(), expected_hex)
    except Exception:
        return False


def create_access_token(
    username: str,
    roles: List[str],
    full_name: str = "",
    expires_minutes: Optional[int] = None,
    secret_key: Optional[str] = None,
) -> str:
    """Create a signed HS256 JWT access token carrying server-verified user roles."""
    ttl_minutes = expires_minutes if expires_minutes is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "roles": roles,
        "full_name": full_name,
        "iat": now,
        "exp": now + ttl_minutes * 60,
    }
    signing_input = ".".join(
        [
            _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
            _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
        ]
    )
    key = (secret_key or settings.AUTH_SECRET_KEY).encode("utf-8")
    signature = hmac.new(key, signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(signature)}"


def decode_access_token(token: str, secret_key: Optional[str] = None) -> AuthenticatedUser:
    """Verify an HS256 JWT signature and expiration and return the authenticated user."""
    try:
        header_b64, payload_b64, sig_b64 = token.split(".", 2)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token format.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    key = (secret_key or settings.AUTH_SECRET_KEY).encode("utf-8")
    expected_sig = hmac.new(key, signing_input, hashlib.sha256).digest()

    try:
        actual_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token signature.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() >= exp:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    username = payload.get("sub")
    roles = payload.get("roles")
    if not username or not isinstance(roles, list):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token claims.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthenticatedUser(
        username=username,
        roles=[str(r) for r in roles],
        full_name=str(payload.get("full_name", "")),
    )


def _default_users() -> Dict[str, _StoredUser]:
    defaults = [
        ("employee", "employee123", ["employee"], "Standard Employee"),
        ("manager", "manager123", ["employee", "manager"], "Department Manager"),
        ("devops", "devops123", ["employee", "devops"], "DevOps Engineer"),
        ("admin", "admin123", ["employee", "manager", "devops", "admin"], "System Admin"),
    ]
    return {
        username: _StoredUser(
            username=username,
            password_hash=hash_password(password),
            roles=roles,
            full_name=full_name,
        )
        for username, password, roles, full_name in defaults
    }


def _load_users() -> Dict[str, _StoredUser]:
    if not settings.AUTH_USERS_JSON:
        return _default_users()

    raw_users = json.loads(settings.AUTH_USERS_JSON)
    users: Dict[str, _StoredUser] = {}
    for item in raw_users:
        pw_hash = item.get("password_hash")
        if not pw_hash and item.get("password"):
            pw_hash = hash_password(item["password"])
        if not pw_hash:
            raise ValueError(f"User '{item.get('username')}' is missing password or password_hash.")
        user = _StoredUser(
            username=item["username"],
            password_hash=pw_hash,
            roles=list(item.get("roles", ["employee"])),
            full_name=item.get("full_name", ""),
        )
        users[user.username] = user
    return users


_USER_CACHE: Optional[Dict[str, _StoredUser]] = None


def get_user_directory(refresh: bool = False) -> Dict[str, _StoredUser]:
    global _USER_CACHE
    if refresh or _USER_CACHE is None:
        _USER_CACHE = _load_users()
    return _USER_CACHE


def authenticate_user(username: str, password: str) -> Optional[AuthenticatedUser]:
    user = get_user_directory().get(username)
    if user is None or not verify_password(password, user.password_hash):
        return None
    return AuthenticatedUser(
        username=user.username,
        roles=list(user.roles),
        full_name=user.full_name,
    )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_access_token(credentials.credentials)


def require_any_role(allowed_roles: Iterable[str]):
    """Dependency verifying that the authenticated user holds at least one required role."""
    allowed_set = set(allowed_roles)

    def _dependency(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if not any(role in allowed_set for role in current_user.roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Requires one of roles: {', '.join(sorted(allowed_set))}.",
            )
        return current_user

    return _dependency


def resolve_authorized_roles(
    current_user: AuthenticatedUser,
    requested_roles: Optional[List[str]] = None,
) -> List[str]:
    """Ensure query roles never exceed the server-verified roles on the user's token."""
    if not requested_roles:
        return list(current_user.roles)

    if "admin" in current_user.roles:
        return list(requested_roles)

    unauthorized = [role for role in requested_roles if role not in current_user.roles]
    if unauthorized:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You are not authorized to query with role(s): {', '.join(unauthorized)}.",
        )
    return list(requested_roles)
