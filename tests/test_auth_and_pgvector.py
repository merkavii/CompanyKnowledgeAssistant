from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
import pytest

import src.api.main as api_main
from src.core.auth import (
    DOCUMENT_WRITE_ROLES,
    AuthenticatedUser,
    create_access_token,
    decode_access_token,
    get_current_user,
    hash_password,
    require_any_role,
    resolve_authorized_roles,
)
from src.core.database import DBChunk, get_engine
from src.core.models import Chunk, DocumentMetadata
from src.core.settings import Settings
from src.retrieval.pg_vector_store import PgVectorStore
from src.retrieval.vector_store import LocalPersistentVectorStore, create_vector_store


class _StubEmbedder:
    def embed_text(self, text: str):
        return [0.5] * 384

    def embed_batch(self, texts):
        return [[0.5] * 384 for _ in texts]


class _StubGenerator:
    def generate_answer(self, query: str, chunks):
        return "ok"


def test_jwt_create_decode_and_tamper_detection():
    token = create_access_token(
        username="alice",
        roles=["employee", "manager"],
        full_name="Alice",
        expires_minutes=10,
        secret_key="unit-test-secret",
    )
    user = decode_access_token(token, secret_key="unit-test-secret")
    assert user.username == "alice"
    assert user.roles == ["employee", "manager"]

    # Wrong secret -> 401
    with pytest.raises(HTTPException) as exc_sig:
        decode_access_token(token, secret_key="wrong-secret")
    assert exc_sig.value.status_code == 401

    # Expired token -> 401
    expired = create_access_token(
        username="alice",
        roles=["employee"],
        expires_minutes=-1,
        secret_key="unit-test-secret",
    )
    with pytest.raises(HTTPException) as exc_exp:
        decode_access_token(expired, secret_key="unit-test-secret")
    assert exc_exp.value.status_code == 401


def test_login_and_bearer_dependency():
    res = api_main.login(api_main.LoginRequest(username="manager", password="manager123"))
    assert res.token_type == "bearer"
    assert res.username == "manager"
    assert "manager" in res.roles

    decoded = get_current_user(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=res.access_token)
    )
    assert decoded.username == "manager"

    with pytest.raises(HTTPException) as exc_missing:
        get_current_user(None)
    assert exc_missing.value.status_code == 401

    with pytest.raises(HTTPException) as exc_bad_pw:
        api_main.login(api_main.LoginRequest(username="manager", password="wrong"))
    assert exc_bad_pw.value.status_code == 401


def test_rbac_prevents_privilege_escalation_and_unauthorized_writes(tmp_path):
    employee = AuthenticatedUser(username="bob", roles=["employee"])
    manager = AuthenticatedUser(username="carol", roles=["employee", "manager"])
    admin = AuthenticatedUser(username="root", roles=["employee", "admin"])

    # Default resolves to verified token roles
    assert resolve_authorized_roles(employee, None) == ["employee"]

    # Employee cannot spoof devops role in /ask
    with pytest.raises(HTTPException) as exc_escalate:
        resolve_authorized_roles(employee, ["devops"])
    assert exc_escalate.value.status_code == 403

    # Admin can query across roles
    assert resolve_authorized_roles(admin, ["devops"]) == ["devops"]

    # Write permission check
    write_guard = require_any_role(DOCUMENT_WRITE_ROLES)
    with pytest.raises(HTTPException) as exc_write:
        write_guard(employee)
    assert exc_write.value.status_code == 403
    assert write_guard(manager).username == "carol"

    # list_documents filters by user's verified roles
    store = LocalPersistentVectorStore(storage_dir=str(tmp_path / "vs"))
    store.add_chunks(
        [
            Chunk(
                id="c1",
                text="Public HR rule",
                metadata=DocumentMetadata(source_file="hr.txt", allowed_roles=["employee"]),
            ),
            Chunk(
                id="c2",
                text="Secret server key",
                metadata=DocumentMetadata(source_file="sec.txt", allowed_roles=["devops"]),
            ),
        ],
        [[0.5] * 384, [0.5] * 384],
    )
    api_main.vector_store = store

    emp_docs = api_main.list_documents(current_user=employee)
    assert [d["source_file"] for d in emp_docs["documents"]] == ["hr.txt"]

    admin_docs = api_main.list_documents(current_user=admin)
    assert sorted(d["source_file"] for d in admin_docs["documents"]) == ["hr.txt", "sec.txt"]


def test_optional_database_url_and_vector_store_factory(monkeypatch, tmp_path):
    # Settings allows DATABASE_URL=None when using local backend
    s = Settings(_env_file=None, GROQ_API_KEY="test-key", DATABASE_URL=None, VECTOR_STORE_BACKEND="local")
    assert s.DATABASE_URL is None
    assert s.VECTOR_STORE_BACKEND == "local"

    monkeypatch.setattr("src.core.database.settings", s)
    with pytest.raises(ValueError, match="DATABASE_URL must be configured"):
        get_engine()

    # Factory selects LocalPersistentVectorStore when VECTOR_STORE_BACKEND == "local"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("src.retrieval.vector_store.settings", s)
    local_store = create_vector_store()
    assert isinstance(local_store, LocalPersistentVectorStore)

    # PgVectorStore initializes cleanly with mocked DB helpers
    pg_settings = SimpleNamespace(
        VECTOR_STORE_BACKEND="pgvector",
        DATABASE_URL="postgresql://user:pass@localhost:5432/db",
    )
    monkeypatch.setattr("src.retrieval.vector_store.settings", pg_settings)
    monkeypatch.setattr("src.retrieval.pg_vector_store.init_db", lambda url=None: None)
    monkeypatch.setattr("src.retrieval.pg_vector_store.get_session_local", lambda url=None: (lambda: None))
    pg_store = create_vector_store()
    assert isinstance(pg_store, PgVectorStore)
    assert hasattr(DBChunk, "page_number")
    assert hasattr(DBChunk, "content_hash")
    assert hash_password("abc", salt="00" * 16).startswith("pbkdf2_sha256$")
