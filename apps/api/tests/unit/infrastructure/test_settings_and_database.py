import pytest
from idatenops.infrastructure.settings import AppSettings, get_settings
from idatenops.infrastructure import database

# --- From test_settings.py ---

def test_settings_use_safe_local_defaults(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("IDATENOPS_ENABLE_DEV_ENDPOINTS", raising=False)
    monkeypatch.delenv("IDATENOPS_ENABLE_MCP", raising=False)
    monkeypatch.delenv("IDATENOPS_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    settings = get_settings()

    assert settings == AppSettings(
        app_env="local",
        enable_dev_endpoints=True,
        enable_mcp=False,
        database_url=None,
    )
    assert settings.is_production is False


def test_settings_normalize_environment_and_read_boolean_values(monkeypatch):
    monkeypatch.setenv("APP_ENV", "  DEVELOPMENT ")
    monkeypatch.setenv("IDATENOPS_ENABLE_DEV_ENDPOINTS", "YES")
    monkeypatch.setenv("IDATENOPS_ENABLE_MCP", "0")

    settings = get_settings()

    assert settings.app_env == "development"
    assert settings.enable_dev_endpoints is True
    assert settings.enable_mcp is False


def test_settings_reject_invalid_boolean_values(monkeypatch):
    monkeypatch.setenv("IDATENOPS_ENABLE_MCP", "sometimes")

    with pytest.raises(ValueError, match="IDATENOPS_ENABLE_MCP"):
        get_settings()


def test_settings_prefer_named_database_url_and_support_legacy_alias(monkeypatch):
    monkeypatch.setenv(
        "IDATENOPS_DATABASE_URL",
        "mysql+pymysql://app:secret@localhost:3306/idatenops",
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "mysql+pymysql://legacy:secret@localhost:3306/legacy",
    )

    assert get_settings().database_url == (
        "mysql+pymysql://app:secret@localhost:3306/idatenops"
    )

    monkeypatch.delenv("IDATENOPS_DATABASE_URL")
    assert get_settings().database_url == (
        "mysql+pymysql://legacy:secret@localhost:3306/legacy"
    )


def test_settings_reject_unknown_application_environment(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")

    with pytest.raises(ValueError, match="APP_ENV"):
        get_settings()


def test_settings_load_policy_knowledge_configuration(monkeypatch):
    monkeypatch.setenv("IDATENOPS_EMBEDDING_MODEL", "example/model")
    monkeypatch.setenv("IDATENOPS_EMBEDDING_DEVICE", "cpu")
    monkeypatch.setenv("IDATENOPS_CHROMA_PERSIST_DIR", ".data/test-chroma")
    monkeypatch.setenv("IDATENOPS_CHROMA_COLLECTION", "test-policies")
    monkeypatch.setenv("IDATENOPS_POLICY_APPROVED_STATUS", "published")
    monkeypatch.setenv("IDATENOPS_POLICY_CHUNK_SIZE", "400")
    monkeypatch.setenv("IDATENOPS_POLICY_CHUNK_OVERLAP", "40")
    monkeypatch.setenv("IDATENOPS_POLICY_SOURCE_ROOT", ".data/test-sources")

    settings = get_settings()

    assert settings.embedding_model == "example/model"
    assert settings.chroma_persist_dir == ".data/test-chroma"
    assert settings.chroma_collection == "test-policies"
    assert settings.policy_approved_status == "published"
    assert settings.policy_chunk_size == 400
    assert settings.policy_chunk_overlap == 40
    assert settings.policy_source_root == ".data/test-sources"


@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [("1", "0"), ("512", "512"), ("512", "-1"), ("bad", "10")],
)
def test_settings_reject_invalid_chunk_configuration(monkeypatch, chunk_size, overlap):
    monkeypatch.setenv("IDATENOPS_POLICY_CHUNK_SIZE", chunk_size)
    monkeypatch.setenv("IDATENOPS_POLICY_CHUNK_OVERLAP", overlap)

    with pytest.raises(ValueError):
        get_settings()


def test_settings_load_mcp_url_and_proposal_expiry(monkeypatch):
    monkeypatch.setenv("IDATENOPS_MCP_SERVER_URL", "http://127.0.0.1:9000/mcp")
    monkeypatch.setenv("IDATENOPS_PROPOSAL_TTL_MINUTES", "90")

    settings = get_settings()

    assert settings.mcp_server_url == "http://127.0.0.1:9000/mcp"
    assert settings.proposal_ttl_minutes == 90


def test_settings_reject_proposal_expiry_outside_safe_range(monkeypatch):
    monkeypatch.setenv("IDATENOPS_PROPOSAL_TTL_MINUTES", "10")

    with pytest.raises(ValueError, match="IDATENOPS_PROPOSAL_TTL_MINUTES"):
        get_settings()


# --- From test_database_provider.py ---

def reset_database_caches():
    database.get_session_factory.cache_clear()
    database.get_engine.cache_clear()


def test_database_url_must_be_configured(monkeypatch):
    from idatenops.infrastructure.settings import AppSettings

    monkeypatch.setattr(
        database,
        "get_settings",
        lambda: AppSettings(
            app_env="local",
            enable_dev_endpoints=False,
            enable_mcp=False,
            database_url=None,
        ),
    )
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="Set IDATENOPS_DATABASE_URL"):
        database._database_url()


def test_database_url_requires_mysql_driver(monkeypatch):
    monkeypatch.setenv("IDATENOPS_DATABASE_URL", "postgresql://user:pass@localhost:5432/idatenops")
    with pytest.raises(RuntimeError, match=r"mysql\+pymysql"):
        database._database_url()


def test_engine_uses_mysql_and_connection_health_options(monkeypatch):
    reset_database_caches()
    monkeypatch.setenv(
        "IDATENOPS_DATABASE_URL",
        "mysql+pymysql://user:pass@127.0.0.1:3306/IdatenOps?charset=utf8mb4",
    )
    captured = {}

    class FakeEngine:
        def __init__(self):
            self.dialect = type("Dialect", (), {"name": "mysql"})()
            self.pool = type("Pool", (), {"_pre_ping": True})()
            self.disposed = False

        def dispose(self):
            self.disposed = True

    engine = FakeEngine()

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    try:
        assert database.get_engine() is engine
        assert captured["kwargs"]["pool_pre_ping"] is True
        assert captured["kwargs"]["pool_recycle"] == 1800
        assert captured["kwargs"]["future"] is True
    finally:
        database.dispose_database()


def test_request_session_is_closed_after_dependency_finishes(monkeypatch):
    class FakeSession:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    fake_session = FakeSession()

    class FakeFactory:
        def __call__(self):
            return fake_session

    monkeypatch.setattr(
        database,
        "get_session_factory",
        lambda: FakeFactory(),
    )

    dependency = database.get_db_session()
    yielded_session = next(dependency)

    assert yielded_session is fake_session
    assert fake_session.closed is False

    with pytest.raises(StopIteration):
        next(dependency)

    assert fake_session.closed is True


def test_request_session_is_closed_when_dependency_raises(monkeypatch):
    class FakeSession:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    fake_session = FakeSession()

    class FakeFactory:
        def __call__(self):
            return fake_session

    monkeypatch.setattr(
        database,
        "get_session_factory",
        lambda: FakeFactory(),
    )

    dependency = database.get_db_session()
    assert next(dependency) is fake_session

    with pytest.raises(RuntimeError, match="request failed"):
        dependency.throw(RuntimeError("request failed"))

    assert fake_session.closed is True
